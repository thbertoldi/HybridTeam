"""Standalone task studio, using the signed-in Rancher user's project access."""

import json
import logging
import os
import secrets
import sqlite3
import threading
import uuid
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .automation import INTERVALS, Scheduler, approved_request, contract
from .catalog import catalog_router
from .delivery_profiles import contract_preview
from .draft_case import InvalidDraft, draft_case
from .draft_case import public as public_case_field
from .evidence import (
    ATTACHMENTS,
    HEX,
    REVIEWED,
    checked_review,
    register_evidence,
    review,
)
from .experience import register_experience
from .metrics import receipt_metrics, usage_receipts
from .permissions import register_access
from .provenance import associate_tasks, provenance, record_source
from .rancher import Rancher, phase, same_submission, task_summary
from .sources import Sources, activity_revision, resolve_activity
from .store import Store, digest, now
from .task_scope import valid_terms


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Login(Input):
    username: str = Field(min_length=1, max_length=160)
    password: str = Field(min_length=1, max_length=1024)
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)


class ReviewPreview(Input):
    outcome: str = Field(max_length=3000)
    acceptance: str = Field(max_length=3000)
    report: bool = False


class Start(Input):
    # Keep indentation and trailing lines from the editor, including pasted code.
    model_config = ConfigDict(str_strip_whitespace=False)
    request: str = Field(min_length=1, max_length=8000, pattern=r"\S")
    key: uuid.UUID
    source: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")
    sourceRevision: str | None = Field(default=None, pattern="^[0-9a-f]{64}$")


class ActivityLookup(Input):
    reference: str = Field(min_length=1, max_length=1600)


class Brief(Input):
    outcome: str = Field(min_length=1, max_length=3000)
    context: str = Field(min_length=1, max_length=3000)
    constraints: str = Field(min_length=1, max_length=3000)
    acceptance: str = Field(min_length=1, max_length=3000)


class ReportRequirements(Input):
    source: str = Field(pattern="^(supplied|project)$")
    includeMarker: bool
    record: str = Field(default="", max_length=150)
    report: str = Field(default="", max_length=12000)


class EngineeringRequirements(Input):
    source: Literal["brief"]
    materials: str = Field(default="", max_length=12000)
    preferredAgent: str = Field(default="", max_length=253)
    requiredSkills: list[str] = Field(default_factory=list, max_length=16)


class CaseDecision(Input):
    suggestionId: str = Field(pattern="^[0-9a-f]{64}$")
    decision: Literal["accepted", "edited", "dismissed"]
    editedCheck: str | None = Field(default=None, min_length=1, max_length=3000)


class CasePreview(Input):
    uid: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=128)
    optIn: bool = Field(strict=True)
    name: str = Field(min_length=1, max_length=63)
    version: str = Field(min_length=1, max_length=64)
    lesson: str = Field(min_length=1, max_length=240)
    applicability: str = Field(min_length=1, max_length=240)
    counterexample: str = Field(min_length=1, max_length=240)
    scopeRequiredTerms: str = Field(default="", max_length=512)
    scopeExcludedTerms: str = Field(default="", max_length=512)


class TaskAction(Input):
    uid: str
    revision: str
    action: str = Field(pattern="^(reply|plan|run|evaluate)$")
    answer: str = Field(default="", max_length=5000)
    brief: Brief | None = None
    caseDecision: CaseDecision | None = None
    requirements: ReportRequirements | EngineeringRequirements | None = None
    verdict: str = Field(default="", pattern="^(|accepted|needs-work)$")
    comment: str = Field(default="", max_length=3000)
    evidenceDigest: str | None = Field(default=None, pattern=HEX)
    followupDigest: str | None = Field(default=None, pattern=HEX)
    planDigest: str | None = Field(default=None, pattern=HEX)
    referenceDigest: str | None = Field(default=None, pattern=HEX)


class DeliveryStart(Start):
    request: str = Field(min_length=1, pattern=r"\S")


class DeliveryPreview(ReviewPreview):
    outcome: str
    acceptance: str


