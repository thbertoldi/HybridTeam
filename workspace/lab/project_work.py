"""Project policy, task-bound check designs and immutable code inputs for the Studio pilot."""

import ast
import json
import re
import subprocess
import sys
from pathlib import Path

from fastapi import Depends, HTTPException
from hybridteam_workspace.rancher import phase
from hybridteam_workspace.store import now

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import codex_delivery as delivery
import codex_work as worker
from lab.codex_review import ACCOUNT

BASE = "hybridteam.local/project-base"
INTERNAL = "hybridteam.local/project-code"
REVISION = "hybridteam.local/source-revision"
ROOTS = ("workspace/hybridteam_workspace/", "charts/hybridteam-catalog/files/")


def require(condition, message, status=409):
    if not condition:
        raise HTTPException(status, message)


def task_grant(project, task):
    if project.scope.get("kind") != "project":
        return project.grant
    return worker.digest({"projectPolicy": project.grant, "code": task["metadata"]["uid"]})


def task_scope(project, task):
    """Recover the exact authorized modules for discussion and evidence review."""
    if project.scope.get("kind") != "project":
        return project.scope
    plan = task["status"]["plan"]
    files = [row["path"] for row in plan["sourceFiles"]]
    deps = [row["path"] for row in plan["check"]["dependencies"]]
    require(plan.get("projectPolicy") == project.grant and plan.get("projectCheck")
            and plan["projectCheck"] == task["spec"].get("projectCheck")
            and plan["taskUID"] == task["metadata"]["uid"]
            and plan["scopeSha256"] == task_grant(project, task)
            and plan["baseCommit"] == task["metadata"]["annotations"][BASE]
            and files and all(allowed(project.scope, path) for path in files),
            "The project or authorized files changed.")
    return {**project.scope, "baseCommit": plan["baseCommit"], "file": files[0],
            "test": plan["check"]["module"], "delivery": {"files": files, "dependencies": deps},
            "acceptance": task["spec"]["brief"]["acceptance"]}


def allowed(scope, path):
    return (isinstance(path, str) and re.fullmatch(delivery.MODULE, path) and not path.endswith("/check.py")
            and any(path == item or item in ROOTS and path.startswith(item) for item in scope["modules"]))


def validate(scope, repo):
    if (set(scope) != {"kind", "key", "project", "model", "effort", "modules"}
            or scope["key"] != "main" or scope["project"] != repo
            or scope["effort"] not in ("high", "xhigh", "max")
            or not re.fullmatch("[a-z][a-z0-9.-]{1,63}", scope["model"])
            or not isinstance(scope["modules"], list) or not scope["modules"]
            or not all(p in ROOTS or allowed(scope, p) for p in scope["modules"])):
        raise ValueError("Choose the project main branch, model, effort and authorized Python modules.")
    return scope


def revision():
    base = worker.git("rev-parse", "--verify", "refs/heads/main^{commit}").strip()
    worker.require(re.fullmatch(r"[0-9a-f]{40}", base), "Expected the local main branch.")
    return base


def base_of(task):
    base = task["metadata"]["annotations"].get(BASE, "")
    require(re.fullmatch("[0-9a-f]{40}", base), "Missing project revision.")
    return base


def internal(task):
    return bool(task["metadata"].get("annotations", {}).get(INTERNAL))


def request_origin(project, task):
    base = base_of(task)
    repo = project.scope["project"]
    stamp = worker.digest([repo, task["metadata"]["name"], task["spec"]["request"]])
    require(project.project_work and task["metadata"]["annotations"].get(REVISION) == stamp,
            "The project request changed.", 403)
    return {"kind": "project", "key": base, "project": repo, "revision": stamp,
            "url": f"https://github.com/{repo}/commit/{base}"}


