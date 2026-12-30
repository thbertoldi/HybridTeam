"""Dispatch an authorized comparison into a single project's isolated Kubernetes namespace."""

import time
from contextlib import contextmanager
from copy import deepcopy

from hybridteam_workspace.evidence import fingerprint
from lab.followup_cluster import IMAGE, ClusterError, require

TTL = 300
CONTAINER = "check"
MEMORY = "64Mi"
LABEL = "followup.hybridteam.local/check"


def job(cluster, name, command, parts):
    labels = {LABEL: name}
    pod = {
        "serviceAccountName": name, "automountServiceAccountToken": False,
        "enableServiceLinks": False, "restartPolicy": "Never", "activeDeadlineSeconds": cluster.deadline,
        "terminationGracePeriodSeconds": 2,
        "securityContext": {"runAsUser": 65532, "runAsGroup": 65532, "runAsNonRoot": True,
                            "seccompProfile": {"type": "RuntimeDefault"}},
        "volumes": [
            {"name": "inputs", "projected": {"defaultMode": 0o444, "sources": [
                {"secret": {"name": f"{name}-input-{n}"}} for n in range(parts)
            ]}},
            {"name": "scratch", "emptyDir": {"medium": "Memory", "sizeLimit": MEMORY}},
        ],
        "containers": [{
            "name": CONTAINER, "image": IMAGE, "imagePullPolicy": "IfNotPresent", "command": command,
            "volumeMounts": [{"name": "inputs", "mountPath": "/input", "readOnly": True},
                             {"name": "scratch", "mountPath": "/tmp"}],
            "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]}},
            "resources": {"requests": {"cpu": "100m", "memory": "128Mi", "ephemeral-storage": "16Mi"},
                          "limits": {"cpu": "1", "memory": "512Mi", "ephemeral-storage": "128Mi"}},
        }],
    }
    if cluster.runtime:
        pod["runtimeClassName"] = cluster.runtime
    return {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": name, "namespace": cluster.namespace, "labels": labels},
        "spec": {
            "backoffLimit": 0, "completions": 1, "parallelism": 1, "podReplacementPolicy": "Failed",
            "ttlSecondsAfterFinished": TTL, "activeDeadlineSeconds": cluster.deadline,
            "template": {"metadata": {"labels": labels}, "spec": pod},
        },
    }


def environment(cluster, inputs):
    import codex_followup
    import followup_payload

    require(set(inputs.local).issubset(cluster.allowed_dependencies), "dependencies")
    template = job(cluster, "cth-check-" + "0" * 32 + "-a", [], 1)
    return {**codex_followup.plan(inputs), "runner": "Kubernetes · Python unittest", "kubernetes": cluster.public(),
            "runnerSha256": fingerprint([template, followup_payload.fingerprint(), cluster.public()])}


def check_policy(api, manifest):
    api.isolation()
    # A missing policy binding must not silently turn a restricted project into a general Job launcher.
    invalid = deepcopy(manifest)
    invalid["spec"]["template"]["spec"]["serviceAccountName"] = "cth-check-dispatcher"
    api.request("POST", api.jobs, invalid, params={"dryRun": "All"},
                deny_probe=("cth-check-workloads.hybridteam.local", "CTH_JOB_IDENTITY"))
    name = manifest["metadata"]["name"]
    invalid_input = {
        "apiVersion": "v1", "kind": "Secret", "type": "Opaque", "immutable": False,
        "metadata": {"name": name + "-input-0", "namespace": api.cluster.namespace, "ownerReferences": [
            {"apiVersion": "batch/v1", "kind": "Job", "name": name, "uid": "00000000-0000-0000-0000-000000000001"}
        ]},
    }
    api.request("POST", api.core + "/secrets", invalid_input, params={"dryRun": "All"},
                deny_probe=("cth-check-inputs.hybridteam.local", "CTH_JOB_INPUT"))
    admitted = api.request("POST", api.jobs, manifest, params={"dryRun": "All"})
    verify_job(admitted, manifest)


