"""Dispatch a confirmed Studio agent and mediate only its pinned model and test operations."""

import os
import socket
import time
from dataclasses import replace

import agent_protocol as protocol
import codex_delivery as delivery
import codex_exec
import codex_work as worker
import delivery_payload
from lab.followup_cluster import Cluster, ClusterError, require

from lab import agent_package, agent_tunnel, pilot_documents
from lab import followup_jobs as jobs

SETTING = "HT_CODEX_AGENT_KUBERNETES"


def configured(project):
    return Cluster.configured(project, SETTING) if SETTING in os.environ else None


def destination(cluster, plan):
    check = plan.get("check", {})
    require({p["path"] for p in check.get("dependencies", [])} <= set(cluster.allowed_dependencies), "dependencies")
    # Reserve one model timeout, each declared tool deadline and a minute for scheduling and collection.
    deadline = check.get("timeoutSeconds", 300) + (2 * cluster.deadline if check else 0) + 60
    worker_cluster = replace(cluster, deadline=deadline)
    template = jobs.job(worker_cluster, "cth-check-" + "0" * 32 + "-a", agent_package.COMMAND, 2)
    return {**worker_cluster.public(), "workerSha256": agent_package.checksum(),
            "checkDeadlineSeconds": cluster.deadline if check else None,
            "runnerSha256": worker.digest([template, delivery_payload.fingerprint() if check else None])}


def preflight(cluster, plan):
    """Check the namespace's real deadline and admission policy before consuming the allowance."""
    target = destination(cluster, plan)
    require(target == plan["kubernetes"], "destination")
    primary = replace(cluster, deadline=target["deadlineSeconds"])
    with primary.connect() as api:
        agent_tunnel.preflight(api)
        manifest = jobs.job(primary, "cth-check-" + "0" * 32 + "-a", agent_package.COMMAND, 2)
        jobs.check_policy(api, manifest)


def _ready(api, manifest, uid, deadline):
    while time.monotonic() < deadline:
        current = api.request("GET", api.jobs + "/" + manifest["metadata"]["name"])
        jobs.verify_job(current, manifest, uid)
        require(not current.get("status", {}).get("failed"), "agent")
        items = jobs.pods(api, uid)
        require(len(items) <= 1, "pods")
        if items:
            pod = items[0]
            status = pod["status"]
            require(status["phase"] in ("Pending", "Running"), "agent")
            if status["phase"] == "Running":
                container = jobs.verify_pod(api, manifest, uid, pod)
                require("running" in container["state"], "agent")
                marker = api.request("GET", api.core + "/pods/" + pod["metadata"]["name"] + "/log",
                                     params={"container": jobs.CONTAINER, "limitBytes": 7}, log=True)
                if marker == "ready\n":
                    return pod["metadata"]
        time.sleep(0.35)
    raise ClusterError("deadline")