class DeliveryBrief(Brief):
    outcome: str = Field(min_length=1)
    context: str = Field(min_length=1)
    constraints: str = Field(min_length=1)
    acceptance: str = Field(min_length=1)


class DeliveryAction(TaskAction):
    answer: str = ""
    brief: DeliveryBrief | None = None


class ProjectStart(DeliveryStart):
    projectCode: bool = Field(default=False, strict=True)


class ProjectAction(DeliveryAction):
    projectCheck: str | None = Field(default=None, pattern=HEX)


# Match the evidence API's memory bound on the complete, encoded HTTP request.
TASK_REQUEST_BYTES = 3 * 1024 * 1024


def delivery_input(model, scoped_model, pilot):
    """Use the normal FastAPI body schema unless this operator configured scoped code."""
    if pilot is None or (pilot.scope.get("delivery") is None and pilot.scope.get("kind") != "project"):
        async def standard(body: model):
            return body

        return Depends(standard)

    async def scoped(request: Request):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > TASK_REQUEST_BYTES:
                raise HTTPException(413, "The complete task request exceeds 3 MiB. Reduce the submitted text.")
            data.extend(chunk)
        try:
            return scoped_model.model_validate_json(data)
        except ValidationError:
            raise HTTPException(422, "Check the task request and required fields.") from None

    return Depends(scoped)


def check_task_profile(body, model, task=None):
    """A scoped pilot can also host documents. Only an imported code task gets the wider schema."""
    if type(body) is model:
        return
    if (
        task and task.get("status", {}).get("classification") == "engineering"
        and any(task["metadata"].get("annotations", {}).get("hybridteam.local/" + k)
                for k in ("source", "project-code"))
    ):
        return
    try:
        model.model_validate(body.model_dump(exclude={"projectCode", "projectCheck"}))
    except ValidationError:
        raise HTTPException(422, "Check the input limits for this task profile.") from None


class ActivityRevision(Input):
    name: str = Field(min_length=1, max_length=253, pattern=r"^[a-z0-9]([a-z0-9.-]*[a-z0-9])?$")
    uid: str = Field(min_length=1, max_length=128)
    generation: int = Field(ge=1)
    version: str = Field(min_length=1, max_length=254)


class Connection(Input):
    name: str = Field(min_length=1, max_length=90)
    site: str = Field(max_length=90)
    project: str = Field(min_length=1, max_length=220)
    ref: str = Field(default="", max_length=150)
    catalogRevision: ActivityRevision | None = None


class AdoptSource(Input):
    revision: int = Field(ge=1)
    catalogRevision: ActivityRevision


class StateChange(Input):
    enabled: bool
    revision: int = Field(ge=1)


class Schedule(Input):
    name: str = Field(min_length=1, max_length=90)
    kind: str = Field(pattern="^(repeat|sync)$")
    target: str = Field(min_length=1, max_length=180)
    minutes: int


def public_rule(rule):
    return {
        k: rule[k]
        for k in (
            "id",
            "name",
            "kind",
            "target",
            "minutes",
            "enabled",
            "next_due",
            "expires",
            "message",
            "revision",
        )
    }