def verify_spec(spec, expected):
    require(all(spec.get(k) == v for k, v in expected.items() if k not in ("containers", "securityContext"))
            and expected["securityContext"].items() <= spec["securityContext"].items()
            and not any(spec.get(k) for k in ("hostNetwork", "hostPID", "hostIPC", "shareProcessNamespace",
                                               "initContainers", "ephemeralContainers", "imagePullSecrets"))
            and len(spec["containers"]) == 1, "workload")
    container = spec["containers"][0]
    require(expected["containers"][0].items() <= container.items() and not any(
        container.get(k) for k in ("args", "env", "envFrom", "lifecycle", "stdin", "tty", "ports",
                                    "readinessProbe", "livenessProbe", "startupProbe", "volumeDevices")), "container")


def verify_job(actual, expected, uid=None):
    meta, spec = actual["metadata"], actual["spec"]
    require(meta.get("uid") and (not uid or uid == meta["uid"]) and not meta.get("deletionTimestamp")
            and expected["metadata"].items() <= meta.items()
            and all(spec.get(k) == v for k, v in expected["spec"].items() if k != "template")
            and not spec.get("suspend"), "job")
    verify_spec(spec["template"]["spec"], expected["spec"]["template"]["spec"])
    return meta["uid"]


def provision(api, name, uid, parts):
    # Start the workload identity last. Each resource has a Job owner from creation, including on interruption.
    owner = {"apiVersion": "batch/v1", "kind": "Job", "name": name, "uid": uid}
    meta = {"namespace": api.cluster.namespace, "labels": {LABEL: name}, "ownerReferences": [owner]}
    for i, (key, content) in enumerate(parts.items()):
        secret = {"apiVersion": "v1", "kind": "Secret", "metadata": {**meta, "name": f"{name}-input-{i}"},
                  "immutable": True, "type": "Opaque", "data": {key: content}}
        created = api.request("POST", api.core + "/secrets", secret)
        require(secret["metadata"].items() <= created["metadata"].items()
                and created.get("immutable") is True and created.get("data") == secret["data"], "input")
    sa = {"apiVersion": "v1", "kind": "ServiceAccount", "metadata": {**meta, "name": name},
          "automountServiceAccountToken": False}
    created = api.request("POST", api.core + "/serviceaccounts", sa)
    require(sa["metadata"].items() <= created["metadata"].items()
            and created["automountServiceAccountToken"] is False and not created.get("imagePullSecrets")
            and not created.get("secrets"), "identity")


def pods(api, uid):
    response = api.request("GET", api.core + "/pods",
                           params={"labelSelector": "batch.kubernetes.io/controller-uid=" + uid})
    require(response["kind"] == "PodList" and not response["metadata"].get("continue"), "pods")
    return response["items"]


def finished(api, manifest, uid, deadline):
    name = manifest["metadata"]["name"]
    while time.monotonic() < deadline:
        current = api.request("GET", api.jobs + "/" + name)
        verify_job(current, manifest, uid)
        status = current.get("status", {})
        conditions = {c["type"] for c in status.get("conditions", []) if c["status"] == "True"}
        require(not conditions.intersection({"Failed", "FailureTarget"}) and not status.get("failed"), "execution")
        if "Complete" in conditions:
            require(status.get("succeeded") == 1 and not status.get("active"), "execution")
            return
        time.sleep(0.5)
    raise ClusterError("deadline")


def verify_pod(api, manifest, uid, pod):
    meta, status = pod["metadata"], pod["status"]
    name = manifest["metadata"]["name"]
    require(meta["uid"] and meta["namespace"] == api.cluster.namespace and meta["labels"][LABEL] == name
            and not meta.get("deletionTimestamp") and meta["name"].startswith(name + "-")
            and any(r["kind"] == "Job" and r["name"] == name and r["uid"] == uid and r.get("controller")
                    for r in meta["ownerReferences"]), "owner")
    verify_spec(pod["spec"], manifest["spec"]["template"]["spec"])
    require(len(status["containerStatuses"]) == 1, "pod")
    container = status["containerStatuses"][0]
    require(container["name"] == CONTAINER and container["restartCount"] == 0
            and container["imageID"] in (IMAGE, IMAGE.partition("@")[2]), "image")
    return container