class Dispatcher:
    """A fixed sequence of operations with independent input checks at the host boundary."""

    def __init__(self, cluster, job, execution, verify, report):
        self.cluster, self.job, self.execution = cluster, job, execution
        self.verify, self.report = verify, report
        self.plan = job.task["status"]["plan"]
        self.document = self.plan["agent"] == pilot_documents.AGENT
        self.scoped = job.dependencies is not None
        self.sequence = ["model"] if self.document else ["original", "model", "candidate"]
        self.proposal = None
        self.usage = {}
        self.values = {}
        self.dispatches = {}
        self.attempted = False

    def receipt(self):
        original = self.values.get("original")
        passed = not self.document and not self.attempted and original and all(value is True for value in original)
        return {"target": self.cluster.target, "namespace": self.cluster.namespace,
                "workerSha256": self.plan["kubernetes"]["workerSha256"], "planFingerprint": self.plan["fingerprint"],
                **({"originalPassed": True} if passed else {}),
                "jobs": list(self.dispatches.values()), "modelAttempted": self.attempted}

    def checkpoint(self, entry=None):
        if entry:
            self.dispatches[entry["version"]] = entry.copy()
        self.report({"agent": self.plan["agent"], "workerPool": "Kubernetes", "executionId": self.execution,
                     "kubernetes": self.receipt(), "usage": self.usage,
                     "model": self.plan["components"][0]["version"], "modelSource": "requested",
                     "modelProvider": "Codex", "checks": [], "toolCalls": protocol.calls(self.dispatches.values())})

    def name(self, version):
        return protocol.job_name(self.execution, self.plan["fingerprint"], version)

    def invoke(self, message):
        settings = self.plan["components"][0]["settings"]
        schema = pilot_documents.SCHEMA if self.document else delivery.SCHEMA if self.scoped else codex_exec.SCHEMA
        timeout = self.plan.get("check", {}).get("timeoutSeconds", 300)
        require(not self.attempted and self.plan["promptSha256"] == worker.digest(self.job.prompt)
                and (self.document or False in self.values["original"])
                and message == {"op": "model", "prompt": self.plan["promptSha256"], "schema": worker.digest(schema),
                                "timeout": timeout, "model": settings["requestedModel"], "effort": settings["effort"]},
                "model")
        self.attempted = True
        self.checkpoint()
        try:
            self.verify()
        except Exception:
            # A crash during the call is ambiguous. A revocation before the CLI starts is conclusive.
            self.attempted = False
            self.checkpoint()
            raise
        self.proposal, self.usage = codex_exec.execute(self.job.prompt, settings["requestedModel"], settings["effort"],
                                                      output_schema=schema, timeout=timeout)
        self.checkpoint()
        return {"proposal": self.proposal, "usage": self.usage}

    def inputs(self, version):
        candidate = version == "candidate"
        if self.scoped:
            check = self.plan["check"]
            require(delivery.pins(self.job.source) == self.plan["sourceFiles"]
                    and delivery.pins(self.job.dependencies) == check["dependencies"], "files")
            groups = list(dict.fromkeys(g for g in check["coverage"].values() if g))
            require(groups, "coverage")
            files = delivery.applied(self.job, self.proposal)[0] if candidate else self.job.source
            return {**self.job.dependencies, **files}, groups + ([None] if candidate else [])
        source = self.plan["sourceFiles"][0]
        require(worker.digest(self.job.source) == source["sha256"], "files")
        name = source["path"]
        text = codex_exec.extract_patch(name, self.job.source, self.proposal)[0] if candidate else self.job.source
        return {name: text}, [None]

    def check(self, message):
        version = message["op"]
        files, groups = self.inputs(version)
        require(self.plan["check"]["sha256"] == worker.digest(self.job.test)
                and message == {"op": version, "files": worker.digest(files), "test": self.plan["check"]["sha256"],
                                "groups": groups}, "tool")
        parts, command = delivery_payload.prepare(files, self.job.test, groups)
        with self.cluster.connect() as api, jobs.workload(
            api, self.name(version), version, parts, command, self.verify, self.checkpoint
        ) as (manifest, uid, deadline, record):
            jobs.finished(api, manifest, uid, deadline)
            raw, receipt = jobs.collect(api, manifest, uid, version, delivery_payload.output_limit(groups))
            record.update(receipt)
            self.values[version] = delivery_payload.parse(raw, groups)
        return self.values[version]

    def exchange(self, channel, live):
        job = self.job
        live()
        # Send only the work inputs. The Studio keeps the original annotations, sessions and source connections.
        task = job.task
        spec = task["spec"]
        minimal = {"metadata": {"uid": task["metadata"]["uid"]},
                   "spec": {k: spec[k] for k in ("request", "brief", "action", "planRevision", "referenceDigest")
                            if k in spec},
                   "status": {k: task["status"][k] for k in ("plan", "executionId", "phase", "startedAt")}}
        minimal["spec"]["requirements"] = {k: spec["requirements"][k] for k in ("source", "materials") if k in spec["requirements"]}
        channel.send({"task": minimal, "source": job.source, "test": job.test, "dependencies": job.dependencies})
        while True:
            msg = channel.receive()
            if msg.get("op") == "complete":
                require(msg["execution"] == self.execution and msg["phase"] in ("Succeeded", "Failed")
                        and (not self.sequence or msg["phase"] == "Failed"), "order")
                channel.send({"received": True})
                return msg
            require(self.sequence and msg["op"] == self.sequence.pop(0), "order")
            live()
            result = self.invoke(msg) if msg["op"] == "model" else self.check(msg)
            live()
            channel.send(result)

    def process(self):
        target = self.plan["kubernetes"]
        require(destination(self.cluster, self.plan) == target, "destination")
        cluster = replace(self.cluster, deadline=target["deadlineSeconds"])
        client, parts, command = agent_package.prepare(cluster.deadline, target["workerSha256"])
        with cluster.connect() as api, jobs.workload(
            api, self.name("agent"), "agent", parts, command, self.verify, self.checkpoint
        ) as (manifest, uid, deadline, record):
            pod = _ready(api, manifest, uid, min(deadline, time.monotonic() + self.cluster.deadline))
            record.update(pod=pod["name"], podUID=pod["uid"])
            self.checkpoint(record)

            def live():
                self.verify()
                api.isolation()
                items = jobs.pods(api, uid)
                require(len(items) == 1 and items[0]["metadata"]["uid"] == pod["uid"]
                        and items[0]["status"]["phase"] == "Running", "pod")
                jobs.verify_pod(api, manifest, uid, items[0])

            context = protocol.tls(client, server=False)
            with agent_tunnel.tunnel(cluster, pod["name"]) as port, \
                    socket.create_connection(("127.0.0.1", port), timeout=10) as conn, \
                    context.wrap_socket(conn, server_hostname=protocol.HOST) as secured, \
                    secured.makefile("rwb") as stream:
                secured.settimeout(cluster.deadline)
                msg = self.exchange(protocol.Channel(stream), live)
            jobs.finished(api, manifest, uid, deadline)
            marker, final = jobs.collect(api, manifest, uid, "agent", 7)
            require(marker == "ready\n" and final["podUID"] == pod["uid"], "agent")
            record.update(final)
        self.verify()
        return msg


