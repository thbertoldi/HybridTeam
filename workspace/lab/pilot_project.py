"""Local Studio project for one operator-scoped Codex exercise, independent of Rancher."""

import json
import re
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
import codex_work as worker
from hybridteam_workspace.evidence import REVIEWED
from hybridteam_workspace.rancher import phase
from hybridteam_workspace.sources import Sources, activity_revision
from hybridteam_workspace.store import now
from lab.codex_review import ACCOUNT, NAMESPACE, CodexProject, catalog, verify_change

from lab import pilot_memory

REPO = "thbertoldi/HybridTeam"
SITE = {
    "id": "github",
    "kind": "github",
    "name": "GitHub",
    "base": "https://api.github.com",
    "projects": {REPO: {}},
}
SCOPE = {"site": "github", "project": REPO, "ref": "main"}
QUESTION = "What should change in HybridTeam as a follow-up to this activity?"
PREFIX = "hybridteam.local/"


def require(condition, message, status=409):
    if not condition:
        raise HTTPException(status, message)


def scope_from(path):
    scope = json.loads(path.read_text())
    expected = {
        "name",
        "project",
        "kind",
        "key",
        "baseCommit",
        "file",
        "test",
        "agent",
        "model",
        "effort",
        "skills",
        "context",
        "constraints",
        "acceptance",
    }
    if (
        set(scope) != expected
        or scope["project"] != REPO
        or scope["kind"] not in ("issue", "commit")
        or not re.fullmatch(r"[0-9a-f]{40}", scope["baseCommit"])
        or not re.fullmatch(
            r"[0-9a-f]{40}" if scope["kind"] == "commit" else r"[1-9][0-9]{0,12}", scope["key"]
        )
    ):
        raise ValueError("Choose a single public HybridTeam commit or issue and a specific local scope.")
    return scope


class PilotSources(Sources):
    """Resolve the launcher's local allowlist without inventing a catalog approval."""

    def __init__(self, project, transport):
        super().__init__([SITE], transport)
        self.project = project
        self.pin = {
            "name": "github-hybridteam",
            "version": "1.0.0",
            "generation": 1,
            "uid": worker.digest(SCOPE),
        }

    def catalog_options(self, rancher, token):
        rancher.who(token)
        return [{**SCOPE, "displayName": "HybridTeam on GitHub · local scope", "catalogRevision": self.pin}]

    def require_revision(self, rancher, token, revision, scope):
        rancher.who(token)
        require(
            revision == self.pin and all(scope.get(k) == v for k, v in SCOPE.items()),
            "This connection is outside the local GitHub scope.",
            403,
        )
        self.project.check_scope()


def bump(task):
    meta = task["metadata"]
    meta["generation"] += 1
    task["status"]["observedGeneration"] = meta["generation"]


