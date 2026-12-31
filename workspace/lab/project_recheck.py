"""Independently re-run a verified delivery's assertions on a pinned local main revision."""

import json
import sqlite3
import subprocess
from uuid import uuid4

import delivery_payload
from fastapi import Depends, HTTPException, Response
from hybridteam_workspace.evidence import HEX, fingerprint
from hybridteam_workspace.store import now
from lab.codex_review import catalog
from lab.followup_cluster import ClusterError
from lab.pilot_memory import Strict
from lab.project_work import delivery, require, worker
from pydantic import Field

from lab import project_bundle, project_work

ROUTE = "/api/tasks/{name}/project-check"
ERRORS = (ValueError, TypeError, KeyError, AttributeError, IndexError, RecursionError,
          OSError, sqlite3.Error, subprocess.SubprocessError, RuntimeError)


class Authorization(Strict):
    execution: str = Field(min_length=1)
    preview: str = Field(pattern=HEX)
    requestId: str = Field(pattern=r"^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$")
    confirm: bool


def install(db):
    db.execute("""CREATE TABLE IF NOT EXISTS pilot_rechecks(
        request TEXT PRIMARY KEY, execution TEXT NOT NULL, preview TEXT NOT NULL,
        state TEXT NOT NULL, data TEXT NOT NULL, digest TEXT NOT NULL)""")
    db.execute("CREATE INDEX IF NOT EXISTS rechecks_by_execution ON pilot_rechecks(execution)")
    for row in db.execute("SELECT * FROM pilot_rechecks WHERE state='running'").fetchall():
        try:
            pending = _read(row)
        except (ValueError, TypeError, KeyError, RecursionError, HTTPException):
            # Leave unverifiable attempts intact. Only the affected delivery must fail closed.
            continue
        _update(db, pending, state="interrupted", finished=now())


def _read(row):
    if not row:
        return None
    data = json.loads(row["data"])
    require(row["digest"] == fingerprint(data) and all(
        row[key] == data[key] for key in ("request", "execution", "preview", "state")
    ), "The saved project check changed.")
    return data


def _update(db, item, **fields):
    updated = {**item, **fields}
    change = db.execute("""UPDATE pilot_rechecks SET state=?,data=?,digest=?
                           WHERE request=? AND state='running' AND digest=?""",
                        (updated["state"], json.dumps(updated), fingerprint(updated),
                         item["request"], fingerprint(item)))
    require(change.rowcount == 1, "The active check changed.")
    return updated


def _summary(item, inputs):
    if item is None:
        return None
    cleaned = item.get("job", {}).get("cleaned")
    if "job" in item and item["state"] != "running" and cleaned is not True:
        cleaned = False
    return {"commit": item["commit"], "state": item["state"], "created": item["created"],
            "environmentChanged": any(item["inputs"][key] != inputs[key] for key in ("runner", "target")),
            "checks": item.get("checks", {}), "suitePassed": item.get("suitePassed"),
            "cleaned": cleaned, "failure": item.get("failure")}


def _snapshot(project, db, user, name):
    """Only the original file set may travel, never the checkout or a newly imported dependency."""
    require(project.enabled and project.project_work and project.agent_cluster
            and project.permitted(user["token"], "patch", "engineeringtasks", name),
            "The project does not authorize test execution.", 403)
    task, item, _, receipt = project_bundle.verified_delivery(project, db, user, name)
    project.check_destination()
    cluster = project.agent_cluster
    status = task["status"]
    plan, execution = status["plan"], status["executionId"]
    components = catalog({"receipt": task})
    require(all(project.entries.get(part["name"]) == components[part["name"]]
                for part in plan["components"] if part["category"] in ("Tool", "Runtime")),
            "The approved test tool or runtime changed.", 403)
    target = cluster.public()
    granted = plan["kubernetes"]
    require(all(granted.get(key if key != "deadlineSeconds" else "checkDeadlineSeconds") == value
                for key, value in target.items()), "Review the changed Kubernetes destination.", 403)
    scope = project_work.task_scope(project, task)
    editable, deps = delivery.paths(scope["delivery"], scope["file"])
    require(set(deps) <= set(cluster.allowed_dependencies), "The test dependency grant changed.", 403)
    head = project_work.revision()
    worker.git("merge-base", "--is-ancestor", plan["baseCommit"], head)
    files = {path: worker.blob(head, path, module=True) for path in editable + deps}
    inputs = {"execution": execution, "receipt": receipt, "uid": task["metadata"]["uid"],
              "commit": head, "sources": delivery.pins(files), "project": project.grant, "plan": plan["fingerprint"],
              "test": item["digest"], "target": target, "runner": delivery_payload.fingerprint()}
    return inputs, item, files, plan["baseCommit"]


