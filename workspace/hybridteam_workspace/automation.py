"""Repeat an explicitly authorized task contract or synchronize a connection."""

import hashlib
import json
import logging
import threading

from fastapi import HTTPException

from .rancher import phase
from .sources import SourceReviewRequired
from .store import now

LOG = logging.getLogger(__name__)
ACTIVE = ("Queued", "Processing")
INTERVALS = (1, 15, 60, 360, 1440, 10080)
DELEGATION_TTL = 14 * 86400


def contract(task, owner):
    spec, status, meta = task["spec"], task.get("status", {}), task["metadata"]
    if (
        spec["requestedBy"] != owner
        or phase(task) != "Succeeded"
        or not status.get("plan", {}).get("fingerprint")
        or not status.get("run", {}).get("taskId")
    ):
        raise HTTPException(
            422, "Choose one of your completed project tasks with a recorded execution plan."
        )
    return {
        "uid": meta["uid"],
        "name": meta["name"],
        "request": spec["request"],
        "brief": spec["brief"],
        "requirements": spec["requirements"],
        "fingerprint": status["plan"]["fingerprint"],
        "agent": status["plan"]["agent"],
    }


def approved_request(saved):
    b = saved["brief"]
    return (
        "Outcome: "
        + b["outcome"]
        + "\nContext: "
        + b["context"]
        + "\nConstraints: "
        + b["constraints"]
        + "\nAcceptance: "
        + b["acceptance"]
    )