def code_profile(project):
    import agent_protocol
    from lab.codex_review import catalog

    parts = worker.components(project.scope, revision(), worker.CLI_VERSION, scoped=True)
    plan = {"agent": worker.AGENT, "agentVersion": "2.0.0", "components": parts,
            "requiredCapabilities": ["code.revise", "evidence.prepare", "evidence.explain"]}
    agent_protocol.bind(plan, {}, document=False)
    project.entries = catalog({"profile": {"status": {"plan": plan}}})
    project.entries[worker.AGENT]["spec"].update(displayName="Codex patch author", description=plan["summary"])
    project.requirements = {"source": "brief", "materials": "", "preferredAgent": worker.AGENT,
                            "requiredSkills": [*worker.SKILLS, delivery.SKILL]}


def install(project):
    from lab import project_checks, project_recheck
    project.entries.update(project_checks.composition(project.scope))
    with project.store.db(write=True) as db:
        project_recheck.install(db)
        db.execute("""CREATE TABLE IF NOT EXISTS pilot_designs(
            id INTEGER PRIMARY KEY, uid TEXT NOT NULL, inputs TEXT NOT NULL, state TEXT NOT NULL,
            created INTEGER NOT NULL, data TEXT, usage TEXT, model TEXT, failure TEXT)""")
        columns = {row["name"] for row in db.execute("PRAGMA table_info(pilot_designs)")}
        for column in ("model", "failure"):
            if column not in columns:
                db.execute(f"ALTER TABLE pilot_designs ADD COLUMN {column} TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS task_designs ON pilot_designs(uid, id)")
        db.execute("UPDATE pilot_designs SET state='interrupted' WHERE state='running'")


def design_usage(project, user, tasks):
    """Expose counts only for visible tasks owned by this account, even after a failed proposal."""
    from lab.pilot_learning import turn_usage

    visible = {t["metadata"]["uid"]: t["metadata"]["name"] for t in tasks
               if t["spec"]["requestedBy"] == user["owner"]}
    with project.store.db() as db:
        for row in db.execute("""SELECT uid, model, state, usage, failure,
                              row_number() OVER (PARTITION BY uid ORDER BY id) AS turn
                              FROM pilot_designs WHERE json_extract(data,'$.author') IS NOT 'operator'
                              ORDER BY id"""):
            if row["uid"] in visible:
                yield {"task": visible[row["uid"]], "turn": row["turn"], "model": row["model"],
                       "state": row["state"], "failure": row["failure"],
                       **turn_usage(json.loads(row["usage"] or "{}"))}


def modules(project, task):
    """Only enumerate ordinary blobs from the immutable revision, never the worktree."""
    entries = worker.git("ls-tree", "-r", base_of(task), "--", *ROOTS).splitlines()
    return sorted(path for entry in entries if entry.startswith("100644 blob ")
                  and allowed(project.scope, path := entry.split("\t", 1)[1]))


def suggestions(paths, task):
    text = " ".join([task["spec"]["request"], *task["status"]["brief"].values()]).casefold()
    tokens = set(re.findall(r"[a-z][a-z0-9_]+", text))
    names = {p: Path(p).name for p in paths}

    def rank(path):
        name = names[path]
        stem = name[:-3]
        if path in text or re.search(r"(?<![\w./])" + re.escape(name) + r"(?![\w.])", text):
            return 2
        return int(stem in tokens or any(len(s) >= 4 and s in tokens for s in stem.split("_")))

    scores = {path: rank(path) for path in paths}
    return [{"path": path, "reason": ("available", "related", "mentioned")[scores[path]],
             "selected": scores[path] == 2 and (path in text or list(names.values()).count(names[path]) == 1)}
            for path in sorted(paths, key=lambda path: (-scores[path], path))]


def imports(node, path):
    if isinstance(node, ast.Import):
        return [item.name for item in node.names]
    if not isinstance(node, ast.ImportFrom):
        return []
    mod = node.module or ""
    if node.level:
        if node.level != 1 or not path.startswith(ROOTS[0]):
            return [".."]
        mod = "hybridteam_workspace" + ("." + mod if mod else "")
    if mod == "hybridteam_workspace":
        return [mod + "." + item.name for item in node.names]
    return [mod]


