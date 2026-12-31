"""Curation for a single private Studio project. A suggestion never grants permission."""

import json
import re
from datetime import UTC, datetime
from typing import Literal
from uuid import uuid4

from fastapi import Depends, HTTPException
from hybridteam_workspace.catalog import MAX_SKILL_BYTES
from hybridteam_workspace.draft_case import SENSITIVE, InvalidDraft
from hybridteam_workspace.evidence import HEX, fingerprint, review
from hybridteam_workspace.rancher import phase
from hybridteam_workspace.request_language import portuguese
from hybridteam_workspace.retrieval import search
from lab.codex_review import ACCOUNT
from lab.pilot_lesson import verify_acceptance, verify_candidate
from lab.project_work import task_scope
from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Document(Strict):
    kind: Literal["Skill", "Knowledge"]
    name: str = Field(pattern=r"^[a-z0-9]+(-[a-z0-9]+)*$", max_length=63)
    title: str = Field(min_length=1, max_length=160)
    version: str = Field(pattern=r"^[0-9]+\.[0-9]+\.[0-9]+$", max_length=32)
    capability: str = Field(default="", max_length=160)
    applies: str = Field(min_length=1, max_length=512)
    body: str = Field(min_length=1)
    exception: str = Field(min_length=1, max_length=512)
    source: str = Field(min_length=1, max_length=512)


class Save(Strict):
    document: Document
    previous: str | None = Field(default=None, pattern=HEX)
    previousState: Literal["draft", "approve", "withdraw", "dismiss"] | None = None
    restore: str | None = Field(default=None, pattern=HEX)


class Decision(Strict):
    digest: str = Field(pattern=HEX)
    action: Literal["approve", "dismiss", "withdraw"]


class Inquiry(Strict):
    text: str = Field(min_length=1, max_length=8000)
    selected: str | None = Field(default=None, pattern=HEX)
    explain: bool = False


def timestamp():
    return datetime.now(UTC).isoformat()


def check(ok, message, code=409):
    if not ok:
        raise HTTPException(code, message)


def validate_document(doc, project):
    if doc["kind"] == "Skill":
        check(len(doc["body"].encode("utf-8")) <= MAX_SKILL_BYTES,
              "Inline skill instructions exceed 256 KiB of UTF-8. No revision was stored.", 422)
    else:
        check(len(doc["body"]) <= 4096, "Knowledge notes must fit within 4,096 characters.", 422)
    for key, value in doc.items():
        if key == "capability" and doc["kind"] == "Knowledge":
            check(not value, "A knowledge note does not declare a capability.", 422)
            continue
        # Allow reviewed Git and SHA-256 digests in citations. Never attempt to open a supplied reference.
        text = (
            re.sub(r"\b(?:[0-9a-f]{40}|[0-9a-f]{64})\b", "", value)
            if key == "source"
            else value
        )
        check(
            value.strip()
            and not SENSITIVE.search(text)
            and all(
                c.isprintable() or (key in ("body", "exception") and c == "\n")
                for c in value
            ),
            "Check for missing text, credentials, URLs, personal data or control characters.",
            422,
        )
    check(doc["name"] not in project.entries, "Choose a distinct local draft ID.", 422)
    if doc["kind"] == "Skill":
        check(
            re.fullmatch("[a-z][a-z0-9.-]*", doc["capability"])
            and not re.search(r"[<>]", doc["applies"]),
            "Check the skill capability and description.",
            422,
        )