class Scheduler:
    def __init__(self, store, rancher, sources):
        self.store, self.rancher, self.sources = store, rancher, sources
        self.lock = threading.RLock()
        self.stop = threading.Event()

    def queue(self, db, rule_id, due, trigger):
        active = db.execute(
            "SELECT id FROM occurrences WHERE automation=? AND state IN ('Queued','Processing')",
            (rule_id,),
        ).fetchone()
        if active:
            return active["id"]
        uid = hashlib.sha256(f"{rule_id}:{trigger}:{due}".encode()).hexdigest()[:25]
        db.execute(
            """INSERT OR IGNORE INTO occurrences(id,automation,due,trigger,state)
                      VALUES(?,?,?,?,'Queued')""",
            (uid, rule_id, due, trigger),
        )
        return uid

    def enable(self, rule_id, session_token, owner, revision):
        with self.lock:
            rule = self.rule(rule_id, owner)
            if rule["revision"] != revision:
                raise HTTPException(409, "This schedule changed. Refresh it first.")
            if rule["enabled"]:
                return
            if rule["kind"] == "repeat":
                current = contract(self.rancher.task(session_token, rule["target"]), owner)
                if current != json.loads(rule["snapshot"]):
                    raise HTTPException(
                        409,
                        "The source contract changed. Create a new schedule after reviewing the task.",
                    )
                self.rancher.require(session_token, "create", "engineeringtasks")
            else:
                self.rancher.require_source_manager(session_token)
                rows = self.store.connections(rule["target"])
                if not rows or not rows[0]["enabled"]:
                    raise HTTPException(409, "The source connection is offline.")
                pin = json.loads(rule["snapshot"]).get("catalogRevision")
                if rows[0]["catalogRevision"] != pin:
                    raise HTTPException(
                        409, "The source revision changed. Create a schedule for the current connection."
                    )
                if pin:
                    self.sources.require_revision(self.rancher, session_token, pin, rows[0])
            if rule["key_id"]:
                try:
                    self.rancher.revoke(session_token, rule["key_id"])
                except HTTPException as exc:
                    if exc.status_code != 404:
                        raise
            key_id, token, expires = self.rancher.delegate(
                session_token, "HybridTeam schedule " + rule_id, DELEGATION_TTL
            )
            try:
                if expires <= now() + rule["minutes"] * 60:
                    raise HTTPException(
                        422, "The allowed credential lifetime is shorter than this schedule interval."
                    )
                if self.rancher.who(token) != owner:
                    raise HTTPException(403, "The delegated identity does not match the schedule owner.")
                with self.store.db(write=True) as db:
                    updated = db.execute(
                        """UPDATE automations SET enabled=1,credential=?,key_id=?,expires=?,
                       next_due=?,message='',revision=revision+1 WHERE id=? AND revision=? AND enabled=0""",
                        (
                            self.store.encrypt(token),
                            key_id,
                            expires,
                            now() + rule["minutes"] * 60,
                            rule_id,
                            revision,
                        ),
                    )
                    if updated.rowcount != 1:
                        raise HTTPException(409, "The schedule changed during authorization.")
            except Exception:
                self.rancher.revoke(session_token, key_id)
                raise

    def rule(self, rule_id, owner):
        rule = self.store.one("SELECT * FROM automations WHERE id=? AND owner=?", (rule_id, owner))
        if not rule:
            raise HTTPException(404, "Schedule not found.")
        return rule

    def pause(self, rule_id, owner, token, revision):
        with self.lock:
            rule = self.rule(rule_id, owner)
            with self.store.db(write=True) as db:
                saved = db.execute(
                    """UPDATE automations SET enabled=0, credential=NULL,revision=revision+1,
                    message='Paused by owner.' WHERE id=? AND revision=?""",
                    (rule_id, revision),
                )
                if saved.rowcount != 1:
                    raise HTTPException(409, "This schedule changed. Refresh it first.")
                db.execute(
                    """UPDATE occurrences SET state='Paused',finished=?,message='Paused by owner. Inspect any linked task.'
                              WHERE automation=? AND state IN ('Queued','Processing')""",
                    (now(), rule_id),
                )
            if rule["key_id"]:
                try:
                    self.rancher.revoke(token, rule["key_id"])
                except HTTPException as exc:
                    if exc.status_code not in (401, 404):
                        raise HTTPException(
                            502,
                            "Schedule paused. Rancher could not confirm revocation of its expiring key.",
                        ) from exc
                with self.store.db(write=True) as db:
                    db.execute("UPDATE automations SET key_id=NULL WHERE id=?", (rule_id,))

    def queue_now(self, rule_id, owner):
        with self.lock, self.store.db(write=True) as db:
            rule = db.execute(
                "SELECT * FROM automations WHERE id=? AND owner=?", (rule_id, owner)
            ).fetchone()
            if not rule or not rule["enabled"]:
                raise HTTPException(409, "Enable this schedule before requesting an occurrence.")
            return self.queue(db, rule_id, now(), "manual")

    def finish(self, occurrence, state, message, task=None):
        complete = state not in ACTIVE
        with self.store.db(write=True) as db:
            db.execute(
                """UPDATE occurrences SET state=?,message=?,finished=?,task=COALESCE(?,task)
                          WHERE id=? AND state IN ('Queued','Processing')""",
                (state, message, now() if complete else None, task, occurrence),
            )
            if complete:
                db.execute(
                    "UPDATE automations SET message=? WHERE id=(SELECT automation FROM occurrences WHERE id=?)",
                    (message, occurrence),
                )

    def advance(self, rule, tick):
        owner, token = rule["owner"], self.store.decrypt(rule["credential"])
        if self.rancher.who(token) != owner:
            raise HTTPException(403, "The delegation is no longer valid.")
        if rule["kind"] == "sync":
            self.rancher.require(token, "list", "engineeringtasks")
            self.rancher.require_source_manager(token)
            count = self.sources.sync(
                self.store, rule["target"], self.rancher, token, schedule=json.loads(rule["snapshot"])
            )
            self.finish(tick["id"], "Succeeded", f"Read {count} activities.")
            return
        saved = json.loads(rule["snapshot"])
        task_name = "scheduled-" + tick["id"]
        if tick["task"]:
            task = self.rancher.task(token, task_name)
        else:
            source = self.rancher.task(token, rule["target"])
            if contract(source, owner) != saved:
                self.finish(tick["id"], "Needs review", "The original task contract changed.")
                return
            task = self.rancher.create(
                token,
                owner,
                task_name,
                approved_request(saved),
                {
                    "hybridteam.local/automation": rule["id"],
                    "hybridteam.local/occurrence": tick["id"],
                    "hybridteam.local/source-task-uid": saved["uid"],
                },
            )
            self.finish(tick["id"], "Processing", "Submitted the authorized brief.", task_name)
        if (
            task["spec"]["requestedBy"] != owner
            or task["metadata"].get("annotations", {}).get("hybridteam.local/occurrence") != tick["id"]
        ):
            raise HTTPException(409, "The linked task identity changed.")
        state = phase(task)
        if state == "AwaitingConfirmation":
            self.rancher.patch(
                token,
                task,
                {
                    "action": "plan",
                    "brief": saved["brief"],
                    "requirements": saved["requirements"],
                    "planRevision": 1,
                },
            )
        elif state == "Planned":
            plan = task.get("status", {}).get("plan", {})
            if plan.get("ready") and plan.get("fingerprint") == saved["fingerprint"]:
                self.rancher.patch(token, task, {"action": "run"})
            else:
                self.finish(
                    tick["id"],
                    "Needs review",
                    "The current configuration differs from the authorized one.",
                    task_name,
                )
        elif state in ("Clarifying", "Blocked", "Succeeded", "Failed"):
            label = "Needs review" if state in ("Clarifying", "Blocked") else state
            self.finish(
                tick["id"],
                label,
                {
                    "Succeeded": "Substrate completed the task.",
                    "Failed": "Inspect the managed run.",
                    "Blocked": "The current project cannot dispatch this plan.",
                    "Clarifying": "The elicitor needs a person’s answer.",
                }[state],
                task_name,
            )

    def step(self):
        with self.lock:
            stamp = now()
            with self.store.db(write=True) as db:
                for rule in db.execute(
                    "SELECT * FROM automations WHERE enabled=1 AND next_due<=?", (stamp,)
                ).fetchall():
                    interval = rule["minutes"] * 60
                    slot = rule["next_due"] + ((stamp - rule["next_due"]) // interval) * interval
                    self.queue(db, rule["id"], slot, "timer")
                    db.execute(
                        "UPDATE automations SET next_due=? WHERE id=?", (slot + interval, rule["id"])
                    )
            for tick in self.store.rows(
                "SELECT * FROM occurrences WHERE state IN ('Queued','Processing') ORDER BY due"
            ):
                rule = self.store.one("SELECT * FROM automations WHERE id=?", (tick["automation"],))
                if not rule or not rule["enabled"]:
                    continue
                try:
                    if rule["expires"] <= stamp:
                        raise HTTPException(401, "The delegated credential expired.")
                    self.advance(rule, tick)
                except SourceReviewRequired as exc:
                    self.finish(tick["id"], "Needs review", exc.detail)
                except HTTPException as exc:
                    if exc.status_code in (401, 403):
                        with self.store.db(write=True) as db:
                            db.execute(
                                "UPDATE automations SET enabled=0,credential=NULL,revision=revision+1 WHERE id=?",
                                (rule["id"],),
                            )
                        self.finish(
                            tick["id"],
                            "Needs authorization",
                            "Rancher access expired or was revoked. Authorize the schedule again.",
                        )
                    elif exc.status_code in (409, 503) and stamp - tick["due"] < 600:
                        continue
                    else:
                        self.finish(tick["id"], "Failed", str(exc.detail)[:300])
                except (KeyError, ValueError):
                    self.finish(tick["id"], "Failed", "Provider or task data could not be processed.")

    def serve(self):
        while not self.stop.is_set():
            try:
                self.step()
            except Exception:
                LOG.exception("Unable to process workspace schedule state")
            self.stop.wait(3)
