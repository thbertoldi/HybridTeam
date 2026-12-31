"""Local Studio project for confirmed Codex deliveries, independent of Rancher."""

import json
import os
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
import agent_protocol
import codex_work as worker
from hybridteam_workspace.evidence import (
    ATTACHMENTS,
    REVIEWED,
    references,
    stage_evidence,
)
from hybridteam_workspace.rancher import phase
from hybridteam_workspace.request_language import portuguese
from hybridteam_workspace.sources import activity_revision
from hybridteam_workspace.store import now
from lab.codex_review import (
    ACCOUNT,
    NAMESPACE,
    CodexProject,
    catalog,
    read_file,
    verify_change,
)
from lab.pilot_evidence import EvidenceTransaction, same_execution, verified_execution
from lab.pilot_sources import REPO, SCOPE, PilotSources

from lab import (
    agent_execution,
    followup_review,
    pilot_conversation,
    pilot_elicitation,
    pilot_followup,
    pilot_learning,
    pilot_memory,
    pilot_opinion,
    pilot_sources,
    project_work,
)

SITE = pilot_sources.SITE
QUESTION = "What should change in the project as a result of this activity?"
DOCUMENT_QUESTION = "Who will use the delivery, and what should they be able to do after reading it?"
PREFIX = "hybridteam.local/"


def require(condition, message, status=409):
    if not condition:
        raise HTTPException(status, message)


def is_document(task):
    return task.get("status", {}).get("classification") == "document"


def scope_from(path, *, documents=False):
    scope = json.loads(path.read_text())
    if isinstance(scope, dict) and scope.get("kind") == "project":
        return project_work.validate(scope, REPO)
    if documents and set(scope) == {"project", "model", "effort"} and scope["project"] == REPO:
        from lab.pilot_documents import profile
        profile(scope)
        return scope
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
        set(scope) not in (expected, expected | {'delivery'})
        or scope["project"] != REPO
        or scope["kind"] not in ("issue", "commit")
        or not re.fullmatch(r"[0-9a-f]{40}", scope["baseCommit"])
        or not re.fullmatch(
            r"[0-9a-f]{40}" if scope["kind"] == "commit" else r"[1-9][0-9]{0,12}", scope["key"]
        )
    ):
        raise ValueError("Choose a single public HybridTeam commit or issue and a specific local scope.")
    return scope


def bump(task):
    meta = task["metadata"]
    meta["generation"] += 1
    task["status"]["observedGeneration"] = meta["generation"]