class PilotProject(CodexProject):
    def __init__(self, folder, password, scope_path, *, enabled=False, memory=False, transport=None):
        super().__init__(folder / "runs", password, "https://project.invalid", "codex-pilot", NAMESPACE, None)
        self.scope_path = scope_path
        self.scope = scope_from(scope_path)
        self.enabled = enabled
        self.memory = memory
        self.transport = transport
        self.grant = worker.digest(self.scope)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.batch.mkdir(mode=0o700, exist_ok=True)
        # The scope is a trusted local file. No path or command comes from the browser.
        if self.scope["kind"] == "commit":
            worker.git("merge-base", "--is-ancestor", self.scope["key"], self.scope["baseCommit"])
        template = self.prepare("Local profile", self.brief("Local profile"))
        self.entries = catalog({"profile": template.task})
        self.entries[worker.AGENT]["spec"].update(
            displayName="Codex patch author",
            description="Propose edits to one supplied Python file. The operator checks the patch in isolation.",
            capabilities=template.task["status"]["plan"]["requiredCapabilities"],
        )
        self.requirements = {
            **template.task["spec"]["requirements"],
            "preferredAgent": worker.AGENT,
            "requiredSkills": list(worker.SKILLS),
        }

    def bind(self, store):
        self.store = store
        self.sources = PilotSources(self, self.transport)
        pin = self.sources.pin
        self.entries[pin["name"]] = {
            "metadata": {
                "name": pin["name"],
                "namespace": NAMESPACE,
                "uid": pin["uid"],
                "generation": pin["generation"],
                "resourceVersion": pin["uid"],
            },
            "spec": {
                "category": "Integration",
                "displayName": "HybridTeam on GitHub · local scope",
                "version": pin["version"],
                "settings": {"purpose": "activity", **SCOPE},
                "description": "Public GitHub reads for the local pilot. No project approval is recorded.",
            },
        }
        with store.db(write=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS pilot_tasks(name TEXT PRIMARY KEY, data TEXT NOT NULL)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS pilot_runs(grant TEXT PRIMARY KEY, execution TEXT UNIQUE NOT NULL)"
            )
            db.execute("DELETE FROM sessions")
            # The launcher holds an exclusive state lock. Never retry a possibly charged call after restart.
            for row in db.execute("SELECT data FROM pilot_tasks").fetchall():
                task = json.loads(row["data"])
                if phase(task) == "Running":
                    task["status"].update(
                        phase="Failed",
                        finishedAt=worker.now(),
                        message="Interrupted run. Check the execution ID before any further call.",
                    )
                    self.write(db, task)
            if self.memory:
                pilot_memory.initialize(self, db)
        return self.sources

    def register_memory(self, app, reader):
        pilot_memory.register(app, self, reader)

    def close(self):
        self.pool.shutdown(wait=True)
        self.http.close()

    def link_tasks(self, token, events):
        """Keep Studio provenance separate from run IDs found in upstream text."""
        imports = {event["id"]: event for event in events}
        for task in self.items(token, "engineeringtasks"):
            meta = task["metadata"]
            annotations = meta["annotations"]
            event = imports.get(annotations[PREFIX + "source"])
            if event and event["connection"] == annotations[PREFIX + "connection"]:
                event.setdefault("localTasks", []).append(
                    {
                        "name": meta["name"],
                        "phase": phase(task),
                        "current": annotations[PREFIX + "source-revision"] == event["sourceRevision"],
                    }
                )

    def session_info(self):
        available = self.enabled and not self.store.one(
            "SELECT 1 FROM pilot_runs WHERE grant=?", (self.grant,)
        )
        return {
            "codexPilot": True,
            "localMemory": self.memory,
            "memorySuggestions": self.memory,
            "codexRunEnabled": available,
            "codexScope": {key: self.scope[key] for key in ("project", "kind", "key")},
        }

    def check_scope(self):
        try:
            current = scope_from(self.scope_path)
        except (KeyError, TypeError, ValueError, OSError):
            current = None
        require(current == self.scope, "The local scope changed or was withdrawn. Stop and review it.", 403)

    def permitted(self, token, verb, resource, *args, **kwargs):
        return token == self.token and verb in {
            "engineeringtasks": ("list", "get", "create", "patch"),
            "catalogentries": ("list", "get"),
            "connections": ("manage",),
        }.get(resource, ())

    def brief(self, outcome):
        return {
            "outcome": outcome,
            **{key: self.scope[key] for key in ("context", "constraints", "acceptance")},
        }

    def prepare(self, request, brief):
        row = {k: self.scope[k] for k in ("name", "file", "test")}
        config = {k: self.scope[k] for k in ("agent", "model", "effort", "skills")}
        config["tasks"] = [{**row, "request": request, "brief": brief}]
        return worker.prepare(config, self.scope["baseCommit"], worker.CLI_VERSION)[row["name"]]

    def source(self, db, task, *, historical=False):
        ann = task["metadata"]["annotations"]
        event = db.execute("SELECT * FROM activity WHERE id=?", (ann.get(PREFIX + "source"),)).fetchone()
        require(
            event
            and event["connection"] == ann.get(PREFIX + "connection")
            and activity_revision(event) == ann.get(PREFIX + "source-revision"),
            "This import changed. Start a task from the current activity.",
        )
        require(
            historical or (event["kind"] == self.scope["kind"] and event["source_key"] == self.scope["key"]),
            "Only the GitHub activity in the local operator scope can start a task.",
            403,
        )
        connection = db.execute(
            """SELECT c.*,r.pin FROM connections c JOIN connection_catalog r
                                ON c.id=r.connection WHERE c.id=?""",
            (event["connection"],),
        ).fetchone()
        require(connection and connection["enabled"], "This GitHub connection is paused or unavailable.")
        cfg = dict(connection)
        self.sources.require_revision(self, self.token, json.loads(cfg["pin"]), cfg)
        return cfg, dict(event)

    def origin(self, db, task):
        return self.origin_for(*self.source(db, task))

    @staticmethod
    def origin_for(cfg, event):
        return {
            "kind": event["kind"],
            "key": event["source_key"],
            "project": cfg["project"],
            "url": event["url"],
            "revision": activity_revision(event),
            "connectionRevision": cfg["revision"],
        }

    @staticmethod
    def write(db, task):
        meta = task["metadata"]
        meta["resourceVersion"] = str(int(meta["resourceVersion"]) + 1)
        db.execute("UPDATE pilot_tasks SET data=? WHERE name=?", (json.dumps(task), meta["name"]))

    @staticmethod
    def read(db, name, expected=None):
        row = db.execute("SELECT data FROM pilot_tasks WHERE name=?", (name,)).fetchone()
        require(row, "Unknown task.", 404)
        task = json.loads(row["data"])
        if expected:
            require(
                all(task["metadata"][k] == expected[k] for k in ("uid", "resourceVersion")),
                "The task changed. Refresh before continuing.",
            )
        return task

    def create_task(self, data):
        self.check_scope()
        spec, meta = data["spec"], data["metadata"]
        require(len(spec["request"]) <= 1500, "Shorten the request to 1,500 characters.", 422)
        with self.store.db(write=True) as db:
            require(
                not db.execute("SELECT 1 FROM pilot_tasks WHERE name=?", (meta["name"],)).fetchone(),
                "Task already exists.",
            )
            self.source(db, data)
            meta.update(uid=str(uuid4()), resourceVersion="1", generation=1, creationTimestamp=worker.now())
            data["status"] = {
                "phase": "Clarifying",
                "classification": "engineering",
                "observedGeneration": 1,
                "question": {"id": "outcome", "text": QUESTION},
                "dialogue": [
                    {"role": "user", "text": spec["request"]},
                    {"role": "assistant", "text": QUESTION},
                ],
            }
            db.execute("INSERT INTO pilot_tasks VALUES (?,?)", (meta["name"], json.dumps(data)))
        return data

    def call(self, method, path, token=None, data=None, patch=False):
        self.who(token)
        if path == "/v3/tokens?action=logout" and method == "POST":
            return {}
        base = self.project + "/catalogentries"
        if method == "GET" and path == base:
            return {"items": list(self.entries.values())}
        if method == "GET" and path.startswith(base + "/"):
            entry = self.entries.get(path[len(base) + 1 :])
            require(entry, "Unknown entry.", 404)
            return entry
        base = self.project + "/engineeringtasks"
        if path == base:
            if method == "POST":
                return self.create_task(data)
            if method == "GET":
                return {
                    "items": [
                        json.loads(row["data"]) for row in self.store.rows("SELECT data FROM pilot_tasks")
                    ]
                }
        if path.startswith(base + "/"):
            name = path[len(base) + 1 :]
            if method == "GET":
                with self.store.db() as db:
                    task = self.read(db, name)
                if phase(task) == "Succeeded":
                    self.verify_delivery(task)
                return task
            if method == "PATCH" and patch:
                return self.update(name, data)
        raise HTTPException(403, "Operation outside the local pilot.")

    def verify_delivery(self, task):
        name = task["metadata"]["name"]
        folder = self.batch / name
        try:
            if not re.fullmatch(r"studio-[a-f0-9-]{36}", name) or folder.is_symlink():
                raise ValueError
            verify_change(folder / "task.json", task["status"])
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise HTTPException(409, "The saved patch and execution receipt cannot be verified.") from exc

    def compose(self, task, origin, db):
        spec, status = task["spec"], task["status"]
        require(
            spec["requirements"] == self.requirements,
            "Use the file, profile and skills in the local scope.",
            422,
        )
        try:
            job = self.prepare(spec["request"], spec["brief"])
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(
                409, "Check the scoped file, test and the single-line acceptance criterion."
            ) from exc
        plan = job.task["status"]["plan"]
        ref = pilot_memory.reference(self, db, spec.get("referenceDigest"))
        if ref:
            plan["memoryReference"] = ref
            job.prompt = worker.request(job.task, job.source)
            plan["promptSha256"] = worker.sha(job.prompt)
        require(
            job.task["spec"]["requirements"]["materials"] == self.requirements["materials"],
            "Source file changed during planning.",
        )
        plan.update(
            origin=origin,
            scopeSha256=self.grant,
            taskUID=task["metadata"]["uid"],
            planRevision=spec["planRevision"],
            adaptation={"memory": "enabled" if self.memory else "disabled"},
        )
        plan["fingerprint"] = worker.digest(plan)
        status.update(phase="Planned", plan=plan)
        job.task = task
        return job

    def update(self, name, data):
        fields = data["spec"]
        with self.store.db() as db:
            task = self.read(db, name, data["metadata"])
        status, spec = task["status"], task["spec"]
        p = phase(task)
        require(spec["requestedBy"] == ACCOUNT, "Only the local operator can change this task.", 403)
        if fields.get("action") == "elicit" and p == "Clarifying":
            answer = fields["answers"][-1]["answer"]
            require(len(answer) <= 1500, "Keep the outcome within 1,500 characters.", 422)
            status["dialogue"].append({"role": "user", "text": answer})
            status.update(
                phase="AwaitingConfirmation",
                answerCount=1,
                brief=self.brief(answer),
                suggestedRequirements=self.requirements,
            )
            status.pop("question", None)
        elif fields.get("action") == "plan" and p in ("AwaitingConfirmation", "Planned"):
            spec.update(fields)
            with self.store.db() as db:
                self.compose(task, self.origin(db, task), db)
            status["confirmedAt"] = worker.now()
        elif "evaluation" in fields and p == "Succeeded" and not spec.get("evaluation"):
            self.verify_delivery(task)
            annotations = data["metadata"].get("annotations", {})
            require(annotations.get(REVIEWED), "The delivery digest is required.")
            task["metadata"]["annotations"].update(annotations)
            status["evaluation"] = {**fields["evaluation"], "at": worker.now(), "by": ACCOUNT}
        else:
            raise HTTPException(409, "Unavailable action on this revision.")
        spec.update(fields)
        bump(task)
        with self.store.db(write=True) as db:
            self.read(db, name, data["metadata"])
            if fields.get("action") == "plan":
                self.check_reference(db, task)
            self.write(db, task)
        return task

    def check_reference(self, db, task):
        expected = task["status"]["plan"].get("memoryReference")
        current = pilot_memory.reference(self, db, task["spec"].get("referenceDigest"))
        require(expected == current, "The reference changed. Review the plan again.")

    def draft(self, task, **fields):
        from lab.pilot_lesson import draft

        require(
            self.memory and task["spec"]["requestedBy"] == ACCOUNT, "Local lesson export is disabled.", 403
        )
        if phase(task) == "Succeeded":
            self.verify_delivery(task)
        return draft(task, **fields)

    def dispatch(self, user, task, confirmed):
        meta, status = task["metadata"], task["status"]
        name = meta["name"]
        require(self.enabled, "Dispatch is disabled. Start the pilot with an explicit run allowance.", 403)
        require(
            confirmed and confirmed == status["plan"]["fingerprint"],
            "Inspect the current plan before dispatch.",
        )
        with self.store.db() as db:
            cfg, event = self.source(db, task)
            require(
                not db.execute("SELECT 1 FROM pilot_runs WHERE grant=?", (self.grant,)).fetchone(),
                "This local scope has used its one run.",
            )
        old = deepcopy(status["plan"])
        with self.store.db() as db:
            job = self.compose(task, self.origin_for(cfg, event), db)
        require(status["plan"] == old, "The plan inputs changed. Rebuild the plan before dispatch.")
        try:
            version = subprocess.check_output(
                ["codex", "--version"], timeout=10, text=True, env=worker.cli_environment()
            ).strip()
            require(version == worker.CLI_VERSION, "The installed Codex CLI changed.")
            require(
                not worker.regression(self.scope["file"], job.source, job.test),
                "The original file already passes this check.",
            )
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(409, "Cannot validate the local executor or original regression.") from exc
        self.sources.recheck_github(cfg, event)
        execution = "ht-" + uuid4().hex
        with self.store.db(write=True) as db:
            fresh = self.read(db, name, meta)
            self.check_reference(db, fresh)
            require(
                phase(fresh) == "Planned"
                and fresh["status"]["plan"] == old
                and self.origin(db, fresh) == old["origin"],
                "The task or source changed before dispatch.",
            )
            require(
                self.permitted(user["token"], "patch", "engineeringtasks", name)
                and fresh["spec"]["requestedBy"] == self.who(user["token"])
                and db.execute(
                    "SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                    (user["id"], ACCOUNT, now()),
                ).fetchone(),
                "Local permission expired.",
                403,
            )
            try:
                db.execute("INSERT INTO pilot_runs VALUES (?,?)", (self.grant, execution))
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "This scope has already been claimed.") from exc
            task["spec"]["action"] = "run"
            status.update(phase="Running", executionId=execution, startedAt=worker.now())
            bump(task)
            self.write(db, task)
        claimed = deepcopy(task)
        self.pool.submit(self.finish, job, execution, user["id"])
        return claimed

    def finish(self, job, execution, session_id):
        task = job.task
        name = task["metadata"]["name"]
        path = self.batch / name
        try:
            path.mkdir(mode=0o700)
            with self.store.db() as db:
                current = self.read(db, name, task["metadata"])
                self.check_reference(db, current)
                require(
                    phase(current) == "Running"
                    and current["status"]["executionId"] == execution
                    and self.origin(db, current) == task["status"]["plan"]["origin"]
                    and db.execute(
                        "SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                        (session_id, ACCOUNT, now()),
                    ).fetchone(),
                    "The source or session changed after dispatch.",
                )
            worker.work(job, path, execution_id=execution)
        except (OSError, ValueError, KeyError, RuntimeError, HTTPException, sqlite3.Error):
            task["status"].update(
                phase="Failed",
                finishedAt=worker.now(),
                message="Local worker stopped. Inspect the execution ID before retrying.",
            )
        with self.store.db(write=True) as db:
            current = self.read(db, name)
            if phase(current) == "Running" and current["status"]["executionId"] == execution:
                self.write(db, task)
        if self.memory and phase(task) == "Succeeded":
            with self.store.db(write=True) as db:
                pilot_memory.capture(self, db, self.read(db, name))