def dependencies(project, task, sources):
    """Resolve granted imports. Required, top-level imports must be available before a paid call."""
    grant = set(project.agent_cluster.allowed_dependencies)
    result = {}
    queue = list(sources.items())
    while queue:
        path, content = queue.pop()
        tree = ast.parse(content)
        required = {mod for node in tree.body for mod in imports(node, path)}
        for mod in sorted({m for node in ast.walk(tree) for m in imports(node, path)}):
            if mod.partition(".")[0] in sys.stdlib_module_names:
                continue
            dep = (ROOTS[0] + mod.split(".", 1)[1] if mod.startswith("hybridteam_workspace.")
                   else ROOTS[1] + mod) + ".py"
            if mod in required and dep not in sources:
                require(dep in grant and re.fullmatch(delivery.MODULE, dep),
                        f"Required import {mod} is outside the authorized test environment.", 422)
            if dep in grant and dep not in sources and dep not in result and re.fullmatch(delivery.MODULE, dep):
                result[dep] = worker.blob(base_of(task), dep, module=True)
                queue.append((dep, result[dep]))
    return sorted(result)


def latest(db, task):
    return db.execute("SELECT * FROM pilot_designs WHERE uid=? ORDER BY id DESC LIMIT 1",
                      (task["metadata"]["uid"],)).fetchone()


def proposal_for(row):
    if not row or row["state"] != "ready":
        return None
    data = json.loads(row["data"])
    digest = data.pop("digest")
    require(worker.digest([row["inputs"], data]) == digest, "The check proposal changed.")
    return {**data, "digest": digest, "attempt": row["id"]}


def check_selection(db, task):
    proposed = proposal_for(latest(db, task))
    require(proposed and proposed["digest"] == task["spec"].get("projectCheck"),
            "Inspect and confirm the latest verification proposal for this task.")
    return proposed


def identity(project, task, origin, profile, brief, paths, ref):
    return worker.digest({"policy": project.grant, "uid": task["metadata"]["uid"],
                          "base": base_of(task), "request": task["spec"]["request"], "origin": origin,
                          "profile": profile, "brief": brief, "files": paths, "reference": ref,
                          "destination": project.agent_cluster.public(),
                          "dependencies": project.agent_cluster.allowed_dependencies})


def profile(project):
    from lab import project_checks
    entries = project_checks.composition(project.scope)
    require(all(project.entries.get(k) == v for k, v in entries.items()),
            "The check designer or its components changed.", 403)
    return project_checks.describe(project.scope)


def prepare(project, db, task, origin, ref):
    item = check_selection(db, task)
    spec = task["spec"]
    expected = identity(project, task, origin, profile(project), spec["brief"], item["files"], ref)
    require(expected == latest(db, task)["inputs"] and all(allowed(project.scope, p) for p in item["files"]),
            "The project inputs or acceptance criteria changed. Review the checks again.")
    settings = project.scope
    config = {"agent": worker.AGENT, "model": settings["model"], "effort": settings["effort"],
              "skills": project.requirements["requiredSkills"],
              "tasks": [{"name": "project-code", "file": item["files"][0], "test": "test_project_" + item["digest"][:16],
                         "request": spec["request"], "brief": spec["brief"]}]}
    job = worker.prepare(config, base_of(task), worker.CLI_VERSION, designed_test=item["test"],
                         delivery={"files": item["files"], "dependencies": item["dependencies"]})["project-code"]
    plan = job.task["status"]["plan"]
    require(plan["check"]["coverage"] == item["coverage"] and plan["ready"], "The test coverage changed.")
    plan.update(projectCheck=item["digest"], projectPolicy=project.grant)
    if item.get("author") == "operator":
        plan["checkAuthor"] = "operator"
    else:
        plan["checkDesigner"] = profile(project)
    return job