def evidence(project, db, task):
    """Pair a stable execution origin with the current review digest, including operator items."""
    task, receipt = project.verify_delivery(db, task)
    meta, status = task["metadata"], task["status"]
    plan, run = status["plan"], status["run"]
    if status.get("classification") == "document":
        report = review(task, None)
        check(not report["unavailable"] and report["digest"] and phase(task) == "Succeeded"
              and plan["scopeSha256"] == fingerprint({"document": meta["uid"]})
              and run["agent"] == plan["agent"] == "codex-document-author", "Invalid document receipt.")
        return {
            "kind": "document", "task": meta["name"], "uid": meta["uid"],
            "owner": task["spec"]["requestedBy"], "execution": status["executionId"],
            "evidence": report["digest"], "plan": plan["fingerprint"], "agent": run["agent"],
            "document": run["documentSha256"],
            "components": {entry["name"]: entry["version"] for entry in plan["components"]},
        }, receipt
    pins, digest = verify_candidate(task)
    # Legacy notes include their exact origin in the approved revision digest.
    changed = run["codeChange"]["changedFiles"] if "projectPolicy" in plan else None
    return {
        "task": meta["name"],
        "uid": meta["uid"],
        "owner": task["spec"]["requestedBy"],
        "execution": status["executionId"],
        "evidence": digest,
        "plan": plan["fingerprint"],
        "activity": plan["origin"]["revision"],
        "base": plan["baseCommit"],
        "file": changed[0] if changed else plan["sourceFiles"][0]["path"],
        **({"changedFiles": changed} if changed else {}),
        "test": plan["check"]["module"],
        "testDigest": plan["check"]["sha256"],
        "patch": run["codeChange"]["patchSha256"],
        "candidate": run["codeChange"]["candidateSha256"],
        "agent": run["agent"],
        "components": pins,
    }, receipt


def module_names(paths):
    """Distinguish matching filenames in the two project roots without exposing paths."""
    names = [path.rsplit("/", 1)[-1] for path in paths]
    if len(set(names)) != len(names):
        names = [f"{name} ({path.split('/', 1)[0]})" for path, name in zip(paths, names, strict=True)]
    return ", ".join(names)


def suggestions(source, *, pt=False):
    """Use recorded assertions and trusted test recipes, never free-form executor text."""
    paths = source.get("changedFiles") or [source["file"]]
    modules = module = module_names(paths)
    if len(module) > 120:
        module = f"{len(paths)} módulos Python" if pt else f"{len(paths)} Python modules"
    test = source["test"]
    stem = (
        test.removeprefix("test_").replace("_", "-").strip("-")[:32].rstrip("-")
        or "change"
    )
    tag = source["execution"][3:11]
    context = f"Changes to {module} covered by {test}."
    skill = (
        f"Run {test} against the original {module} and the proposed replacement with the same inputs. "
        "Check that the original failure is an assertion. Report any import or sandbox failure separately. "
        "Confirm that the exact candidate passes before reporting the regression fixed."
    )
    fact = (
        f"The original {module} at {source['base'][:12]} failed an assertion in {test}. "
        f"The proposed file {source['candidate'][:12]} passed the same test."
    )
    limit = "A passing regression check alone cannot establish deployment, integration or owner acceptance."
    # This version of the project check verifies specific edge cases. A changed check loses that inference.
    usage_test = (module, test, source["testDigest"]) == (
        "metrics.py",
        "test_verdict_tokens",
        "a8a84cf9791b9b39376b9978c06e9be8103c8da8b440cfe9123def4f97ea0971",
    )
    if usage_test:
        context = "Reconciling HybridTeam token totals after changing verdict or receipt handling."
        skill += (
            "\n\nInclude a zero, missing direction, invalid count and stale verdict. Compare per-direction "
            "totals across the verdict and model views. Count cached input once."
        )
        fact += (
            " In the tested receipts, a stale verdict moved usage to unreported, a reported zero remained "
            "visible and an absent token direction produced no sample."
        )
        limit = "This checks reported counts. It cannot establish prices or the cost of a later correction."
    if pt:
        context = f"Alterações em {module} cobertas por {test}."
        skill = (
            f"Execute {test} na versão original de {module} e na proposta, com as mesmas entradas. "
            "Confira se uma asserção falhou no original. Registre falhas de importação ou isolamento separadamente. "
            "Confirme que a versão exata da proposta passou antes de comunicar a correção."
        )
        fact = f"Uma asserção de {test} falhou na versão original de {module}. A versão proposta passou no mesmo teste."
        limit = "O teste isolado não comprova integração, publicação ou aceite pelo responsável."
        if usage_test:
            context = "Conferir o consumo de tokens após alterações nos pareceres ou nos recibos."
            skill += (
                "\n\nTeste zero, direção ausente, contagem inválida e parecer desatualizado. "
                "Compare o consumo por direção entre as visões de parecer e modelo. Conte uma vez a entrada em cache."
            )
            fact += (
                " Nos recibos testados, o parecer desatualizado ficou sem classificação, o zero continuou visível "
                "e a direção ausente ficou sem amostra."
            )
            limit = "O teste verifica contagens informadas. Faltam os preços e o custo de correções posteriores."
    if "changedFiles" in source:
        # Titles and citations have smaller limits than the note. The origin always retains every path.
        subject = modules if len(modules) <= 3800 else module
        if pt:
            context = f"Comparação de regressão da mudança em {module} com {test}."
            skill = (
                f"Use o teste {test} do plano desta tarefa para comparar a versão original e a proposta de {subject}. "
                "Mantenha as mesmas entradas. Confirme que uma asserção falhou no original e que a proposta passou no teste. "
                "Registre falhas de importação ou isolamento separadamente."
            )
            fact = (
                f"Na mudança em {subject}, uma asserção de {test} falhou na base {source['base'][:12]}. "
                f"A proposta {source['candidate'][:12]} passou no mesmo teste."
            )
        else:
            context = f"Regression comparison for the change to {module} with {test}."
            skill = (
                f"Use {test} from this task's plan to compare the original and proposed versions of {subject}. "
                "Use identical inputs. Confirm an assertion failure on the original and a pass on the candidate. "
                "Report any import or isolation failure separately."
            )
            fact = (
                f"For the change to {subject}, {test} failed an assertion at {source['base'][:12]}. "
                f"The proposed version {source['candidate'][:12]} passed the same test."
            )
    for kind, title, body in (
        ("Skill", f"Testar alterações em {module}" if pt else f"Test changes to {module}", skill),
        ("Knowledge", f"Regressão em {module}" if pt else f"Regression results for {module}", fact),
    ):
        yield Document(
            kind=kind,
            name=f"{kind.lower()}-{stem}-{tag}",
            title=title,
            version="1.0.0",
            capability="tests.design" if kind == "Skill" else "",
            body=body,
            applies=context,
            exception=limit,
            source=(f"{test} em {module} · base {source['base'][:12]} · execução {source['execution']}" if pt
                    else f"{test} on {module} · base {source['base'][:12]} · run {source['execution']}"),
        ).model_dump()


