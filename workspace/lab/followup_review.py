"""Tie the owner's decision to the additional checks visible for this evidence revision."""

from fastapi import Depends, HTTPException
from hybridteam_workspace.store import now
from lab.codex_review import ACCOUNT
from lab.pilot_memory import check

from lab import pilot_followup


def check_decision(db, execution, receipt, decision):
    # The caller holds the write transaction for a new assessment. These records can
    # change without changing the task resource version or its original evidence.
    records = pilot_followup.review(db, execution, receipt)
    check(not any(item["state"] in ("planning", "running") for item in records["items"]),
          "Wait for the additional check to finish before deciding.")
    check(decision.get("followupDigest", "") == records["digest"],
          "Additional checks changed. Review the current observations before deciding.")


def _summary(item):
    proposal = item.get("proposal") or {}
    return {
        **{key: item[key] for key in ("id", "turn", "criterion", "state", "created")},
        "title": proposal.get("title") or "",
        "finished": item.get("finished"),
        "runner": item["environment"]["runner"],
        "observation": item.get("observation"),
    }


def include(project, user, task, report):
    """Keep private code and the dialogue out of task polling and the immutable receipt."""
    execution = task["status"].get("executionId")
    if not execution or user["owner"] != task["spec"]["requestedBy"] or user["owner"] != ACCOUNT:
        return
    with project.store.db() as db:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pilot_followups'").fetchone():
            return
        versions = db.execute("SELECT DISTINCT receipt FROM pilot_followups WHERE execution=?", (execution,)).fetchall()
        if not versions:
            return
        project.read(db, task["metadata"]["name"], task["metadata"])
        current = pilot_followup.review(db, execution, report["digest"])
        previous = []
        for version in versions:
            if version["receipt"] != report["digest"]:
                older = pilot_followup.review(db, execution, version["receipt"])
                previous.extend(_summary(item) for item in older["items"])
        report["followups"] = {
            "digest": current["digest"],
            "items": [_summary(item) for item in current["items"]],
            "previous": previous,
        }


def register(app, project, reader):
    operator = Depends(reader)

    @app.get("/api/tasks/{name}/followups/{request_id}")
    def observation(name: str, request_id: str, user=operator):
        # Withdrawing generation permission does not erase evidence already reviewed.
        with project.store.db() as db:
            db.execute("BEGIN")
            task = project.read(db, name)
            check(user["owner"] == project.who(user["token"]) == task["spec"]["requestedBy"] == ACCOUNT
                  and project.permitted(user["token"], "get", "engineeringtasks", name)
                  and db.execute("SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                                 (user["id"], ACCOUNT, now())).fetchone(),
                  "Only the owner can inspect this check.", 403)
            execution, receipt = project.verify_delivery(db, task)
            records = pilot_followup.review(db, execution["status"]["executionId"], receipt)
            for item in records["items"]:
                if item["id"] == request_id:
                    return {"execution": records["execution"], "receipt": receipt, "digest": records["digest"],
                            "item": item}
        raise HTTPException(404, "No such check for this evidence revision.")