def collect(api, manifest, uid, version, limit):
    items = pods(api, uid)
    require(len(items) == 1, "pods")
    pod = items[0]
    meta, status = pod["metadata"], pod["status"]
    name = manifest["metadata"]["name"]
    container = verify_pod(api, manifest, uid, pod)
    require(status["phase"] == "Succeeded", "pod")
    state = container["state"]["terminated"]
    require(state["exitCode"] == 0, "execution")
    path = api.core + "/pods/" + meta["name"]
    output = api.request("GET", path + "/log", params={"container": CONTAINER, "limitBytes": limit}, log=True)
    require(api.request("GET", path)["metadata"]["uid"] == meta["uid"], "pod")
    return output, {
        "version": version, "name": name, "uid": uid, "pod": meta["name"], "podUID": meta["uid"],
        "serviceAccount": name, "imageID": container["imageID"],
        "started": state["startedAt"], "finished": state["finishedAt"],
    }


def result(api, manifest, uid, version, names):
    import followup_payload

    output, receipt = collect(api, manifest, uid, version, len(names) + 67)
    return followup_payload.parse(output, names), receipt


def cleanup(api, name, uid):
    path = api.jobs + "/" + name
    try:
        api.request("DELETE", path, {"apiVersion": "v1", "kind": "DeleteOptions", "propagationPolicy": "Foreground",
                                     "preconditions": {"uid": uid}}, allow_missing=True)
        until = time.monotonic() + 8
        while time.monotonic() < until:
            if api.request("GET", path, allow_missing=True) is None:
                return not pods(api, uid)
            time.sleep(0.25)
    except (ClusterError, KeyError, TypeError, ValueError, AttributeError):
        pass
    return False


@contextmanager
def workload(api, name, version, parts, command, verify, report):
    """Expose one verified Job and always clean up the UID that we created."""
    manifest = job(api.cluster, name, command, len(parts))
    check_policy(api, manifest)
    verify()
    dispatch = {"name": name, "version": version}
    if report:
        report(dispatch)
    deadline = time.monotonic() + api.cluster.deadline + 10
    created = api.request("POST", api.jobs, manifest)
    meta = created["metadata"]
    require(created["kind"] == "Job" and meta["namespace"] == api.cluster.namespace
            and meta["name"] == name and meta["labels"][LABEL] == name and meta["uid"], "job")
    uid = meta["uid"]
    dispatch = {**dispatch, "uid": uid}
    try:
        if report:
            report(dispatch.copy())
        verify_job(created, manifest, uid)
        verify()
        provision(api, name, uid, parts)
        yield manifest, uid, deadline, dispatch
        api.isolation()
    finally:
        dispatch["cleaned"] = cleanup(api, name, uid)
        if report:
            report(dispatch.copy())


def run_version(api, name, version, files, test, names, verify, report=None):
    import followup_payload

    parts, command = followup_payload.prepare(files, test, names)
    with workload(api, name, version, parts, command, verify, report) as (manifest, uid, deadline, dispatch):
        finished(api, manifest, uid, deadline)
        values, receipt = result(api, manifest, uid, version, names)
    return values, {**receipt, "cleaned": dispatch["cleaned"]}


def observe(cluster, inputs, record, verify, report=None):
    import codex_followup

    require(environment(cluster, inputs) == record["environment"], "destination")
    test = record["proposal"]["test"]
    names = codex_followup.validate(test)
    prefix = "cth-check-" + fingerprint([record["id"], record["proposalDigest"]])[:32]
    receipts = []
    observed = {"original": None, "kubernetes": {"target": cluster.target, "namespace": cluster.namespace,
                                                  "jobs": receipts}}
    with cluster.connect() as api:
        for version, suffix in (("original", "-a"), ("candidate", "-b")):
            files = getattr(inputs, version)
            if files is not None:
                observed[version], receipt = run_version(api, prefix + suffix, version, files, test, names, verify, report)
                receipts.append(receipt)
    return observed