def append(db, key, number, doc, origin, author):
    for other in db.execute(
        "SELECT n.doc " + CURRENT + " AND n.item!=? UNION ALL SELECT n.doc " + APPROVED + " AND n.item!=?",
        (key, ACCOUNT, key),
    ):
        existing = json.loads(other["doc"])
        check(
            (existing["name"], existing["version"]) != (doc["name"], doc["version"]),
            "Another saved item has this ID and version. Choose a different ID or version.",
        )
    digest = fingerprint([key, number, doc, origin])
    db.execute(
        "INSERT INTO pilot_notes VALUES(?,?,?,?,?,?,?)",
        (key, number, digest, json.dumps(doc), json.dumps(origin), author, timestamp()),
    )
    return digest


def capture(project, db, task):
    if not project.memory or phase(task) != "Succeeded":
        return
    try:
        origin, _ = evidence(project, db, task)
        for doc in suggestions(origin, pt=portuguese(task["spec"].get("request", ""))):
            key = fingerprint([origin["uid"], origin["execution"], doc["kind"]])
            if not db.execute(
                "SELECT 1 FROM pilot_notes WHERE item=?", (key,)
            ).fetchone():
                validate_document(doc, project)
                append(db, key, 1, doc, origin, "Receipt check")
    except (
        HTTPException,
        InvalidDraft,
        KeyError,
        ValueError,
        TypeError,
        IndexError,
        AttributeError,
    ):
        # A missing or invalid receipt must not turn into organizational knowledge.
        return


