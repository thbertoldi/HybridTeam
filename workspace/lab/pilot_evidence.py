"""Keep operator material separate from the immutable local execution receipt."""

from contextlib import nullcontext

from fastapi import HTTPException
from hybridteam_workspace.evidence import (
    ATTACHMENTS,
    REVIEWED,
    binding,
    checked_review,
    fingerprint,
    references,
)
from hybridteam_workspace.rancher import phase
from lab.codex_review import ACCOUNT


class EvidenceTransaction:
    """Use the existing evidence store API inside the caller's task transaction."""

    def __init__(self, db, artifacts):
        self.connection = db
        self.artifacts = artifacts

    def db(self, write=False):
        if write and not self.connection.in_transaction:
            raise RuntimeError("Staging requires a task transaction.")
        return nullcontext(self.connection)

    def rows(self, sql, args):
        return self.connection.execute(sql, args).fetchall()

    def one(self, sql, args):
        return self.connection.execute(sql, args).fetchone()


def verified_execution(task, db, artifacts, *, history=False):
    """Separate the original execution from the verified digest of the run and its attachments."""
    meta, spec, status = task["metadata"], task["spec"], task["status"]
    annotations = meta["annotations"]
    key, ids = binding(task), references(task)
    if (
        phase(task) != "Succeeded"
        or not key
        or ids is None
        or spec["requestedBy"] != ACCOUNT
        or (ATTACHMENTS in annotations and not ids)
    ):
        raise HTTPException(409, "A verified local execution is required.")
    digest = fingerprint([key, ids])
    if ids:
        report = checked_review(
            task, EvidenceTransaction(db, artifacts), digest, verify_images=True, history=history
        )
        criteria = {c["id"] for c in report["criteria"]}
        if any(
            item["by"] != ACCOUNT or "runner" in item or item["criterion"] not in criteria
            for item in report["items"]
        ):
            raise HTTPException(409, "The operator or criterion of a review item changed.")
    if REVIEWED in annotations or "evaluation" in spec or "evaluation" in status:
        decision, recorded = spec.get("evaluation"), status.get("evaluation")
        if not (
            decision
            and recorded
            and recorded.get("by") == ACCOUNT
            and recorded.get("at")
            and decision["verdict"] in ("accepted", "needs-work")
            and decision["comment"]
            and all(decision[k] == recorded[k] for k in ("verdict", "comment"))
            and decision.get("followupDigest") == recorded.get("followupDigest")
            and annotations.get(REVIEWED) == digest
        ):
            raise HTTPException(409, "The decision does not cover the current evidence.")
    # Do not replace the owner's digest with a synthetic acceptance of the execution alone.
    execution = {
        **task,
        "metadata": {
            **meta,
            "annotations": {k: v for k, v in annotations.items() if k not in (ATTACHMENTS, REVIEWED)},
        },
        "spec": {k: v for k, v in spec.items() if k != "evaluation"},
        "status": {k: v for k, v in status.items() if k != "evaluation"},
    }
    return execution, digest


def same_execution(saved, execution):
    """The worker and the project advance revision counters independently after saving a receipt."""
    if phase(saved) != "Succeeded":
        return False
    return fingerprint(
        {
            **saved,
            "metadata": {
                **saved["metadata"],
                "generation": execution["metadata"]["generation"],
                "resourceVersion": execution["metadata"]["resourceVersion"],
            },
            "status": {
                **saved["status"],
                "observedGeneration": execution["status"]["observedGeneration"],
            },
        }
    ) == fingerprint(execution)