class PilotProject(CodexProject):
    def __init__(self, folder, password, scope_path, *, enabled=False, memory=False, transport=None,
                 documents=False, project_runs=False):
        super().__init__(folder / "runs", password, "https://project.invalid", "codex-pilot", NAMESPACE, None)
        self.scope_path = scope_path
        self.scope = scope_from(scope_path, documents=documents)
        self.agent_cluster = agent_execution.configured(self.scope["project"])
        self.has_code = "kind" in self.scope
        self.project_work = self.scope.get("kind") == "project"
        if self.project_work and (enabled or not self.agent_cluster):
            raise ValueError("Project work requires an agent destination and its own per-task authorization.")
        if project_runs and not self.project_work:
            raise ValueError("Use a project policy for per-task execution.")
        self.enabled = self.has_code and (project_runs if self.project_work else enabled)
        self.documents = documents
        self.local_admin = False
        self.learning = False
        self.memory = memory
        self.transport = transport
        self.grant = worker.digest(self.scope)
        self.workers = int(os.environ.get("HT_CODEX_PROJECT_WORKERS", "1")) if self.project_work else 1
        if self.workers < 1:
            raise ValueError("Set a positive number of parallel project executions.")
        self.pool = ThreadPoolExecutor(max_workers=self.workers)
        self.batch.mkdir(mode=0o700, exist_ok=True)
        self.entries = {}
        if self.project_work:
            project_work.code_profile(self)
        elif self.has_code:
            self.configure_code()

    def configure_code(self):
        # The scope is a trusted local file. No path or command comes from the browser.
        if self.scope["kind"] == "commit":
            worker.git("merge-base", "--is-ancestor", self.scope["key"], self.scope["baseCommit"])
        template = self.prepare("Local profile", self.brief("Local profile"))
        if self.agent_cluster:
            plan = template.task["status"]["plan"]
            agent_protocol.bind(plan, agent_execution.destination(self.agent_cluster, plan), document=False)
        self.entries = catalog({"profile": template.task})
        self.entries[worker.AGENT]["spec"].update(
            displayName="Codex patch author",
            description=template.task["status"]["plan"]["summary"] if self.agent_cluster else
            "Propose a change within the supplied Python modules. The operator checks it in isolation.",
            capabilities=template.task["status"]["plan"]["requiredCapabilities"],
        )
        self.requirements = {
            **template.task["spec"]["requirements"],
            "preferredAgent": worker.AGENT,
            "requiredSkills": list(self.scope["skills"]),
        }

    def login(self, username, password):
        if self.local_admin:
            require(username == "admin", "Use the local admin login.", 401)
            username = ACCOUNT
        return super().login(username, password)

    def bind(self, store):
        if self.documents:
            from lab import pilot_documents
            profile = pilot_documents.profile(self.scope)
            if self.agent_cluster:
                agent_protocol.bind(profile, agent_execution.destination(self.agent_cluster, profile), document=True)
            entries = catalog({"documents": {"status": {"plan": profile}}})
            entries[profile["agent"]]["spec"].update(
                displayName="Document author", description=profile["summary"],
                capabilities=profile["requiredCapabilities"],
            )
            self.entries.update(entries)
        self.agent_profiles = {name: deepcopy(entry) for name, entry in self.entries.items()
                               if entry["spec"]["category"] == "Agent"}
        self.store = store
        if self.project_work:
            project_work.install(self)
        self.opinion = pilot_opinion.install(self)
        self.conversation = pilot_conversation.install(self)
        self.followup = pilot_followup.install(self)
        self.elicitor = pilot_elicitation.install(self)
        self.sources = PilotSources(self, self.transport)
        if self.has_code:
            self.add_source()
        with store.db(write=True) as db:
            db.execute("CREATE TABLE IF NOT EXISTS pilot_tasks(name TEXT PRIMARY KEY, data TEXT NOT NULL)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS pilot_runs(grant TEXT PRIMARY KEY, execution TEXT UNIQUE NOT NULL)"
            )
            db.execute("DELETE FROM sessions")
            # The launcher holds an exclusive state lock. Never retry a possibly charged call after restart.
            for row in db.execute("SELECT data FROM pilot_tasks").fetchall():
                task = json.loads(row["data"])
                if phase(task) == "Queued":
                    project_work.withdraw(self, db, task, "restart")
                elif phase(task) == "Running":
                    if "kubernetes" in task["status"].get("plan", {}) and "run" in task["status"]:
                        task["status"]["run"]["state"] = "TASK_STATE_FAILED"
                    task["status"].update(
                        phase="Failed",
                        finishedAt=worker.now(),
                        message="Interrupted run. Check the execution ID before any further call.",
                    )
                    self.write(db, task)
            if self.memory:
                pilot_memory.initialize(self, db)
        return self.sources

    def add_source(self):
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

    def register_memory(self, app, reader):
        pilot_memory.register(app, self, reader)
        self.learning = pilot_learning.register(app, self, reader)

    def learning_usage(self, user, tasks):
        """Keep additional calls separate from executor totals and never expose the proposal."""
        with self.store.db() as db:
            db.execute("BEGIN")
            executions = {r["execution"] for r in db.execute("SELECT execution FROM pilot_learning")}
            for task in tasks:
                if task["status"].get("executionId") not in executions:
                    continue
                name = task["metadata"]["name"]
                try:
                    _, info, receipt = pilot_learning.verified(self, db, user, name)
                    result = pilot_learning.describe(db, info, receipt)
                except HTTPException:
                    # An unverifiable proposal cannot supply trusted token counts.
                    continue
                yield {
                    "task": name, "delivery": "document" if is_document(task) else "code",
                    "deliveredAt": task["status"].get("finishedAt"),
                    "model": info["model"], "state": result["state"],
                    **pilot_learning.turn_usage(result.get("usage", {})),
                }

    def design_usage(self, user, tasks):
        return project_work.design_usage(self, user, tasks)

    def close(self):
        self.pool.shutdown(wait=True)
        self.http.close()

    def link_tasks(self, token, events):
        """Keep Studio provenance separate from run IDs found in upstream text."""
        imports = {event["id"]: event for event in events}
        for task in self.items(token, "engineeringtasks"):
            meta = task["metadata"]
            annotations = meta["annotations"]
            event = imports.get(annotations.get(PREFIX + "source"))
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
            "projectWork": self.project_work,
            **({"projectWorkers": self.workers} if self.project_work else {}),
            "elicitor": self.elicitor,
            "publicForges": self.sources.is_public_forge("public-github"),
            "documentTasks": self.documents,
            "localMemory": self.memory,
            "codexOpinion": {**self.opinion, "scope": self.grant} if self.opinion else None,
            "codexConversation": {**self.conversation, "scope": self.grant} if self.conversation else None,
            "codexFollowup": self.followup,
            "codexLearning": self.memory and self.learning,
            "caseExport": self.memory and self.has_code,
            "memorySuggestions": self.memory,
            "codexRunEnabled": available,
            "codexDelivery": self.project_work or self.scope.get("delivery") is not None,
            "codexScope": {key: self.scope[key] for key in ("project", "kind", "key")} if self.has_code else None,
        }

    def check_scope(self):
        try:
            current = scope_from(self.scope_path, documents=self.documents)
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
        options = ({"delivery": self.scope["delivery"], "check_criteria": self.scope["acceptance"]}
                   if "delivery" in self.scope else {})
        return worker.prepare(config, self.scope["baseCommit"], worker.CLI_VERSION, **options)[row["name"]]

    def source(self, db, task, *, historical=False):
        require(self.has_code, "Imported code tasks are disabled.", 403)
        ann = task["metadata"]["annotations"]
        event = db.execute("SELECT * FROM activity WHERE id=?", (ann.get(PREFIX + "source"),)).fetchone()
        require(
            event
            and event["connection"] == ann.get(PREFIX + "connection")
            and activity_revision(event) == ann.get(PREFIX + "source-revision"),
            "This import changed. Start a task from the current activity.",
        )
        require(
            historical or (self.project_work and event["kind"] in ("issue", "commit"))
            or (event["kind"] == self.scope["kind"] and event["source_key"] == self.scope["key"]),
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
        if is_document(task):
            require(self.documents and not task["metadata"]["annotations"].get(PREFIX + "source"),
                    "Direct document execution is disabled.", 403)
            return None
        if project_work.internal(task):
            return project_work.request_origin(self, task)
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

    def code_annotations(self, name, request):
        require(self.project_work, "This project cannot accept direct code requests.", 403)
        stamp = worker.digest([self.scope["project"], name, request])
        return {project_work.INTERNAL: "true", project_work.REVISION: stamp}

    def create_task(self, data):
        self.check_scope()
        spec, meta = data["spec"], data["metadata"]
        internal = project_work.internal(data)
        direct = self.documents and not internal and not meta["annotations"].get(PREFIX + "source")
        if internal:
            require(meta["annotations"] == self.code_annotations(meta["name"], spec["request"]),
                    "Invalid project origin.", 403)
        if self.project_work and not direct:
            meta["annotations"][project_work.BASE] = project_work.revision()
        question = DOCUMENT_QUESTION if direct else QUESTION
        if portuguese(spec["request"]):
            question = ("Quem vai usar o resultado e o que deve conseguir fazer com ele?" if direct
                        else "O que precisa mudar no projeto a partir dessa atividade?")
        if internal:
            question = ("Qual resultado verificável você espera dessa mudança?" if portuguese(spec["request"])
                        else "What observable outcome should this change produce?")
        require(direct or self.project_work or self.scope.get("delivery") or len(spec["request"]) <= 1500, "Shorten the request to 1,500 characters.", 422)
        with self.store.db(write=True) as db:
            require(
                not db.execute("SELECT 1 FROM pilot_tasks WHERE name=?", (meta["name"],)).fetchone(),
                "Task already exists.",
            )
            if not direct and not internal:
                _, event = self.source(db, data)
                if self.project_work and event["kind"] == "commit":
                    project_work.check_commit(data, event["source_key"])
            meta.update(uid=str(uuid4()), resourceVersion="1", generation=1, creationTimestamp=worker.now())
            data["status"] = {
                "phase": "Clarifying",
                "classification": "document" if direct else "engineering",
                "reviewType": "docs" if direct else "change",
                "observedGeneration": 1,
                "question": {"id": "outcome", "text": question},
                "dialogue": [
                    {"role": "user", "text": spec["request"]},
                    {"role": "assistant", "text": question},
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
                    db.execute("BEGIN")
                    task = self.read(db, name)
                    annotations = task["metadata"].get("annotations") or {}
                    if phase(task) == "Succeeded" or ATTACHMENTS in annotations or REVIEWED in annotations:
                        self.verify_delivery(db, task, history=True)
                return task
            if method == "PATCH" and patch:
                return self.update(name, data)
        raise HTTPException(403, "Operation outside the local pilot.")

    def verify_delivery(self, db, task, *, history=False):
        name = task["metadata"]["name"]
        folder = self.batch / name
        try:
            if not re.fullmatch(r"studio-[a-f0-9-]{36}", name) or folder.is_symlink():
                raise ValueError
            execution, receipt = verified_execution(task, db, self.store.artifacts, history=history)
            status = execution["status"]
            if decision := task["status"].get("evaluation"):
                followup_review.check_decision(db, status["executionId"], receipt, decision)
            require(
                db.execute(
                    "SELECT 1 FROM pilot_runs WHERE grant=? AND execution=?",
                    (status["plan"]["scopeSha256"], status["executionId"]),
                ).fetchone(),
                "Missing execution claim.",
            )
            if is_document(task):
                from lab import pilot_documents
                pilot_documents.verify(folder, execution)
            else:
                path = folder / "task.json"
                saved = json.loads(read_file(path))
                if not same_execution(saved, execution):
                    raise ValueError
                verify_change(path, status)
                if "kubernetes" in status["plan"]:
                    agent_protocol.validate_receipt(status["plan"], status["run"], document=False)
            return execution, receipt
        except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError) as exc:
            item = "document" if is_document(task) else "patch"
            raise HTTPException(409, f"The saved {item} and execution receipt cannot be verified.") from exc

    def compose(self, task, origin, db):
        spec, status = task["spec"], task["status"]
        if self.project_work and not is_document(task):
            self.check_scope()
            require(self.permitted(self.token, "patch", "engineeringtasks", task["metadata"]["name"]),
                    "Project access is required.", 403)
        self.check_destination()
        if is_document(task):
            from lab import pilot_documents
            req = spec["requirements"]
            require(self.documents and origin is None and req.get("source") == "brief"
                    and req.get("preferredAgent") == "codex-document-author" and not req.get("requiredSkills"),
                    "Use the direct document profile with supplied materials.", 422)
            ref = pilot_memory.reference(self, db, spec.get("referenceDigest"))
            try:
                config = {**self.scope, "memory": self.memory}
                if self.agent_cluster:
                    config["kubernetes"] = agent_execution.destination(self.agent_cluster, {})
                return pilot_documents.prepare(task, config, ref)
            except (ValueError, KeyError, TypeError) as exc:
                raise HTTPException(422, "Check the document brief and materials.") from exc
        require(
            spec["requirements"] == self.requirements,
            "Use the file, profile and skills in the local scope.",
            422,
        )
        ref = pilot_memory.reference(self, db, spec.get("referenceDigest"))
        try:
            job = (project_work.prepare(self, db, task, origin, ref) if self.project_work
                   else self.prepare(spec["request"], spec["brief"]))
        except (ValueError, KeyError, OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(
                409, "Check the scoped modules, test and acceptance criteria."
            ) from exc
        plan = job.task["status"]["plan"]
        if self.agent_cluster:
            agent_protocol.bind(plan, agent_execution.destination(self.agent_cluster, plan), document=False)
        if ref:
            plan["memoryReference"] = ref
            job.prompt = worker.request(job.task, job.source)
            plan["promptSha256"] = worker.sha(job.prompt)
        require(
            self.project_work or job.task["spec"]["requirements"]["materials"] == self.requirements["materials"],
            "Source file changed during planning.",
        )
        plan.update(
            origin=origin,
            scopeSha256=project_work.task_grant(self, task),
            taskUID=task["metadata"]["uid"],
            planRevision=spec["planRevision"],
            adaptation={"memory": "enabled" if self.memory else "disabled"},
        )
        plan["fingerprint"] = worker.digest(plan)
        status.update(phase="Planned", plan=plan)
        job.task = task
        return job

    def register_elicitation(self, app, reader):
        if self.project_work:
            project_work.register(app, self, reader)
        if self.opinion:
            pilot_opinion.register(app, self, reader)
        if self.conversation:
            pilot_conversation.register(app, self, reader)
        if self.followup:
            pilot_followup.register(app, self, reader)
        followup_review.register(app, self, reader)
        if self.elicitor:
            pilot_elicitation.register(app, self, reader)

    def requirements_for(self, task):
        return ({"source": "brief", "materials": "", "preferredAgent": "codex-document-author",
                 "requiredSkills": []} if is_document(task) else self.requirements)

    def include_followups(self, user, task, report):
        followup_review.include(self, user, task, report)

    def update(self, name, data):
        fields = data["spec"]
        with self.store.db() as db:
            task = self.read(db, name, data["metadata"])
        status, spec = task["status"], task["spec"]
        p = phase(task)
        require(spec["requestedBy"] == ACCOUNT, "Only the local operator can change this task.", 403)
        if fields.get("action") == "elicit" and p == "Clarifying":
            answer = fields["answers"][-1]["answer"]
            direct = is_document(task)
            require((not direct and (self.project_work or self.scope.get("delivery"))) or len(answer) <= (3000 if direct else 1500),
                    "Shorten the requested outcome.", 422)
            status["dialogue"].append({"role": "user", "text": answer})
            status.update(
                phase="AwaitingConfirmation",
                answerCount=status.get("answerCount", 0) + 1,
                brief={
                    "outcome": answer,
                    "context": spec["request"] if len(spec["request"]) <= 3000 else "",
                    "constraints": ("Use as informações fornecidas. Indique suposições e evidências que faltam."
                                    if portuguese(spec["request"]) else
                                    "Use only the supplied information. Flag assumptions and missing evidence."),
                    "acceptance": "",
                } if direct else (project_work.brief_for(spec["request"], answer)
                                  if self.project_work else self.brief(answer)),
                suggestedRequirements=self.requirements_for(task),
            )
            status.pop("question", None)
        elif fields.get("action") == "plan" and p in ("AwaitingConfirmation", "Planned"):
            spec.update(fields)
            with self.store.db() as db:
                self.compose(task, self.origin(db, task), db)
            status["confirmedAt"] = worker.now()
        elif (
            set(fields) == {"evaluation"} and p == "Succeeded"
            and not spec.get("evaluation") and not status.get("evaluation")
        ):
            annotations = data["metadata"].get("annotations", {})
            require(set(annotations) == {REVIEWED}, "The delivery digest is required.")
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
            if "evaluation" in fields:
                self.verify_delivery(db, task)
            self.write(db, task)
        return task

    def attach_evidence(self, user, task, body):
        """Stage and publish under one revision lock, including rollback of any rejected PNGs."""
        meta = task["metadata"]
        with self.store.db(write=True) as db:
            task = self.read(db, meta["name"], meta)
            require(phase(task) == "Succeeded", "Review a successful local execution first.")
            require(
                user["owner"] == task["spec"]["requestedBy"] == self.who(user["token"]) == ACCOUNT
                and db.execute(
                    "SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                    (user["id"], ACCOUNT, now()),
                ).fetchone(),
                "An active local operator session is required.",
                403,
            )
            uid = stage_evidence(task, EvidenceTransaction(db, self.store.artifacts), user["owner"], body)
            task["metadata"]["annotations"][ATTACHMENTS] = ",".join([*references(task), uid])
            self.verify_delivery(db, task)
            self.write(db, task)
        return task

    def check_reference(self, db, task):
        if self.project_work and not is_document(task) and phase(task) in ("Planned", "Queued", "Running"):
            self.check_scope()
            self.check_destination()
            require(self.permitted(self.token, "patch", "engineeringtasks", task["metadata"]["name"]),
                    "Project access is required.", 403)
            project_work.check_selection(db, task)
            project_work.profile(self)
        expected = task["status"]["plan"].get("memoryReference")
        current = pilot_memory.reference(self, db, task["spec"].get("referenceDigest"))
        require(expected == current, "The reference changed. Review the plan again.")

    def draft(self, task, **fields):
        from lab.pilot_lesson import draft

        require(
            self.memory and task["spec"]["requestedBy"] == ACCOUNT, "Local lesson export is disabled.", 403
        )
        return draft(task, project=self, **fields)

    def check_destination(self):
        try:
            active = agent_execution.configured(self.scope["project"])
        except ValueError:
            raise HTTPException(403, "The execution destination is unavailable.") from None
        require(active == self.agent_cluster, "The execution destination changed. Review the plan again.", 403)

    def check_agent(self, task):
        plan = task["status"]["plan"]
        if not self.agent_cluster:
            require("kubernetes" not in plan, "The authorized runtime is unavailable.", 403)
            return
        agent = plan["agent"]
        entries = catalog({"confirmed": task})
        require(agent in self.agent_profiles and self.entries.get(agent) == self.agent_profiles[agent]
                and entries[agent]["spec"]["components"] == self.agent_profiles[agent]["spec"]["components"]
                and all(self.entries.get(c["name"]) == entries[c["name"]] for c in plan["components"]),
                "The approved agent or one of its components changed.", 403)

    def dispatch(self, user, task, confirmed):
        meta, status = task["metadata"], task["status"]
        name = meta["name"]
        direct = is_document(task)
        self.check_scope()
        require(self.documents if direct else self.enabled,
                "Dispatch is disabled. Start the pilot with an explicit run allowance.", 403)
        imported = not direct and not project_work.internal(task)
        grant = worker.digest({"document": meta["uid"]}) if direct else project_work.task_grant(self, task)
        require(
            confirmed and confirmed == status["plan"]["fingerprint"],
            "Inspect the current plan before dispatch.",
        )
        with self.store.db() as db:
            if imported:
                cfg, event = self.source(db, task)
            require(
                not db.execute("SELECT 1 FROM pilot_runs WHERE grant=?", (grant,)).fetchone(),
                "This local scope has used its one run.",
            )
        old = deepcopy(status["plan"])
        with self.store.db() as db:
            job = self.compose(task, self.origin(db, task), db)
        require(status["plan"].get("ready"), "This regression profile requires a linked check. Review the plan.")
        require(status["plan"] == old and old.get("scopeSha256") == grant,
                "The plan inputs changed. Rebuild the plan before dispatch.")
        try:
            version = subprocess.check_output(
                ["codex", "--version"], timeout=10, text=True, env=worker.cli_environment()
            ).strip()
            require(version == worker.CLI_VERSION, "The installed Codex CLI changed.")
            require(
                direct or self.agent_cluster or worker.reproduces(job),
                "The original already passes all checks.",
            )
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(409, "Cannot validate the local executor or original regression.") from exc
        if imported:
            self.sources.recheck_github(cfg, event)
        self.check_agent(task)
        if self.agent_cluster:
            self.check_destination()
            try:
                agent_execution.preflight(self.agent_cluster, old)
            except (RuntimeError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
                raise HTTPException(409, "Kubernetes could not admit this plan. No execution was reserved.") from exc
        execution = "ht-" + uuid4().hex
        with self.store.db(write=True) as db:
            fresh = self.read(db, name, meta)
            self.check_reference(db, fresh)
            require(
                phase(fresh) == "Planned"
                and fresh["status"]["plan"] == old
                and self.origin(db, fresh) == old.get("origin"),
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
            self.check_scope()
            self.check_destination()
            self.check_agent(task)
            try:
                db.execute("INSERT INTO pilot_runs VALUES (?,?)", (grant, execution))
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "This scope has already been claimed.") from exc
            task["spec"]["action"] = "run"
            if self.project_work:
                status.update(phase="Queued", executionId=execution, queuedAt=worker.now())
            else:
                status.update(phase="Running", executionId=execution, startedAt=worker.now())
            bump(task)
            self.write(db, task)
        claimed = deepcopy(task)
        self.pool.submit(self.finish, job, execution, user["id"])
        return claimed

    def admit(self, task, execution, session_id):
        """A worker and a withdrawal compete for the same revision before any Job exists."""
        meta = task["metadata"]
        name = meta["name"]
        with self.store.db() as db:
            current = self.read(db, name, meta)
            source = (self.source(db, current) if not is_document(current)
                      and not project_work.internal(current) else None)
        if source:
            self.sources.recheck_github(*source)
        with self.store.db(write=True) as db:
            current = self.read(db, name, meta)
            status = current["status"]
            require(phase(current) == "Queued" and status["executionId"] == execution
                    and current == task and self.origin(db, current) == status["plan"].get("origin")
                    and db.execute("SELECT 1 FROM pilot_runs WHERE grant=? AND execution=?",
                                   (status["plan"]["scopeSha256"], execution)).fetchone()
                    and db.execute("SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                                   (session_id, ACCOUNT, now())).fetchone(),
                    "The queued authorization changed.")
            self.check_scope()
            self.check_destination()
            self.check_agent(current)
            self.check_reference(db, current)
            task["status"].update(phase="Running", startedAt=worker.now())
            self.write(db, task)

    def finish(self, job, execution, session_id):
        task = job.task
        name = task["metadata"]["name"]
        path = self.batch / name
        try:
            if self.project_work:
                self.admit(task, execution, session_id)
            path.mkdir(mode=0o700)
            with self.store.db() as db:
                current = self.read(db, name, task["metadata"])
                self.check_reference(db, current)
                require(
                    phase(current) == "Running"
                    and current["status"]["executionId"] == execution
                    and self.origin(db, current) == task["status"]["plan"].get("origin")
                    and db.execute(
                        "SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                        (session_id, ACCOUNT, now()),
                    ).fetchone(),
                    "The source or session changed after dispatch.",
                )
            self.check_scope()
            if self.agent_cluster:
                self.run_agent(job, path, execution, session_id)
            elif is_document(task):
                from lab import pilot_documents
                pilot_documents.work(job, path, execution_id=execution)
            else:
                worker.work(job, path, execution_id=execution)
        except (OSError, ValueError, KeyError, RuntimeError, HTTPException, sqlite3.Error, TypeError,
                AttributeError, IndexError, subprocess.SubprocessError):
            if self.project_work:
                with self.store.db(write=True) as db:
                    current = self.read(db, name)
                    if current["status"].get("executionId") != execution:
                        return
                    if phase(current) == "Queued":
                        project_work.withdraw(self, db, current, "authorization")
                        return
            if self.agent_cluster:
                with self.store.db() as db:
                    progress = self.read(db, name)["status"].get("run")
                task["status"].pop("run", None)
                if progress:
                    task["status"]["run"] = {**progress, "state": "TASK_STATE_FAILED"}
            task["status"].update(
                phase="Failed",
                finishedAt=worker.now(),
                message=("Kubernetes execution could not be verified. Check the recorded Jobs before retrying."
                         if self.agent_cluster else "Local worker stopped. Inspect the execution ID before retrying."),
            )
        with self.store.db(write=True) as db:
            current = self.read(db, name)
            if phase(current) == "Running" and current["status"]["executionId"] == execution:
                self.write(db, task)
        if self.memory and not is_document(task) and phase(task) == "Succeeded":
            with self.store.db(write=True) as db:
                pilot_memory.capture(self, db, self.read(db, name))

    def run_agent(self, job, path, execution, session_id):
        task = job.task
        name = task["metadata"]["name"]
        plan = task["status"]["plan"]

        def verify():
            self.check_scope()
            self.check_destination()
            self.check_agent(task)
            with self.store.db() as db:
                current = self.read(db, name)
                owner = current["spec"]["requestedBy"]
                self.check_reference(db, current)
                require(owner == ACCOUNT and self.permitted(self.token, "patch", "engineeringtasks", name)
                        and db.execute("SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                                       (session_id, owner, now())).fetchone()
                        and phase(current) == "Running" and current["status"]["executionId"] == execution
                        and current["status"]["plan"] == plan and current["spec"] == task["spec"]
                        and self.origin(db, current) == plan.get("origin"),
                        "The task, permissions or approved components changed.", 403)

        def report(record):
            with self.store.db(write=True) as db:
                current = self.read(db, name)
                require(phase(current) == "Running" and current["status"]["executionId"] == execution,
                        "The execution claim changed.")
                current["status"]["run"] = record
                self.write(db, current)
                task["metadata"]["resourceVersion"] = current["metadata"]["resourceVersion"]

        verify()
        agent_execution.run(self.agent_cluster, job, path, execution, verify, report)
