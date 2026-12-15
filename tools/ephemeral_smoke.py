"""The only workload in the pilot. No user-provided code, images or network calls."""

from ephemeral_kube import NODE, TrialError

IMAGE = "docker.io/library/python@sha256:fbf2c61c22a913e496b04e7cba07834d2b927f92970b5d2b68fdb1f648773474"
NAME = "runtime-check"
DEADLINE = 30
RESOURCES = {"requests": {"cpu": "25m", "memory": "16Mi", "ephemeral-storage": "8Mi"},
             "limits": {"cpu": "100m", "memory": "48Mi", "ephemeral-storage": "16Mi"}}
CHECKS = {
    "non-root identity": "os.getuid() == os.getgid() == 65532",
    "read-only root": "os.statvfs('/').f_flag & os.ST_RDONLY",
    "no service account token": "not os.path.exists('/var/run/secrets/kubernetes.io/serviceaccount/token')",
}
SCRIPT = "import os\n" + "".join(f"if not ({check}): raise SystemExit({name!r})\n" for name, check in CHECKS.items())
COMMAND = ["python3", "-I", "-B", "-c", SCRIPT]


def job(namespace, labels, annotations):
    metadata = {"labels": labels, "annotations": annotations}
    pod = {
        "nodeSelector": {"kubernetes.io/hostname": NODE},
        "automountServiceAccountToken": False, "enableServiceLinks": False,
        "restartPolicy": "Never", "terminationGracePeriodSeconds": 2, "activeDeadlineSeconds": DEADLINE,
        "securityContext": {"runAsNonRoot": True, "runAsUser": 65532, "runAsGroup": 65532,
                            "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [{
            "name": NAME, "image": IMAGE, "imagePullPolicy": "Never", "resources": RESOURCES,
            "command": COMMAND,
            "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True,
                                "capabilities": {"drop": ["ALL"]}},
        }],
    }
    return {"apiVersion": "batch/v1", "kind": "Job",
            "metadata": {**metadata, "namespace": namespace, "name": NAME},
            "spec": {"parallelism": 1, "completions": 1, "backoffLimit": 0, "activeDeadlineSeconds": DEADLINE,
                     "ttlSecondsAfterFinished": 120, "template": {"metadata": metadata, "spec": pod}}}


def outcome(job, pods):
    """Require both successful Job completion and the expected container exit."""
    status = job.get("status", {})
    conditions = {c["type"] for c in status.get("conditions", []) if c["status"] == "True"}
    if "Failed" in conditions or "FailureTarget" in conditions:
        raise TrialError("The smoke Job failed.")
    if "Complete" not in conditions:
        return None
    if status.get("succeeded") != 1 or len(pods) != 1:
        raise TrialError("Expected a single successful smoke Pod.")
    pod = pods[0]
    spec = pod["spec"]
    containers = spec["containers"]
    states = pod["status"]["containerStatuses"]
    if (spec["nodeName"] != NODE or spec.get("automountServiceAccountToken") is not False
            or spec.get("volumes") or spec.get("initContainers") or spec.get("ephemeralContainers")
            or len(containers) != 1 or containers[0]["image"] != IMAGE or containers[0]["imagePullPolicy"] != "Never"
            or containers[0]["command"] != COMMAND or containers[0]["resources"]["limits"] != RESOURCES["limits"]
            or len(states) != 1 or states[0]["name"] != NAME or states[0]["state"]["terminated"]["exitCode"] != 0):
        raise TrialError("The observed Pod did not match the smoke contract.")
    return {"podUID": pod["metadata"]["uid"], "exitCode": 0, "checks": list(CHECKS),
            "imageID": states[0]["imageID"], "startedAt": status["startTime"], "completedAt": status["completionTime"]}
