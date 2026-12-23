"""Plan a temporary environment offline. Use --run for the fixed local smoke trial."""

import argparse
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
import secrets
import signal
import subprocess
import tempfile
import time

from ephemeral_kube import CONTEXT, LocalKind, TrialError
import ephemeral_smoke as smoke

NAMESPACES = "/api/v1/namespaces"
LABEL = "hybridteam.local/"
ROOT = Path(__file__).resolve().parents[1]


def now():
    return datetime.now(timezone.utc).replace(microsecond=0)


class Cancelled(TrialError):
    pass


@dataclass(frozen=True)
class Trial:
    task: str
    owner: str
    revision: str
    run_id: str = field(init=False, default_factory=lambda: secrets.token_hex(16))
    expiry: datetime = field(init=False, default_factory=lambda: now() + timedelta(minutes=5))

    def __post_init__(self):
        for value in (self.task, self.owner):
            if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", value):
                raise ValueError("Supply non-personal task and owner IDs of up to 63 lowercase letters, digits or hyphens.")
        if not re.fullmatch("[0-9a-f]{40}", self.revision):
            raise ValueError("Expected a full Git commit ID.")

    @property
    def name(self):
        return "ht-trial-" + self.run_id

    @property
    def labels(self):
        return {"app.kubernetes.io/managed-by": "hybridteam-trial", LABEL + "trial": self.run_id}

    @property
    def annotations(self):
        return {LABEL + "task": self.task, LABEL + "owner": self.owner, LABEL + "revision": self.revision,
                LABEL + "expires-at": self.expiry.isoformat()}

    def namespace(self):
        labels = {**self.labels, "pod-security.kubernetes.io/enforce": "restricted"}
        return {"apiVersion": "v1", "kind": "Namespace",
                "metadata": {"name": self.name, "labels": labels, "annotations": self.annotations}}

    def plan(self):
        return {"context": CONTEXT, "template": "runtime-check-v1", "expectedChecks": list(smoke.CHECKS),
                "namespace": self.namespace(), "job": smoke.job(self.name, self.labels, self.annotations)}

    def verify(self, obj, kind, uid):
        meta = obj["metadata"]
        labels = self.namespace()["metadata"]["labels"] if kind == "Namespace" else self.labels
        if (obj.get("kind") != kind or not isinstance(uid, str) or not uid or meta.get("uid") != uid
                or not labels.items() <= meta.get("labels", {}).items()
                or not self.annotations.items() <= meta.get("annotations", {}).items()
                or (kind == "Namespace" and meta.get("name") != self.name)
                or (kind != "Namespace" and meta.get("namespace") != self.name)
                or (kind == "Job" and meta.get("name") != smoke.NAME)):
            raise TrialError(f"Unverified {kind} identity or ownership. Refusing to proceed.")


def inventory(api, path, kind):
    response = api.request(path)
    if (response["kind"] != kind + "List" or response.get("metadata", {}).get("continue")
            or not isinstance(response["items"], list)):
        raise TrialError(f"Could not verify the full {kind} inventory.")
    # Raw Kubernetes lists normally omit the kind on individual items.
    return [{"kind": kind, **item} for item in response["items"]]


def read_namespace(api, trial):
    items = inventory(api, NAMESPACES + "?fieldSelector=metadata.name%3D" + trial.name, "Namespace")
    if not items:
        return None
    namespace, = items
    return namespace


def require_namespace(api, trial, uid):
    namespace = read_namespace(api, trial)
    if not namespace or namespace["metadata"].get("deletionTimestamp"):
        raise TrialError("The trial namespace is missing or terminating.")
    trial.verify(namespace, "Namespace", uid)
    return namespace


def jobs_path(trial):
    return "/apis/batch/v1/namespaces/" + trial.name + "/jobs"


def children(api, trial, job_uid):
    jobs = inventory(api, jobs_path(trial), "Job")
    pods = inventory(api, NAMESPACES + "/" + trial.name + "/pods", "Pod")
    for job in jobs:
        trial.verify(job, "Job", job_uid)
    for pod in pods:
        meta = pod["metadata"]
        trial.verify(pod, "Pod", meta.get("uid"))
        owner, = meta["ownerReferences"]
        if (not job_uid or owner["kind"] != "Job" or owner["uid"] != job_uid
                or owner["name"] != smoke.NAME or owner.get("controller") is not True):
            raise TrialError("Unexpected Pod owner in the trial namespace.")
    return jobs, pods