def create_app(*, pilot=None):
    cluster = os.environ["HT_CLUSTER"]
    namespace = os.environ["HT_NAMESPACE"]
    origin = os.environ["HT_ORIGIN"].rstrip("/")
    project_name = os.environ.get("HT_PROJECT_NAME", namespace)
    rancher = pilot if pilot is not None else Rancher(
        os.environ["HT_RANCHER_API"], cluster, namespace, os.environ.get("HT_RANCHER_CA")
    )
    public = os.environ.get("HT_RANCHER_PUBLIC", os.environ["HT_RANCHER_API"]).rstrip("/")
    store = Store(
        os.environ["HT_DATA"], os.environ["HT_WORKSPACE_KEY"], public + "/" + cluster + "/" + namespace
    )
    if pilot is None:
        sites = json.loads(Path(os.environ["HT_SOURCES"]).read_text())["sites"]
        sources = Sources(sites)
        scheduler = Scheduler(store, rancher, sources)
    else:
        sources = pilot.bind(store)
    attempts = deque(maxlen=48)
    attempt_lock = threading.Lock()

    @asynccontextmanager
    async def lifespan(_):
        if pilot is not None:
            try:
                yield
            finally:
                pilot.close()
            return
        worker = threading.Thread(target=scheduler.serve, name="workspace-schedules", daemon=True)
        worker.start()
        yield
        scheduler.stop.set()
        worker.join(timeout=25)
        rancher.http.close()

    app = FastAPI(
        title="HybridTeam workspace", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )

    @app.middleware("http")
    async def browser_boundary(request, call_next):
        if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD"):
            if (
                request.headers.get("origin") != origin
                or request.headers.get("x-hybridteam-workspace") != "1"
            ):
                return JSONResponse({"detail": "Submit changes from this workspace."}, status_code=403)
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; connect-src 'self'"
        )
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    def session(request: Request):
        sid = request.cookies.get("ht_session", "")
        rec = (
            store.one("SELECT * FROM sessions WHERE id=? AND expires>?", (digest(sid), now()))
            if sid
            else None
        )
        if not rec:
            raise HTTPException(401, "Sign in to your project workspace.")
        return {
            "id": rec["id"],
            "owner": rec["owner"],
            "display": rec["display"],
            "token": store.decrypt(rec["token"]),
        }

    def require_workspace(token):
        read_tasks = rancher.permitted(token, "list", "engineeringtasks")
        if not read_tasks and not rancher.permitted(token, "list", "catalogentries"):
            raise HTTPException(403, "Read access to this project's tasks or catalog is required.")
        return read_tasks

    if pilot is None:
        register_access(app, rancher, session, os.environ.get("HT_CATALOG_RELEASE", "hybridteam-catalog"))

    def reader(user=Depends(session)):
        rancher.require(user["token"], "list", "engineeringtasks")
        return user

    register_experience(app, rancher, reader, pilot)
    if pilot is not None:
        pilot.register_elicitation(app, reader)
        if pilot.memory:
            pilot.register_memory(app, reader)

    project_work = pilot is not None and pilot.scope.get("kind") == "project"
    start_input = delivery_input(Start, ProjectStart if project_work else DeliveryStart, pilot)
    preview_input = delivery_input(ReviewPreview, DeliveryPreview, pilot)
    action_input = delivery_input(TaskAction, ProjectAction if project_work else DeliveryAction, pilot)

    def curator(user=Depends(reader)):
        rancher.require_source_manager(user["token"])
        return user

    def connection(key):
        rows = store.connections(key)
        if not rows:
            raise HTTPException(404, "Connection not found.")
        return rows[0]

    def project_info():
        return {
            "namespace": namespace,
            "cluster": cluster,
            "rancher": public + "/dashboard/c/" + cluster + "/hybridteam",
            "projectName": project_name,
        }

    @app.get("/healthz")
    def health():
        return {"ready": True}

    @app.post("/api/login")
    def login(body: Login, response: Response):
        with attempt_lock:
            while attempts and attempts[0] < now() - 60:
                attempts.popleft()
            if len(attempts) >= 20:
                raise HTTPException(429, "Too many sign-in attempts. Try again in a minute.")
            attempts.append(now())
        token = rancher.login(body.username, body.password)
        try:
            owner = rancher.who(token)
            require_workspace(token)
            sid = secrets.token_urlsafe(36)
            with store.db(write=True) as db:
                db.execute("DELETE FROM sessions WHERE expires<=?", (now(),))
                db.execute(
                    "INSERT INTO sessions VALUES(?,?,?,?,?)",
                    (digest(sid), owner, body.username, store.encrypt(token), now() + 8 * 3600),
                )
        except Exception:
            if ":" in token:
                try:
                    rancher.logout(token)
                except HTTPException:
                    pass
            raise
        response.set_cookie(
            "ht_session",
            sid,
            max_age=8 * 3600,
            httponly=True,
            samesite="strict",
            secure=urlsplit(origin).scheme == "https",
            path="/",
        )
        return {"owner": owner}

    @app.post("/api/logout")
    def logout(response: Response, user=Depends(session)):
        with store.db(write=True) as db:
            db.execute("DELETE FROM sessions WHERE id=?", (user["id"],))
        response.delete_cookie("ht_session", path="/")
        try:
            rancher.logout(user["token"])
        except HTTPException:
            pass
        return {"signedOut": True}

    @app.get("/api/session")
    def me(user=Depends(session)):
        token = user["token"]
        read_tasks = require_workspace(token)
        return {
            "readTasks": read_tasks,
            "catalogViews": True,
            "reviewPreview": read_tasks,
            "experienceSearch": read_tasks and (pilot is not None or rancher.permitted(token, "list", "catalogentries")),
            "editTasks": (
                read_tasks and rancher.permitted(token, "get", "engineeringtasks")
                and rancher.permitted(token, "patch", "engineeringtasks")
            ),
            "proposeCases": read_tasks and (
                pilot.memory if pilot is not None else rancher.permitted(token, "create", "catalogentries")
            ),
            **(pilot.session_info() if pilot is not None else {}),
            **project_info(),
            "owner": user["owner"],
            "display": user["display"],
            "curate": rancher.manages_sources(user["token"]),
            "author": rancher.permitted(user["token"], "create", "engineeringtasks"),
        }

    @app.get("/api/tasks")
    def tasks(user=Depends(session)):
        return sorted(
            (task_summary(t) for t in rancher.items(user["token"], "engineeringtasks")),
            key=lambda t: t["created"],
            reverse=True,
        )

    @app.get("/api/metrics")
    def metrics(user=Depends(reader)):
        tasks = rancher.items(user["token"], "engineeringtasks")
        return Response(receipt_metrics(tasks), media_type="text/plain; version=0.0.4; charset=utf-8")

    @app.get("/api/usage")
    def usage(user=Depends(reader)):
        from .metrics import elicitation_usage

        tasks = rancher.items(user["token"], "engineeringtasks")
        result = {"receipts": usage_receipts(tasks)}
        if turns := elicitation_usage(tasks):
            result["elicitation"] = turns
        if pilot is not None and pilot.learning:
            result["learning"] = list(pilot.learning_usage(user, tasks))
        if project_work:
            result["designs"] = list(pilot.design_usage(user, tasks))
        return result

    @app.get("/api/tasks/{name}")
    def get_task(name: str, user=Depends(session)):
        task = rancher.task(user["token"], name)
        if rancher.permitted(user["token"], "list", "engineeringtasks"):
            origin = pilot.origin if project_work else None
            task = {**task, "provenance": provenance(store, task, project_origin=origin)}
        if phase(task) == "Planned" or (phase(task) in ("Succeeded", "Failed") and task["status"].get("run")):
            report = review(task, store)
            if pilot is not None and report.get("digest"):
                pilot.include_followups(user, task, report)
            return {**task, "deliveryReview": report}
        if phase(task) in ("Clarifying", "AwaitingConfirmation", "Blocked"):
            return {**task, "reviewPreview": contract_preview(task)}
        return task

    @app.post("/api/tasks/{name}/review-preview")
    def preview_criteria(name: str, body: ReviewPreview = preview_input, user=Depends(session)):
        task = rancher.task(user["token"], name)
        if task["spec"]["requestedBy"] != user["owner"]:
            raise HTTPException(403, "Only the task owner can preview changes to the brief.")
        if phase(task) not in ("AwaitingConfirmation", "Planned", "Blocked"):
            raise HTTPException(409, "The brief can no longer be edited.")
        check_task_profile(body, ReviewPreview, task)
        return contract_preview(task, {"outcome": body.outcome, "acceptance": body.acceptance}, report=body.report)

    register_evidence(app, rancher, store, session, pilot=pilot)

    @app.post("/api/tasks/{name}/case-draft")
    def preview_case(name: str, body: CasePreview, user=Depends(reader)):
        token = user["token"]
        if pilot is None:
            rancher.require(token, "create", "catalogentries")
        task = rancher.task(token, name)
        meta = task["metadata"]
        if (meta.get("namespace") != namespace or meta.get("name") != name
                or meta.get("uid") != body.uid or meta.get("resourceVersion") != body.revision):
            raise HTTPException(409, "The source task changed. Review the delivery again.")
        try:
            build_draft = draft_case if pilot is None else pilot.draft
            draft = build_draft(
                task, opt_in=body.optIn, name=body.name, version=body.version, lesson=body.lesson,
                applicability=body.applicability, counterexample=body.counterexample,
            )
            if body.scopeRequiredTerms or body.scopeExcludedTerms:
                if pilot is not None or not valid_terms(body.scopeRequiredTerms, body.scopeExcludedTerms):
                    raise InvalidDraft("Supply two required phrases with three distinct words and at least one exclusion.")
                draft["spec"]["settings"].update(
                    scopeRequiredTerms=public_case_field(body.scopeRequiredTerms, r".{1,512}"),
                    scopeExcludedTerms=public_case_field(body.scopeExcludedTerms, r".{1,512}"),
                )
            return draft
        except InvalidDraft as exc:
            raise HTTPException(422, str(exc)) from exc
        except (ValueError, TypeError, AttributeError, KeyError, RecursionError) as exc:
            raise HTTPException(422, "This task has incomplete execution or review evidence.") from exc

    def replay_or_conflict(user, name, body, annotations, detail):
        # A lost creation response may be retried after the item changes or is paused.
        # Only read an existing task through the caller's project access in this path.
        try:
            previous = rancher.task(user["token"], name)
        except HTTPException as exc:
            if exc.status_code not in (403, 404):
                raise
        else:
            # Before revision support Studio trimmed requests at the API boundary.
            request = body.request if body.sourceRevision else body.request.strip()
            if same_submission(previous, user["owner"], request, annotations):
                return previous
        raise HTTPException(409, detail)

    @app.post("/api/tasks", status_code=201)
    def start(body: Start = start_input, user=Depends(session)):
        name = "studio-" + str(body.key)
        if project_work and body.projectCode:
            if body.source or body.sourceRevision:
                raise HTTPException(422, "Choose either the project request or a linked activity.")
            request = body.request.strip()
            return rancher.create(user["token"], user["owner"], name, request,
                                  pilot.code_annotations(name, request))
        if not body.source:
            check_task_profile(body, Start)
            if pilot is not None and not pilot.documents:
                raise HTTPException(422, "Start this task from the configured GitHub activity.")
            if body.sourceRevision:
                raise HTTPException(422, "A source revision needs an imported item.")
            return rancher.create(user["token"], user["owner"], name, body.request.strip(), {})

        rancher.require(user["token"], "list", "engineeringtasks")
        event = store.one("SELECT * FROM activity WHERE id=?", (body.source,))
        if not event:
            raise HTTPException(404, "Imported activity not found.")
        annotations = {"hybridteam.local/source": body.source, "hybridteam.local/connection": event["connection"]}
        if body.sourceRevision:
            annotations["hybridteam.local/source-revision"] = body.sourceRevision
        source = connection(event["connection"])
        paused = "This connection is paused. Resume it and refresh the source before starting a task."
        changed = "The source changed. Review the current import before starting a task."
        if not source["enabled"]:
            return replay_or_conflict(user, name, body, annotations, paused)
        if not body.sourceRevision or body.sourceRevision != activity_revision(event):
            return replay_or_conflict(user, name, body, annotations, changed)
        site = sources.validate(source["site"], source["project"], source["ref"])
        if source["catalogRevision"]:
            sources.require_revision(rancher, user["token"], source["catalogRevision"], source)
        elif site["kind"] != "git":
            raise HTTPException(409, "Bind this connection to an approved activity source first.")

        # Review can involve network calls. Recheck the item and connection in one
        # local snapshot just before submission, without blocking SQLite writers on Rancher.
        current = store.one(
            """SELECT a.*, c.enabled, c.revision FROM activity a
               JOIN connections c ON c.id=a.connection WHERE a.id=?""", (body.source,),
        )
        if not current or not current["enabled"]:
            return replay_or_conflict(user, name, body, annotations, paused)
        if current["revision"] != source["revision"] or activity_revision(current) != body.sourceRevision:
            return replay_or_conflict(user, name, body, annotations, changed)
        context = {**source, "kind": site.get("kind"), "base": site.get("base"),
                   "tenantProject": site.get("tenantProject")}

        def remember_origin(created):
            try:
                record_source(store, created, event, context)
            except sqlite3.Error:
                # Creation already succeeded. A retry must never certify an unrecorded revision.
                logging.getLogger(__name__).warning("Source snapshot unavailable for %s", name)

        return rancher.create(user["token"], user["owner"], name, body.request, annotations,
                              on_created=remember_origin)

    @app.post("/api/tasks/{name}/actions")
    def act(name: str, body: TaskAction = action_input, user=Depends(session)):
        t = rancher.task(user["token"], name)
        meta, spec, status = t["metadata"], t["spec"], t.get("status", {})
        if user["owner"] != spec["requestedBy"]:
            raise HTTPException(403, "Only the task owner can make this change.")
        if body.uid != meta["uid"] or body.revision != meta["resourceVersion"]:
            raise HTTPException(409, "The task changed. Reload the current revision.")
        check_task_profile(body, TaskAction, t)
        if project_work and body.projectCheck and (
            body.action != "plan" or status.get("classification") != "engineering"
        ):
            raise HTTPException(422, "Check proposals belong to project code plans.")
        p = phase(t)
        if body.followupDigest is not None and (pilot is None or body.action != "evaluate"):
            raise HTTPException(422, "Additional checks can only accompany a local delivery assessment.")
        if body.planDigest and (pilot is None or body.action != "run"):
            raise HTTPException(422, "A local plan digest is only valid for a local Codex run.")
        if body.referenceDigest and (pilot is None or not pilot.memory or body.action != "plan"):
            raise HTTPException(422, "Only a local memory-enabled plan can include this reference.")
        if body.action == "reply" and p == "Clarifying" and body.answer:
            fields = {
                "action": "elicit",
                "answers": [
                    *spec.get("answers", []),
                    {"questionId": status["question"]["id"], "answer": body.answer},
                ],
            }
        elif (
            body.action == "plan"
            and p in ("AwaitingConfirmation", "Planned", "Blocked")
            and body.brief
            and body.requirements
        ):
            req = body.requirements.model_dump()
            if req["source"] != "brief" and not req["report" if req["source"] == "supplied" else "record"].strip():
                raise HTTPException(422, "Provide the selected report or project record.")
            req.update({k: None for k in spec.get("requirements", {}) if k not in req})
            fields = {
                "action": "plan",
                "brief": body.brief.model_dump(),
                "requirements": req,
                "planRevision": spec.get("planRevision", 0) + 1,
            }
            if pilot is not None and pilot.memory:
                fields["referenceDigest"] = body.referenceDigest
            if project_work and status.get("classification") == "engineering":
                if not body.projectCheck:
                    raise HTTPException(422, "Review the project check proposal first.")
                fields["projectCheck"] = body.projectCheck
            offer_id = (status.get("caseSuggestion") or {}).get("id")
            if body.caseDecision:
                if p != "AwaitingConfirmation" or body.caseDecision.suggestionId != offer_id:
                    raise HTTPException(409, "The Case suggestion changed. Review the current brief.")
                fields["caseDecision"] = body.caseDecision.model_dump(exclude_none=True)
            elif spec.get("caseDecision") and (
                fields["brief"] != spec.get("brief") or spec["caseDecision"]["suggestionId"] != offer_id
            ):
                fields["caseDecision"] = None
        elif body.action == "run" and p == "Planned" and status.get("plan", {}).get("ready"):
            if pilot is not None:
                return pilot.dispatch(user, t, body.planDigest)
            fields = {"action": "run"}
        elif (
            body.action == "evaluate"
            and p in ("Succeeded", "Failed")
            and status.get("run")
            and not spec.get("evaluation") and not status.get("evaluation")
            and body.verdict
            and body.comment
        ):
            if pilot is not None and (not body.evidenceDigest or p != "Succeeded"):
                raise HTTPException(409, "Review the successful delivery and its current evidence first.")
            fields = {"evaluation": {"verdict": body.verdict, "comment": body.comment}}
            if body.followupDigest:
                fields["evaluation"]["followupDigest"] = body.followupDigest
            if body.evidenceDigest or (meta.get("annotations") or {}).get(ATTACHMENTS):
                report = checked_review(t, store, body.evidenceDigest, verify_images=True)
                return rancher.patch(user["token"], t, fields, annotations={REVIEWED: report["digest"]})
            if review(t, store)["unavailable"]:
                raise HTTPException(409, "The execution and its receipt do not match.")
        else:
            raise HTTPException(409, "This action is unavailable on the current task revision.")
        return rancher.patch(user["token"], t, fields)

    gateway = os.environ.get("HT_OBS_MCP_GATEWAY", "") if pilot is None else ""
    app.include_router(catalog_router(rancher, session, obs_gateway=gateway))

    @app.get("/api/connection-sites")
    def connection_sites(user=Depends(session)):
        rancher.require(user["token"], "list", "catalogentries")
        return {"sites": sources.options()}

    @app.get("/api/connections")
    def connections(user=Depends(reader)):
        try:
            integrations = sources.catalog_options(rancher, user["token"])
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            integrations = []
        return {
            "sites": sources.options(),
            "integrations": integrations,
            "connections": store.connections(),
        }

    @app.post("/api/connections", status_code=201)
    def connect(body: Connection, user=Depends(curator)):
        site = sources.validate(body.site, body.project, body.ref)
        pin = body.catalogRevision.model_dump() if body.catalogRevision else None
        if pin:
            sources.require_revision(rancher, user["token"], pin, body.model_dump())
        elif pilot is not None and sources.is_public_forge(body.site):
            body.project, body.ref = sources.verify_public(body.site, body.project, body.ref)
        elif site["kind"] != "git":
            raise HTTPException(422, "Select an approved activity source from the project catalog.")
        key = uuid.uuid4().hex
        try:
            with store.db(write=True) as db:
                db.execute(
                    "INSERT INTO connections(id,name,site,project,ref,owner) VALUES(?,?,?,?,?,?)",
                    (key, body.name, body.site, body.project, body.ref, user["owner"]),
                )
                if pin:
                    store.pin_connection(db, key, pin)
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "A connection with this name or repository already exists.") from exc
        return connection(key)

    @app.post("/api/connections/{key}/sync")
    def sync(key: str, user=Depends(curator)):
        return {"read": sources.sync(store, key, rancher, user["token"])}

    @app.post("/api/connections/{key}/revision")
    def adopt_source(key: str, body: AdoptSource, user=Depends(curator)):
        current = connection(key)
        pin = body.catalogRevision.model_dump()
        bound = current["catalogRevision"]
        if bound and bound["name"] != pin["name"]:
            raise HTTPException(409, "Choose a revision of the integration bound to this connection.")
        sources.require_revision(rancher, user["token"], pin, current)
        with store.db(write=True) as db:
            updated = db.execute("UPDATE connections SET revision=revision+1 WHERE id=? AND revision=?",
                                 (key, body.revision))
            if updated.rowcount != 1:
                raise HTTPException(409, "This connection changed. Reload and review the current revision.")
            store.pin_connection(db, key, pin)
        return connection(key)

    @app.post("/api/connections/{key}/state")
    def connection_state(key: str, body: StateChange, user=Depends(curator)):
        with store.db(write=True) as db:
            r = db.execute(
                "UPDATE connections SET enabled=?,revision=revision+1 WHERE id=? AND revision=?",
                (body.enabled, key, body.revision),
            )
            if r.rowcount != 1:
                raise HTTPException(409, "Refresh this connection before changing it.")
        return connection(key)

    @app.post("/api/activity/resolve")
    def lookup(body: ActivityLookup, user=Depends(reader)):
        return resolve_activity(store, body.reference)

    @app.get("/api/activity")
    def activity(item: str | None = None, user=Depends(reader)):
        query = """SELECT a.*,c.name AS connection_name,c.site AS site,c.project,c.enabled FROM activity a
                   JOIN connections c ON a.connection=c.id"""
        if item is not None:
            events = store.rows(query + " WHERE a.id=?", (item,))
        else:
            events = store.rows(query + " ORDER BY a.recorded DESC,a.id LIMIT 250")
        if not events:
            return []
        project_tasks = None
        if pilot is None or any(event["run_ref"] != "[]" for event in events):
            project_tasks = rancher.items(user["token"], "engineeringtasks")
        executed = {}
        if any(event["run_ref"] != "[]" for event in events):
            executed = {
                t.get("status", {}).get("executionId"): task_summary(t)
                for t in project_tasks
                if t.get("status", {}).get("run", {}).get("taskId")
            }
        for event in events:
            if pilot is None:
                event.pop("project")
            event["sourceRevision"] = activity_revision(event)
            event["sourceEnabled"] = bool(event.pop("enabled"))
            event["refs"] = [
                {
                    "id": ref,
                    "task": executed[ref]["name"] if ref in executed else None,
                    "agent": executed[ref]["agent"] if ref in executed else None,
                    "runtimeAgent": executed[ref]["runtimeAgent"] if ref in executed else None,
                }
                for ref in json.loads(event.pop("run_ref"))
            ]
        if pilot is not None:
            pilot.link_tasks(user["token"], events)
        else:
            associate_tasks(store, events, project_tasks)
        return events

    static_dir = os.environ.get("HT_STATIC", str(Path(__file__).resolve().parents[1] / "ui/dist"))
    if pilot is not None:
        # A local Codex grant never delegates a scheduled run or a project credential.
        app.mount("/", StaticFiles(directory=static_dir, html=True), name="workspace")
        return app

    @app.get("/api/automations")
    def automations(user=Depends(reader)):
        rows = store.rows("SELECT * FROM automations WHERE owner=? ORDER BY name", (user["owner"],))
        result = []
        for row in rows:
            summary = public_rule(row)
            summary["occurrences"] = store.rows(
                """SELECT id,due,trigger,state,task,message,finished FROM occurrences
                      WHERE automation=? ORDER BY due DESC LIMIT 10""",
                (row["id"],),
            )
            result.append(summary)
        return result

    @app.post("/api/automations", status_code=201)
    def new_rule(body: Schedule, user=Depends(reader)):
        if body.minutes not in INTERVALS:
            raise HTTPException(422, "Choose an available interval.")
        if body.kind == "repeat":
            rancher.require(user["token"], "create", "engineeringtasks")
            saved = contract(rancher.task(user["token"], body.target), user["owner"])
            if len(approved_request(saved)) > 8000:
                raise HTTPException(422, "This brief exceeds the scheduled task input limit.")
        else:
            rancher.require_source_manager(user["token"])
            target = connection(body.target)
            if not target["enabled"]:
                raise HTTPException(409, "Connect the source before scheduling it.")
            saved = {"catalogRevision": target["catalogRevision"]}
        key = uuid.uuid4().hex
        with store.db(write=True) as db:
            db.execute(
                """INSERT INTO automations(id,name,owner,kind,target,minutes,snapshot,enabled,next_due)
                      VALUES(?,?,?,?,?,?,?,0,0)""",
                (key, body.name, user["owner"], body.kind, body.target, body.minutes, json.dumps(saved)),
            )
        return public_rule(scheduler.rule(key, user["owner"]))

    @app.post("/api/automations/{key}/state")
    def rule_state(key: str, body: StateChange, user=Depends(reader)):
        if body.enabled:
            scheduler.enable(key, user["token"], user["owner"], body.revision)
        else:
            scheduler.pause(key, user["owner"], user["token"], body.revision)
        return public_rule(scheduler.rule(key, user["owner"]))

    @app.post("/api/automations/{key}/run")
    def run_rule(key: str, user=Depends(reader)):
        return {"occurrence": scheduler.queue_now(key, user["owner"])}

    app.mount("/", StaticFiles(directory=static_dir, html=True), name="workspace")
    return app
