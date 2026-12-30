"""Shared, credential-free worker and Studio contract for a single confirmed delivery."""

import json
import os
import re
import socket
import ssl
import tempfile
from pathlib import Path

import codex_exec
import codex_work as worker
from codex_work import digest, require

PORT = 9471
HOST = "agent.invalid"
TOOL = {
    "name": "python-unittest", "category": "Tool", "displayName": "Python unittest",
    "version": "1.0.0", "capabilities": ["python.test"],
    "settings": {"access": "read-only", "shell": "disabled", "output": "Assertions per criterion and suite"},
}


def runtime(document):
    return {"category": "Runtime", "name": "kubernetes-document" if document else "kubernetes-code",
            "displayName": "Kubernetes", "version": "1.0.0",
            "settings": {"mode": "Kubernetes", "test": "Document integrity" if document else "Python unittest"}}


def bind(plan, destination, *, document):
    plan["kubernetes"] = destination
    plan["components"][2] = runtime(document)
    if not document:
        plan["components"].append(TOOL)
        plan["requiredCapabilities"].append("python.test")
        plan["summary"] = "Propose a scoped change and verify both versions in separate Kubernetes Jobs."


def calls(jobs):
    return [{"name": TOOL["name"], "version": job["version"], "jobUID": job["uid"]}
            for job in jobs if job["version"] in ("original", "candidate") and job.get("podUID")]


def validate_receipt(plan, run, *, document):
    target, receipt = plan["kubernetes"], run["kubernetes"]
    jobs = receipt["jobs"]
    versions = ["agent"] if document else ["agent", "original", "candidate"]
    reason = "The Kubernetes receipt differs from the authorized delivery."
    require(receipt["modelAttempted"] is True and run["workerPool"] == "Kubernetes" and receipt["target"] == target["target"]
            and receipt["namespace"] == target["namespace"] and receipt["workerSha256"] == target["workerSha256"]
            and receipt["planFingerprint"] == plan["fingerprint"] and run["toolCalls"] == calls(jobs)
            and [job["version"] for job in jobs] == versions
            and plan["components"][2] == runtime(document) and (document or plan["components"][-1] == TOOL), reason)
    for key in ("name", "uid", "pod", "podUID", "serviceAccount"):
        require(len({job[key] for job in jobs if job[key]}) == len(versions), reason)
    for job in jobs:
        require(job["serviceAccount"] == job["name"] and job["pod"].startswith(job["name"] + "-")
                and job["name"] == job_name(run["executionId"], plan["fingerprint"], job["version"])
                and job["imageID"] in (target["image"], target["image"].partition("@")[2])
                and job["started"] and job["finished"] and type(job["cleaned"]) is bool, reason)


def job_name(execution, fingerprint, version):
    return "cth-check-" + digest([execution, fingerprint, version])[:32] + ("-b" if version == "candidate" else "-a")


def tls(identity, *, server):
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER if server else ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    context.verify_mode = ssl.CERT_REQUIRED
    context.load_verify_locations(cadata=identity["ca"])
    with tempfile.TemporaryDirectory() as tmp:
        pem = Path(tmp) / "peer.pem"
        pem.write_text(identity["certificate"] + identity["key"], encoding="ascii")
        context.load_cert_chain(pem)
    return context


def _invalid_constant(_value):
    raise ValueError("Invalid number in agent frame")


class Channel:
    """A single synchronous exchange over mutual TLS. No payload is sent to logs."""

    def __init__(self, stream):
        self.stream = stream

    def send(self, body):
        data = json.dumps(body, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        self.stream.write(len(data).to_bytes(8, "big") + data)
        self.stream.flush()

    def receive(self):
        header = self.stream.read(8)
        size = int.from_bytes(header, "big")
        # Bound one decoded message and working copies within the 512 MiB container budget.
        require(len(header) == 8 and 0 < size <= 128 * 1024 * 1024, "Invalid agent frame")
        payload = self.stream.read(size)
        require(len(payload) == size, "Incomplete agent frame")
        return json.loads(payload, parse_constant=_invalid_constant)


class Services:
    """The worker requests the operator's pinned model and test tools by content digest."""

    def __init__(self, channel):
        self.channel = channel

    def execute(self, prompt, model, effort, *, output_schema=codex_exec.SCHEMA, timeout=300):
        self.channel.send({"op": "model", "prompt": digest(prompt), "schema": digest(output_schema),
                           "model": model, "effort": effort, "timeout": timeout})
        reply = self.channel.receive()
        return reply["proposal"], reply["usage"]

    def check(self, version, files, test, groups):
        self.channel.send({"op": version, "files": digest(files), "test": digest(test), "groups": groups})
        values = self.channel.receive()
        require(isinstance(values, list) and len(values) == len(groups) and all(type(v) is bool for v in values),
                "Unverified test observation")
        return values


def perform(channel):
    import pilot_documents

    data = channel.receive()
    task = data["task"]
    status = task["status"]
    plan = status["plan"]
    execution = status["executionId"]
    require(status["phase"] == "Running" and task["spec"]["action"] == "run"
            and plan["fingerprint"] == digest({k: v for k, v in plan.items() if k != "fingerprint"})
            and plan["taskUID"] == task["metadata"]["uid"]
            and re.fullmatch("ht-[a-f0-9]{32}", execution), "Unconfirmed agent payload")
    document = plan["agent"] == pilot_documents.AGENT
    source = data["source"]
    prompt = pilot_documents._confirmed_prompt(task) if document else worker.request(task, source)
    job = worker.Job(task, source, data["test"], prompt, data["dependencies"])
    with tempfile.TemporaryDirectory() as tmp:
        directory = Path(tmp)
        work = pilot_documents.work if document else worker.work
        work(job, directory, execution_id=execution, services=Services(channel))
        artifact = directory / ("document.json" if document else "change.patch")
        channel.send({"op": "complete", "execution": execution, "phase": status["phase"], "run": status["run"],
                      "artifact": artifact.read_text(encoding="utf-8") if artifact.exists() else None})
        ack = channel.receive()
        require(isinstance(ack, dict) and set(ack) == {"received"} and ack["received"] is True, "Incomplete receipt")


def serve(identity, timeout):
    context = tls(identity, server=True)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", PORT))
        listener.listen(1)
        os.write(1, b"ready\n")
        connection, _ = listener.accept()
        with connection:
            connection.settimeout(timeout)
            with context.wrap_socket(connection, server_side=True) as secured, secured.makefile("rwb") as stream:
                perform(Channel(stream))