def cleanup(api, trial, uid, job_uid):
    require_namespace(api, trial, uid)
    api.check_inventory(trial.name)
    children(api, trial, job_uid)
    # Bind the delete to the object just inspected, even if its name is reused during the request.
    meta = require_namespace(api, trial, uid)["metadata"]
    if not isinstance(meta.get("resourceVersion"), str) or not meta["resourceVersion"]:
        raise TrialError("Missing namespace resource version.")
    preconditions = {"uid": uid, "resourceVersion": meta["resourceVersion"]}
    api.request(NAMESPACES + "/" + trial.name, "delete",
            {"apiVersion": "v1", "kind": "DeleteOptions", "preconditions": preconditions})
    end = time.monotonic() + 60
    while time.monotonic() < end:
        current = read_namespace(api, trial)
        if current is None:
            return {"state": "absent", "preconditions": preconditions, "confirmedAt": now().isoformat()}
        trial.verify(current, "Namespace", uid)
        time.sleep(1)
    raise TrialError("Namespace deletion was requested but absence was not confirmed.")


def failure(exc):
    if isinstance(exc, (Cancelled, KeyboardInterrupt)):
        return {"state": "cancelled"}
    reason = str(exc) if isinstance(exc, TrialError) else type(exc).__name__
    return {"state": "failed", "reason": reason}


def execute(api, trial, cancelled, *, workload=smoke):
    def checkpoint():
        if cancelled():
            raise Cancelled()
        if now() >= trial.expiry:
            raise TrialError("The trial lease expired.")

    receipt = {"namespace": trial.name, "task": trial.task, "owner": trial.owner, "revision": trial.revision,
               "expiresAt": trial.expiry.isoformat(), "startedAt": now().isoformat(), "setup": {},
               "test": {"state": "skipped"}, "cleanup": {"state": "not-created"}}
    uid = job_uid = None
    phase = "setup"
    try:
        checkpoint()
        receipt["setup"]["target"] = api.connect(workload.IMAGE)
        if read_namespace(api, trial):
            raise TrialError("Refusing to adopt an existing namespace.")
        checkpoint()
        receipt["cleanup"] = {"state": "unconfirmed", "reason": "No verified namespace creation receipt."}
        namespace = api.request(NAMESPACES, "create", trial.namespace())
        created = namespace["metadata"]["uid"]
        trial.verify(namespace, "Namespace", created)
        uid = created
        receipt["setup"]["namespaceUID"] = uid
        checkpoint()
        require_namespace(api, trial, uid)
        api.check_inventory(trial.name)
        children(api, trial, None)
        require_namespace(api, trial, uid)
        checkpoint()
        job = api.request(jobs_path(trial), "create", workload.job(trial.name, trial.labels, trial.annotations))
        created = job["metadata"]["uid"]
        trial.verify(job, "Job", created)
        job_uid = created
        receipt["setup"].update(state="created", jobUID=job_uid, image=workload.IMAGE, completedAt=now().isoformat())
        phase = "test"
        end = time.monotonic() + workload.DEADLINE + 20
        while time.monotonic() < end:
            checkpoint()
            require_namespace(api, trial, uid)
            jobs, pods = children(api, trial, job_uid)
            if len(jobs) != 1:
                raise TrialError("The trial Job is missing.")
            result = workload.outcome(jobs[0], pods)
            checkpoint()
            if result:
                receipt["test"] = {"state": "passed", **result}
                break
            time.sleep(1)
        else:
            raise TrialError("Timed out waiting for the smoke Job.")
    except (Exception, KeyboardInterrupt) as exc:
        receipt[phase].update(failure(exc))
    finally:
        if uid:
            try:
                receipt["cleanup"] = cleanup(api, trial, uid, job_uid)
            except (Exception, KeyboardInterrupt) as exc:
                receipt["cleanup"] = {"state": "unconfirmed", "reason": failure(exc).get("reason", "Interrupted")}
    receipt["finishedAt"] = now().isoformat()
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--task", required=True)
    parser.add_argument("--owner", required=True, help="Non-personal project or team ID")
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--run", action="store_true", help="Create, test and clean up one new local namespace")
    modes.add_argument("--dry-run", action="store_true", help="Print the offline plan (default)")
    args = parser.parse_args(argv)
    revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    try:
        trial = Trial(args.task, args.owner, revision)
    except ValueError as exc:
        parser.error(str(exc))

    print(json.dumps({"mode": "run" if args.run else "plan", **trial.plan()}), flush=True)
    if not args.run:
        return 0

    stopping = False

    def cancel(*_):
        nonlocal stopping
        stopping = True

    # Finish an in-flight create and record its UID before acting on cancellation.
    signal.signal(signal.SIGINT, cancel)
    signal.signal(signal.SIGTERM, cancel)
    with tempfile.TemporaryDirectory(prefix="ephemeral-cache-", dir=ROOT / "tools") as cache:
        receipt = execute(LocalKind(cache), trial, lambda: stopping)
    print(json.dumps(receipt), flush=True)
    if receipt["cleanup"]["state"] == "unconfirmed":
        return 2
    if stopping or any(receipt[step]["state"] == "cancelled" for step in ("setup", "test")):
        return 130
    return 0 if receipt["test"]["state"] == "passed" and receipt["cleanup"]["state"] == "absent" else 1


if __name__ == "__main__":
    raise SystemExit(main())