def brief_for(request, answer):
    from hybridteam_workspace.request_language import portuguese
    return {"outcome": answer, "context": request, "acceptance": "",
            "constraints": ("Preserve os comportamentos existentes fora do escopo confirmado."
                            if portuguese(request) else "Preserve existing behavior outside the confirmed scope.")}


def check_commit(task, key):
    require(re.fullmatch("[0-9a-f]{40}", key), "Choose a full commit from the project.", 422)
    try:
        worker.git("merge-base", "--is-ancestor", key, base_of(task))
    except (OSError, subprocess.SubprocessError):
        raise HTTPException(409, "Update the local main branch before using this commit.") from None


def verified(project, db, user, name, body=None):
    from lab import pilot_memory
    project.check_scope()
    project.check_destination()
    task = project.read(db, name, {"uid": body.uid, "resourceVersion": body.revision} if body else None)
    require(user["owner"] == task["spec"]["requestedBy"] == project.who(user["token"]) == ACCOUNT
            and project.permitted(user["token"], "patch", "engineeringtasks", name)
            and db.execute("SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                           (user["id"], ACCOUNT, now())).fetchone(), "Project access is required.", 403)
    require(phase(task) in ("AwaitingConfirmation", "Planned")
            and task["status"]["classification"] == "engineering" and base_of(task),
            "Only open project code requests can design checks.")
    origin = project.origin(db, task)
    config = profile(project)
    if body is None:
        return task, config
    require(project.enabled and body.confirm == (body.testSource is None),
            "Choose a supplied test or authorize one check design call.", 403)
    require(body.profile == config["profile"], "Review the current check designer.")
    require(not body.referenceDigest or project.memory, "Memory is disabled.", 403)
    ref = pilot_memory.reference(project, db, body.referenceDigest)
    brief = body.brief.model_dump()
    criteria = [s.strip() for s in brief["acceptance"].splitlines() if s.strip()]
    require(criteria and len(set(criteria)) == len(criteria) and all(s.strip() for s in brief.values()),
            "Provide a complete brief with distinct acceptance criteria.", 422)
    inputs = identity(project, task, origin, config, brief, body.files, ref)
    return task, ref, inputs


def matching(row, inputs, test):
    if row and row["inputs"] == inputs and row["state"] == "ready":
        proposal = proposal_for(row)
        operator = proposal.get("author") == "operator"
        if operator == (test is not None) and (test is None or test == proposal["test"]):
            return proposal
    return None


def design(project, user, name, body):
    from lab import project_checks
    with project.store.db() as db:
        task, ref, inputs = verified(project, db, user, name, body)
        row = latest(db, task)
        if saved := matching(row, inputs, body.testSource):
            return saved
        require(body.previous == (row["id"] if row else None),
                "Review the latest design attempt before authorizing another call.")
        require(not row or row["state"] != "running", "A designer is already working on this task.")
        require(body.files and len(set(body.files)) == len(body.files)
                and set(body.files) <= set(modules(project, task)), "Choose authorized modules only.", 422)
        source = None if internal(task) else project.source(db, task)
    if source:
        project.sources.recheck_github(*source)
    try:
        cli = subprocess.check_output(["codex", "--version"], text=True, timeout=10,
                                      env=worker.cli_environment(), stderr=subprocess.DEVNULL).strip()
        require(cli == worker.CLI_VERSION, "The installed Codex CLI changed.")
        files = {path: worker.blob(base_of(task), path, module=True) for path in body.files}
        deps = dependencies(project, task, files)
    except (OSError, ValueError, SyntaxError, subprocess.SubprocessError):
        raise HTTPException(409, "Check the selected project files and Codex installation.") from None
    supplied = None
    if body.testSource is not None:
        try:
            supplied = project_checks.supplied(body.testSource, task["spec"]["request"],
                                                body.brief.model_dump(), files, deps, ref)
        except (SyntaxError, ValueError, TypeError, RecursionError, OverflowError):
            raise HTTPException(422, "Check the test structure, imports and criterion IDs.") from None
    with project.store.db(write=True) as db:
        current, _, stamp = verified(project, db, user, name, body)
        require(inputs == stamp, "The proposal inputs changed.")
        last = latest(db, current)
        if saved := matching(last, inputs, body.testSource):
            return saved
        require(not last or row and last["id"] == row["id"], "Review the latest design before continuing.")
        if supplied:
            result = {**supplied, "files": body.files, "dependencies": deps,
                      "brief": body.brief.model_dump(), "referenceDigest": body.referenceDigest}
            result["digest"] = worker.digest([inputs, result])
            claim = db.execute("INSERT INTO pilot_designs(uid,inputs,state,created,data) VALUES(?,?,'ready',?,?)",
                               (body.uid, inputs, now(), json.dumps(result))).lastrowid
            return {**result, "attempt": claim}
        claim = db.execute("INSERT INTO pilot_designs(uid,inputs,state,created,model) VALUES(?,?,'running',?,?)",
                           (body.uid, inputs, now(), project.scope["model"])).lastrowid
    usage = {}
    try:
        brief = body.brief.model_dump()
        output = project_checks.generate(project.scope, task["spec"]["request"], brief, files, deps, ref)
        usage = output["usage"]
        result = {**output, "files": body.files, "dependencies": deps, "brief": brief,
                  "referenceDigest": body.referenceDigest}
        result["digest"] = worker.digest([inputs, result])
        with project.store.db(write=True) as db:
            _, _, stamp = verified(project, db, user, name, body)
            require(stamp == inputs, "The task changed during check design.")
            db.execute("UPDATE pilot_designs SET state='ready',data=?,usage=? WHERE id=?",
                       (json.dumps(result), json.dumps(usage), claim))
        return {**result, "attempt": claim}
    except Exception as exc:
        failure = ("timeout" if isinstance(exc, subprocess.TimeoutExpired) else
                   "invalid" if isinstance(exc, project_checks.InvalidDesign) else
                   "changed" if isinstance(exc, HTTPException) else "unavailable")
        with project.store.db(write=True) as db:
            db.execute("UPDATE pilot_designs SET state='failed',usage=?,failure=? WHERE id=?",
                       (json.dumps(getattr(exc, "usage", usage)), failure, claim))
        if isinstance(exc, HTTPException):
            raise
        if isinstance(exc, project_checks.InvalidDesign):
            raise HTTPException(502, str(exc)) from None
        raise HTTPException(502, "The designer could not supply a verifiable test. Review before trying again.") from None


def verification_for(project, db, user, name):
    project.check_scope()
    require(db.execute("SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                       (user["id"], ACCOUNT, now())).fetchone(), "A current operator session is required.", 403)
    task = project.read(db, name)
    require(user["owner"] == task["spec"]["requestedBy"] == project.who(user["token"]) == ACCOUNT
            and project.permitted(user["token"], "get", "engineeringtasks", name),
            "Project access is required.", 403)
    status = task["status"]
    plan = status.get("plan", {})
    require(phase(task) in ("Succeeded", "Failed") and plan.get("projectCheck")
            and status.get("executionId") and plan.get("taskUID") == task["metadata"]["uid"]
            and db.execute("SELECT 1 FROM pilot_runs WHERE grant=? AND execution=?",
                           (plan.get("scopeSha256"), status["executionId"])).fetchone(),
            "No executed project plan for this task.")
    if phase(task) == "Succeeded":
        project.verify_delivery(db, task, history=True)
    item = check_selection(db, task)
    require(plan["projectCheck"] == item["digest"] and plan["check"]["sha256"] == worker.sha(item["test"])
            and plan["check"]["coverage"] == item["coverage"], "The saved verification changed.")
    task_scope(project, task)
    return task, item


def withdraw(project, db, task, reason):
    """Return only an unstarted reservation to planning. Keep its old execution ID for audit."""
    status = task["status"]
    require(phase(task) == "Queued" and not status.get("run") and not status.get("startedAt"),
            "The task has already left the queue.")
    execution = status["executionId"]
    released = db.execute("UPDATE pilot_runs SET grant=? WHERE grant=? AND execution=?",
                          ("withdrawn:" + execution, status["plan"]["scopeSha256"], execution))
    require(released.rowcount == 1, "The reservation changed.")
    status["queueWithdrawal"] = {"executionId": status.pop("executionId"), "queuedAt": status.pop("queuedAt"),
                                 "at": worker.now(), "reason": reason}
    status["phase"] = "Planned"
    task["spec"]["action"] = "plan"
    task["metadata"]["generation"] += 1
    status["observedGeneration"] = task["metadata"]["generation"]
    project.write(db, task)
    return task


def register(app, project, reader):
    from hybridteam_workspace.app import DeliveryBrief, delivery_input
    from hybridteam_workspace.evidence import HEX
    from lab.pilot_memory import Strict
    from pydantic import Field

    from lab import project_recheck

    project_recheck.register(app, project, reader)

    class Design(Strict):
        uid: str
        revision: str
        profile: str = Field(pattern=HEX)
        files: list[str] = Field(min_length=1)
        brief: DeliveryBrief
        referenceDigest: str | None = Field(default=None, pattern=HEX)
        previous: int | None = Field(default=None, strict=True, gt=0)
        testSource: str | None = Field(default=None, min_length=1)
        confirm: bool = Field(strict=True)

    operator = Depends(reader)
    body_input = delivery_input(Design, Design, project)

    class Cancel(Strict):
        uid: str
        revision: str
        executionId: str

    @app.post("/api/tasks/{name}/cancel-queue")
    def cancel_queue(name: str, body: Cancel, user=operator):
        with project.store.db(write=True) as db:
            task = project.read(db, name, {"uid": body.uid, "resourceVersion": body.revision})
            require(user["owner"] == task["spec"]["requestedBy"] == project.who(user["token"]) == ACCOUNT
                    and project.permitted(user["token"], "patch", "engineeringtasks", name)
                    and db.execute("SELECT 1 FROM sessions WHERE id=? AND owner=? AND expires>?",
                                   (user["id"], ACCOUNT, now())).fetchone(), "Project access is required.", 403)
            require(task["status"].get("executionId") == body.executionId, "The queued execution changed.")
            return withdraw(project, db, task, "owner")

    @app.get("/api/tasks/{name}/scope")
    def options(name: str, user=operator):
        with project.store.db() as db:
            task, config = verified(project, db, user, name)
            row = latest(db, task)
            proposal = proposal_for(row)
            if proposal:
                from lab import pilot_memory
                digest = proposal["referenceDigest"]
                try:
                    ref = pilot_memory.reference(project, db, digest)
                except HTTPException:
                    proposal = None
                if proposal and identity(project, task, project.origin(db, task), config,
                                         proposal["brief"], proposal["files"], ref) != row["inputs"]:
                    proposal = None
        return {**config, "project": project.scope["project"], "baseCommit": base_of(task),
                "enabled": project.enabled, "files": suggestions(modules(project, task), task),
                "state": row["state"] if row and (proposal or row["state"] != "ready") else "idle",
                "failure": row["failure"] if row else None,
                "attempt": row["id"] if row else None,
                "proposal": proposal}

    @app.post("/api/tasks/{name}/scope")
    def propose(name: str, body: Design = body_input, user=operator):
        return design(project, user, name, body)

    @app.get("/api/tasks/{name}/verification")
    def verification(name: str, user=operator):
        """Show the reviewed test from this execution without invoking the designer or running code."""
        with project.store.db() as db:
            db.execute("BEGIN")
            task, item = verification_for(project, db, user, name)
            status = task["status"]
            return {"execution": status["executionId"], "digest": item["digest"],
                    "test": item["test"], "summary": item["summary"], "coverage": item["coverage"]}

    @app.get("/api/tasks/{name}/bundle")
    def download(name: str, user=operator):
        from lab.project_bundle import bundle
        return bundle(project, user, name)