def initialize(project, db):
    db.execute("""CREATE TABLE IF NOT EXISTS pilot_notes(
                  item TEXT, revision INTEGER, digest TEXT UNIQUE, doc TEXT, origin TEXT, author TEXT, created TEXT,
                  PRIMARY KEY(item, revision))""")
    db.execute("""CREATE TABLE IF NOT EXISTS pilot_reviews(
                  digest TEXT REFERENCES pilot_notes(digest), action TEXT, actor TEXT, created TEXT,
                  PRIMARY KEY(digest, action))""")
    # Upgrade only the revisions that were visible under the original latest-only rule.
    # An approval hidden by an older installation must never reappear during startup.
    if not db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='pilot_publications'"
    ).fetchone():
        db.execute("""CREATE TABLE pilot_publications(
                      item TEXT PRIMARY KEY, digest TEXT NOT NULL UNIQUE REFERENCES pilot_notes(digest))""")
        db.execute(
            "INSERT INTO pilot_publications SELECT n.item, n.digest "
            + CURRENT
            + " AND "
            + REVIEWED,
            (ACCOUNT,),
        )
    db.execute("""CREATE TABLE IF NOT EXISTS pilot_restores(
                  digest TEXT PRIMARY KEY REFERENCES pilot_notes(digest),
                  source TEXT NOT NULL REFERENCES pilot_notes(digest))""")
    # Review events and their effect on selection share a transaction, including in offline trials.
    db.execute("""CREATE TRIGGER IF NOT EXISTS pilot_publish AFTER INSERT ON pilot_reviews
                  BEGIN
                    INSERT INTO pilot_publications(item, digest)
                    SELECT item, digest FROM pilot_notes WHERE digest=NEW.digest AND NEW.action='approve'
                    ON CONFLICT(item) DO UPDATE SET digest=excluded.digest;
                    DELETE FROM pilot_publications WHERE digest=NEW.digest AND NEW.action='withdraw';
                  END""")
    for row in db.execute("SELECT data FROM pilot_tasks").fetchall():
        capture(project, db, json.loads(row["data"]))


def eligibility(project, db, origin):
    if not origin:
        return ""
    try:
        task = project.read(db, origin["task"])
        current, receipt = evidence(project, db, task)
        if current != origin:
            return "Evidence changed"
        if origin.get("kind") != "document":
            if "changedFiles" in origin:
                check(task_scope(project, task).get("kind") == "project", "The project policy changed.")
                check(project.origin(db, task) == task["status"]["plan"]["origin"], "The request changed.")
            else:
                project.source(db, task, historical=True)
        if not task["status"].get("evaluation"):
            return "Awaiting owner evaluation"
        verify_acceptance(task, receipt)
        return ""
    except (
        InvalidDraft,
        HTTPException,
        KeyError,
        ValueError,
        TypeError,
        AttributeError,
        IndexError,
    ):
        return "Check the source, evidence and owner acceptance"


def reviews_for(db, digest):
    return [
        dict(r)
        for r in db.execute(
            "SELECT * FROM pilot_reviews WHERE digest=? ORDER BY rowid", (digest,)
        )
    ]


CURRENT = """FROM pilot_notes n WHERE NOT EXISTS
             (SELECT 1 FROM pilot_notes newer WHERE newer.item=n.item AND newer.revision>n.revision)"""
REVIEWED = """EXISTS (
             SELECT 1 FROM pilot_reviews r WHERE r.digest=n.digest AND r.action='approve' AND r.actor=?
             AND NOT EXISTS (SELECT 1 FROM pilot_reviews later
                             WHERE later.digest=n.digest AND later.rowid>r.rowid))"""
APPROVED = (
    """FROM pilot_notes n JOIN pilot_publications p
              ON p.item=n.item AND p.digest=n.digest WHERE """
    + REVIEWED
)


def verified_note(row):
    entry = dict(row)
    entry["document"] = json.loads(entry.pop("doc"))
    entry["origin"] = json.loads(entry["origin"])
    check(
        fingerprint([entry["item"], entry["revision"], entry["document"], entry["origin"]])
        == entry["digest"],
        "A saved revision failed its integrity check.",
    )
    return entry