def _confirm_code(dispatcher, record, artifact, succeeded):
    """Match the worker's result to the provider response and the two independent check receipts."""
    job, data, observed = dispatcher.job, dispatcher.proposal, dispatcher.values
    plan, spec = dispatcher.plan, job.task["spec"]
    check = plan["check"]
    expected = {
        "agent": worker.AGENT, "executionId": dispatcher.execution, "workerPool": "Kubernetes",
        "model": plan["components"][0]["version"], "modelProvider": "Codex", "modelSource": "requested",
        "harness": plan["components"][1]["version"], "skills": worker.skill_receipt(plan),
        "usage": dispatcher.usage, "promptSha256": worker.digest(job.prompt),
        "toolCalls": protocol.calls(dispatcher.dispatches.values()), "kubernetes": dispatcher.receipt(),
        "state": "TASK_STATE_COMPLETED" if succeeded else "TASK_STATE_FAILED",
        "inputDigests": {
            "request": worker.digest(spec["request"]), "brief": worker.digest(spec["brief"]),
            "materials": worker.digest(spec["requirements"]["materials"]),
            "files": {item["path"]: item["sha256"] for item in plan["sourceFiles"]},
        },
    }
    if ref := plan.get("memoryReference"):
        expected.update(referenceDigest=ref["digest"], referenceSha256=worker.digest(ref))
    if dispatcher.scoped:
        mapping = check["coverage"]
        groups = list(dict.fromkeys(g for g in mapping.values() if g))
        results = dict(zip(groups, observed["original"], strict=True))
        original = {key: results.get(group) for key, group in mapping.items()}
        evidence, candidates, patch, result, passed = delivery.build(
            job, data, original, check=lambda version, *_: observed[version]
        )
        expected.update(delivery=evidence, deliverySha256=worker.digest(evidence), result=result)
        changed, checksum = list(candidates), worker.digest(candidates)
    else:
        changed = [plan["sourceFiles"][0]["path"]]
        candidate, patch = codex_exec.extract_patch(changed[0], job.source, data)
        checksum = worker.sha(candidate)
        expected["result"] = (data["summary"] + "\n\n```evidence-plan\nC1 | test | " + data["check"]
                              + "\n```\n\n```diff\n" + patch + "```")
        passed = observed["candidate"] == [True]
    expected["codeChange"] = {"baseCommit": plan["baseCommit"], "patchSha256": worker.sha(patch),
                              "changedFiles": changed, "candidateSha256": checksum}
    if dispatcher.scoped:
        expected["codeChange"]["candidates"] = candidates
    expected["checks"] = [
        worker.record("Patch scope", True, ("Files" if dispatcher.scoped else "One file") + " from the selected commit",
                      ", ".join(changed)),
        worker.record("Original · " + check["module"], True, "Reproduce the missing behavior", "Assertion failed"),
        worker.record("Candidate · " + check["module"], passed, "All checks pass", "Passed" if passed else "Assertion failed"),
    ]
    require(worker.digest(record) == worker.digest(expected) and artifact == patch and passed == succeeded, "result")


def run(cluster, job, path, execution, verify, report):
    dispatcher = Dispatcher(cluster, job, execution, verify, report)
    msg = dispatcher.process()
    task, plan = job.task, dispatcher.plan
    result, artifact = msg["run"], msg["artifact"]
    succeeded = msg["phase"] == "Succeeded"
    require(result["agent"] == plan["agent"] and result["executionId"] == execution
            and result["workerPool"] == "Kubernetes" and result["toolCalls"] == []
            and result.get("usage", {}) == dispatcher.usage
            and result["state"] == ("TASK_STATE_COMPLETED" if succeeded else "TASK_STATE_FAILED"), "receipt")
    result.update(kubernetes=dispatcher.receipt(), toolCalls=protocol.calls(dispatcher.dispatches.values()))
    # A failed worker without a checkable artifact contributes only host-side checkpoints.
    require(artifact is not None, "artifact")
    protocol.validate_receipt(plan, result, document=dispatcher.document)
    if dispatcher.document:
        require(succeeded and artifact.encode() == pilot_documents._document(dispatcher.proposal), "document")
    else:
        _confirm_code(dispatcher, result, artifact, succeeded)
    file = path / ("document.json" if dispatcher.document else "change.patch")
    with file.open("xb") as stream:
        stream.write(artifact.encode())
    verify()
    task["status"].update(phase=msg["phase"], finishedAt=worker.now(), run=result)
    worker.save(path, task)
    if succeeded:
        if dispatcher.document:
            pilot_documents.verify(path, task)
        else:
            from lab.codex_review import verify_change

            from lab import pilot_lesson
            verify_change(path / "task.json", task["status"])
            pilot_lesson.verify_candidate(task, require_memory=False)
    return succeeded