def _preview(project, db, user, name):
    inputs, item, files, base = _snapshot(project, db, user, name)
    last = _read(db.execute("SELECT * FROM pilot_rechecks WHERE execution=? ORDER BY rowid DESC LIMIT 1",
                            (inputs["execution"],)).fetchone())
    if last:
        require(last["inputs"]["plan"] == inputs["plan"]
                and last["inputs"]["test"] == inputs["test"], "The underlying delivery changed.")
    info = {"execution": inputs["execution"], "preview": fingerprint([inputs, fingerprint(last)]),
            "baseCommit": base, "commit": inputs["commit"], "cluster": inputs["target"]["target"],
            "namespace": inputs["target"]["namespace"], "files": list(files), "coverage": item["coverage"],
            "latest": _summary(last, inputs)}
    return info, inputs, item, files


def _inspect(project, user, name):
    try:
        with project.store.db() as db:
            db.execute("BEGIN")
            return _preview(project, db, user, name)[0]
    except ERRORS:
        raise HTTPException(409, "Cannot verify this delivery against the current main revision.") from None


def _reserve(project, user, name, body):
    from lab import project_recheck_job

    with project.store.db(write=True) as db:
        info, inputs, item, files = _preview(project, db, user, name)
        require(body.execution == info["execution"], "The execution changed.")
        previous = _read(db.execute("SELECT * FROM pilot_rechecks WHERE request=?", (body.requestId,)).fetchone())
        if previous:
            require(previous["execution"] == body.execution and previous["preview"] == body.preview,
                    "The request ID belongs to another check.")
            return None
        require(info["preview"] == body.preview and (not info["latest"] or info["latest"]["state"] != "running"),
                "Review the current revision and latest check before authorizing another Job.")
        groups = list(dict.fromkeys(g for g in info["coverage"].values() if g))
        require(groups, "No automated check for this delivery.")
        prepared = project_recheck_job.prepare(project.agent_cluster, files, item["test"], [*groups, None])
        running = {"request": body.requestId, "execution": body.execution, "preview": body.preview,
                   "dispatch": str(uuid4()), "owner": user["owner"], "created": now(), "state": "running",
                   "inputs": inputs, "commit": inputs["commit"]}
        db.execute("INSERT INTO pilot_rechecks VALUES (?,?,?,?,?,?)",
                   (body.requestId, body.execution, body.preview, "running", json.dumps(running), fingerprint(running)))
    return running, prepared, groups, info["coverage"]


def _run(project, user, name, running, prepared, groups, coverage):
    from lab import project_recheck_job

    def verify():
        with project.store.db() as db:
            db.execute("BEGIN")
            inputs = _snapshot(project, db, user, name)[0]
            current = _read(db.execute("SELECT * FROM pilot_rechecks WHERE request=?", (running["request"],)).fetchone())
            require(inputs == running["inputs"] and current == running, "The authorized inputs changed.")

    def checkpoint(job):
        nonlocal running
        with project.store.db(write=True) as db:
            running = _update(db, running, job=job.copy())

    try:
        values = project_recheck_job.run(project.agent_cluster, running["dispatch"], prepared, verify, checkpoint)
        if (len(values) != len(groups) + 1 or not all(type(value) is bool for value in values)
                or running["job"].get("cleaned") is not True):
            raise ValueError("Incomplete project check.")
        results = dict(zip(groups, values[:-1], strict=True))
        outcome = {"state": "completed", "suitePassed": values[-1],
                   "checks": {key: results.get(group) for key, group in coverage.items()}}
    except HTTPException:
        outcome = {"state": "failed", "failure": "authorization"}
    except ClusterError:
        outcome = {"state": "failed", "failure": "cluster"}
    except ERRORS:
        outcome = {"state": "failed", "failure": "verification"}
    with project.store.db(write=True) as db:
        _update(db, running, finished=now(), **outcome)


def register(app, project, reader):
    operator = Depends(reader)

    @app.get(ROUTE)
    def inspect(name: str, response: Response, user=operator):
        response.headers["Cache-Control"] = "no-store"
        return _inspect(project, user, name)

    @app.post(ROUTE)
    def run(name: str, body: Authorization, response: Response, user=operator):
        response.headers["Cache-Control"] = "no-store"
        require(body.confirm, "Confirm one test Job on the displayed main revision.", 422)
        try:
            reservation = _reserve(project, user, name, body)
            if reservation:
                _run(project, user, name, *reservation)
        except ERRORS:
            raise HTTPException(409, "Cannot confirm the project check. Inspect the latest attempt.") from None
        return _inspect(project, user, name)