def load(project, db, digest=None, *, history=False):
    query = "SELECT n.* " + CURRENT
    rows = (
        db.execute(query + " AND n.digest=?", (digest,))
        if digest
        else db.execute(query + " ORDER BY n.rowid DESC")
    )
    results = []
    for row in rows.fetchall():
        entry = verified_note(row)
        origin = entry["origin"]
        reviews = reviews_for(db, entry["digest"])
        state = reviews[-1]["action"] if reviews else "draft"
        entry.update(
            state=state, reviews=reviews, blocked=eligibility(project, db, origin)
        )
        if history:
            published = db.execute(
                "SELECT n.digest " + APPROVED + " AND n.item=?", (ACCOUNT, entry["item"])
            ).fetchone()
            entry["publishedDigest"] = published["digest"] if published else None
            restored = dict(
                db.execute(
                    """SELECT r.digest, r.source FROM pilot_restores r
                   JOIN pilot_notes n ON n.digest=r.digest WHERE n.item=?""",
                    (entry["item"],),
                )
            )
            entry["restoredFrom"] = restored.get(entry["digest"])
            entry["history"] = [
                verified_note(r)
                for r in db.execute(
                    """SELECT * FROM pilot_notes
                       WHERE item=? AND revision<? ORDER BY revision DESC""",
                    (entry["item"], entry["revision"]),
                )
            ]
            for rev in entry["history"]:
                check(rev.pop("origin") == origin, "A previous revision has a different source.")
                rev["restoredFrom"] = restored.get(rev["digest"])
                rev["reviews"] = reviews_for(db, rev["digest"])
                rev["state"] = rev["reviews"][-1]["action"] if rev["reviews"] else "draft"
        results.append(entry)
    if digest:
        check(results, "This revision is no longer current. Reload curation.")
        return results[0]
    return results


def publication(db, digest):
    row = db.execute("SELECT n.* " + APPROVED + " AND n.digest=?", (ACCOUNT, digest)).fetchone()
    return verified_note(row) if row else None


def excerpt(entry):
    doc = entry["document"]
    return {
        "digest": entry["digest"],
        "revision": entry["revision"],
        "reviewedBy": ACCOUNT,
        **{
            k: doc[k]
            for k in (
                "name",
                "title",
                "version",
                "kind",
                "applies",
                "body",
                "exception",
            )
        },
    }


def reference(project, db, digest):
    if not digest:
        return None
    check(project.memory, "Local memory is disabled.", 403)
    entry = publication(db, digest)
    check(
        entry and not eligibility(project, db, entry["origin"]),
        "This memory revision is no longer available. Choose a current reference.",
    )
    return excerpt(entry)


def projection(project, db):
    """Only searchable, verified fields can leave the source transaction."""
    rows = db.execute("SELECT n.* " + APPROVED, (ACCOUNT,))
    return [
        {"digest": entry["digest"], **{k: entry["document"][k] for k in ("title", "applies", "exception")}}
        for entry in map(verified_note, rows)
        if not eligibility(project, db, entry["origin"])
    ]


def offers_for(project, db, ranking, selected, explain):
    found, offers = {}, []
    for match in ranking["matches"]:
        digest = match["digest"]
        entry = publication(db, digest)
        if not entry or eligibility(project, db, entry["origin"]):
            continue
        found[digest] = excerpt(entry)
        offer = {"digest": digest, "terms": match["terms"]}
        if explain:
            offer["match"] = {
                "method": match["method"], "rank": len(offers) + 1,
                "semanticScore": match["semanticScore"], "citation": entry["document"]["source"],
            }
        if entry["origin"]:
            offer["sourceTask"] = entry["origin"]["task"]
        offers.append(offer)
    if selected and selected not in found:
        entry = publication(db, selected)
        if entry and not eligibility(project, db, entry["origin"]):
            found[selected] = excerpt(entry)
    response = {"references": list(found.values()), "suggestions": offers}
    if explain:
        response["retrieval"] = {k: v for k, v in ranking.items() if k != "matches"}
        if ranking["matches"] and not offers:
            response["retrieval"]["reason"] = "source_changed"
    return response


def lookup(project, db, text, selected=None):
    """In-process single-snapshot lookup for the offline comparison tools."""
    ranking = search(text, projection(project, db), project="")
    return offers_for(project, db, ranking, selected, False)


def register(app, project, reader):
    auth = Depends(reader)

    def authorize(user):
        check(
            project.memory
            and user["owner"] == ACCOUNT
            and project.who(user["token"]) == ACCOUNT,
            "Local memory is disabled.",
            403,
        )
        project.check_scope()

    @app.get("/api/memory")
    def memory(user=auth):
        authorize(user)
        with project.store.db() as db:
            db.execute("BEGIN")
            return load(project, db, history=True)

    @app.get("/api/memory/references")
    def references(user=auth):
        authorize(user)
        with project.store.db() as db:
            db.execute("BEGIN")
            rows = db.execute("SELECT n.* " + APPROVED + " ORDER BY n.rowid DESC", (ACCOUNT,))
            return [excerpt(entry) for entry in map(verified_note, rows)
                    if not eligibility(project, db, entry["origin"])]

    @app.post("/api/memory/suggest")
    def suggest_references(body: Inquiry, user=auth):
        # A read-only lookup. Keep the draft out of URLs, history and execution receipts.
        authorize(user)
        check(body.text.strip(), "Enter a request or outcome.", 422)
        with project.store.db() as db:
            db.execute("BEGIN")
            documents = projection(project, db)
        ranking = search(body.text, documents, project=project.scope["project"])
        # A withdrawal or source change may have committed while the service ranked.
        authorize(user)
        with project.store.db() as db:
            db.execute("BEGIN")
            return offers_for(project, db, ranking, body.selected, body.explain)

    @app.post("/api/memory/save")
    def save(body: Save, user=auth):
        authorize(user)
        doc = body.document.model_dump()
        validate_document(doc, project)
        with project.store.db(write=True) as db:
            key, number, origin = uuid4().hex, 1, None
            check(not body.restore or body.previous, "Choose an item to restore.", 422)
            if body.previous:
                old = load(project, db, body.previous)
                check(
                    old["state"] == body.previousState,
                    "The review changed. Reload before editing.",
                )
                check(old["document"]["kind"] == doc["kind"], "The draft type is fixed.")
                key, number, origin = old["item"], old["revision"] + 1, old["origin"]
                if body.restore:
                    source = db.execute(
                        "SELECT * FROM pilot_notes WHERE item=? AND digest=?", (key, body.restore)
                    ).fetchone()
                    check(source, "Choose a revision from this item's history.")
                    prior = verified_note(source)
                    check(
                        prior["origin"] == origin and prior["document"] == doc,
                        "The selected revision or source changed.",
                    )
                    check(not old["blocked"], "Check the original source before restoring.")
                    check(
                        body.restore != body.previous or old["state"] in ("withdraw", "dismiss"),
                        "This revision is already current.",
                    )
                else:
                    check(old["document"] != doc, "This revision has no changes.")
            digest = append(db, key, number, doc, origin, ACCOUNT)
            if body.restore:
                db.execute("INSERT INTO pilot_restores VALUES(?,?)", (digest, body.restore))
            return load(project, db, digest, history=True)

    @app.post("/api/memory/decision")
    def decide(body: Decision, user=auth):
        authorize(user)
        with project.store.db(write=True) as db:
            if body.action == "withdraw":
                active = publication(db, body.digest)
                check(active, "Only the published revision can be withdrawn.")
                latest = db.execute(
                    "SELECT n.digest " + CURRENT + " AND n.item=?", (active["item"],)
                ).fetchone()["digest"]
            else:
                latest = body.digest
                entry = load(project, db, latest)
                check(entry["state"] == "draft", "Review the current draft first.")
                if body.action == "approve":
                    check(
                        not entry["blocked"],
                        "An accepted delivery and verified source are required.",
                    )
            db.execute(
                "INSERT INTO pilot_reviews VALUES(?,?,?,?)",
                (body.digest, body.action, ACCOUNT, timestamp()),
            )
            return load(project, db, latest, history=True)
