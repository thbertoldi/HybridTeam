"""Project-local provenance for activity readers. No provider calls or execution authority."""

import json
import re
from urllib.parse import urlsplit

from fastapi import HTTPException

from .rancher import SOURCE_KEYS, phase
from .sources import GITEA_COMPATIBLE, SLUG, activity_revision, forge_api
from .store import digest

PREFIX = "hybridteam.local/"
PROJECT_CODE = PREFIX + "project-code"
PAGES = {
    "github": {"commit": "commit", "issue": "issues", "pull request": "pull"},
    "gitlab": {"commit": "-/commit", "issue": "-/issues", "merge request": "-/merge_requests"},
    **{kind: {"commit": "commit", "issue": "issues", "pull request": "pulls"} for kind in GITEA_COMPATIBLE},
}


def _jira_page(base, tenant_project, project, kind, key):
    if tenant_project:
        tenant, _, project = project.partition("/")
        if not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,60}[a-z0-9])?", tenant):
            return ""
        base = f"https://{tenant}.atlassian.net"
    if (kind != "issue" or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,64}", project)
            or not re.fullmatch(project + r"-[1-9][0-9]*", key)
            or not re.fullmatch(r"https://[\w.-]+(?::\d{1,5})?(?:/[\w.-]+)*", base, re.ASCII)):
        return ""
    try:
        parsed = urlsplit(base)
        if parsed.port == 0 or {".", ".."}.intersection(parsed.path.split("/")):
            return ""
    except ValueError:
        return ""
    return f"{base}/browse/{key}"


def _link(provider, connection, event):
    """Only link the exact canonical web page for the configured site, project and item."""
    project = connection["project"]
    kind, key = event["kind"], event["source_key"]
    base = connection.get("base") or ""
    if not isinstance(base, str):
        return ""
    base = base.rstrip("/")
    if provider == "jira":
        page = _jira_page(base, connection.get("tenantProject"), project, kind, key)
        return page if event["url"] == page else ""
    page = PAGES.get(provider, {}).get(kind)
    pattern = r"[0-9a-f]{40}|[0-9a-f]{64}" if kind == "commit" else r"[1-9][0-9]{0,18}"
    if (not page or not re.fullmatch(pattern, key) or not SLUG.fullmatch(project)
            or "/" not in project or any(p in (".", "..") for p in project.split("/"))
            or (provider != "gitlab" and project.count("/") != 1)):
        return ""
    if provider in GITEA_COMPATIBLE:
        try:
            web = forge_api(base).removesuffix("/api/v1")
        except HTTPException:
            return ""
    else:
        web = f"https://{provider}.com"
        if base and base != {"github": "https://api.github.com", "gitlab": "https://gitlab.com/api/v4"}[provider]:
            return ""
    expected = f"{web}/{project}/{page}/{key}"
    return expected if event["url"] == expected else ""


def _source(row, activity, revision):
    provider = row.get("provider", row["site"].removeprefix("public-"))
    url = row["url"] if "provider" in row else _link(provider, row, row)
    return {
        "id": activity, "revision": revision, "kind": row["kind"], "key": row["source_key"],
        "title": row["title"], "recorded": row["recorded"], "url": url,
        "project": row["project"] if url else "", "provider": provider,
    }


def _identity(store, meta):
    return (meta.get("namespace") == store.namespace and isinstance(meta.get("uid"), str)
            and bool(meta["uid"]) and isinstance(meta.get("name"), str) and bool(meta["name"]))


def _matches(saved, meta, connection, activity, revision):
    return (saved["task"], saved["connection"], saved["activity"], saved["revision"]) == (
        meta["name"], connection, activity, revision
    )


def associate_tasks(store, events, tasks):
    """Attach project tasks to their imports separately from run references found in text."""
    imports = {event["id"]: event for event in events}
    candidates = {}
    for task in tasks:
        meta = task["metadata"]
        annotations = meta.get("annotations") or {}
        if PROJECT_CODE in annotations:
            continue
        event = imports.get(annotations.get(PREFIX + "source"))
        if event and event["connection"] == annotations.get(PREFIX + "connection") and _identity(store, meta):
            candidates[meta["uid"]] = (task, event, annotations.get(PREFIX + "source-revision"))

    # Look up by task UID, including snapshots whose annotations now point to a different item.
    uids = list(candidates)
    for start in range(0, len(uids), 900):
        batch = uids[start:start + 900]
        rows = store.rows(
            """SELECT s.uid, s.task, s.connection, s.activity, s.revision, c.id AS same_scope
               FROM task_sources s LEFT JOIN connections c
               ON s.connection=c.id AND s.site=c.site AND s.project=c.project AND s.ref=c.ref
               WHERE s.uid IN (""" + ",".join("?" for _ in batch) + ")",
            batch,
        )
        snapshots = {row["uid"]: row for row in rows}
        for uid in batch:
            task, event, revision = candidates[uid]
            meta, saved = task["metadata"], snapshots.get(uid)
            if saved and (not saved["same_scope"] or not _matches(saved, meta, event["connection"], event["id"], revision)):
                continue
            current = None
            if isinstance(revision, str) and re.fullmatch(r"[a-f0-9]{64}", revision):
                current = revision == event["sourceRevision"]
            event.setdefault("tasks", []).append({
                "name": meta["name"], "phase": phase(task), "current": current,
                "binding": "studio" if saved else "annotations",
            })


def record_source(store, task, event, connection):
    """Record the import observed before a successful create, even if a sync finished during it."""
    meta = task["metadata"]
    annotations = meta.get("annotations") or {}
    revision = activity_revision(event)
    if (PROJECT_CODE in annotations or not _identity(store, meta) or not connection["enabled"]
            or event["connection"] != connection["id"]
            or annotations.get(PREFIX + "source") != event["id"]
            or annotations.get(PREFIX + "connection") != connection["id"]
            or annotations.get(PREFIX + "source-revision") != revision):
        return
    provider = connection.get("kind") or connection["site"].removeprefix("public-")
    url = _link(provider, connection, event)
    # The project database owns this snapshot independently of the mutable activity and connection.
    with store.db(write=True) as db:
        db.execute(
            """INSERT INTO task_sources(uid,task,connection,site,provider,project,ref,activity,revision,
                                        kind,source_key,title,url,recorded)
               SELECT ?,?,id,site,?,project,ref,?,?,?,?,?,?,? FROM connections
               WHERE id=? AND site=? AND project=? AND ref=? ON CONFLICT(uid) DO NOTHING""",
            (meta["uid"], meta["name"], provider, event["id"], revision, event["kind"], event["source_key"],
             event["title"], url, event["recorded"], connection["id"], connection["site"],
             connection["project"], connection["ref"]),
        )


def _plan_source(origin, current, activity, connection, revision):
    """A pilot plan retained the item identity and link, without the old title or timestamp."""
    if (not isinstance(origin, dict) or not current or origin.get("revision") != revision
            or origin.get("project") != current["project"]):
        return None
    kind, key = origin.get("kind"), origin.get("key")
    if not isinstance(kind, str) or not isinstance(key, str):
        return None
    # This is the same project-local item ID generated by Sources.sync.
    if activity != digest(json.dumps([connection, kind, key]))[:32]:
        return None
    row = {**current, "kind": kind, "source_key": key, "url": origin.get("url"), "title": "", "recorded": ""}
    return _source(row, activity, revision)


def _project_source(store, task, project_origin):
    """Only the local project can verify a direct request and its pinned repository."""
    meta, status = task["metadata"], task.get("status") or {}
    annotations = meta["annotations"]
    if (not project_origin or not _identity(store, meta) or status.get("classification") != "engineering"
            or annotations[PROJECT_CODE] != "true" or PREFIX + "source" in annotations
            or PREFIX + "connection" in annotations):
        return None
    try:
        with store.db() as db:
            origin = project_origin(db, task)
        base, revision = origin["key"], origin["revision"]
        if (origin["kind"] != "project" or not re.fullmatch(r"[a-f0-9]{40}", base)
                or not re.fullmatch(r"[a-f0-9]{64}", revision)
                or base != annotations[PREFIX + "project-base"] or revision != annotations[PREFIX + "source-revision"]):
            return None
        plan = status.get("plan")
        if plan is not None and (plan.get("origin") != origin or plan.get("baseCommit") != base
                                 or plan.get("taskUID") != meta["uid"]):
            return None
        url = _link("github", origin, {"kind": "commit", "source_key": base, "url": origin["url"]})
        if url:
            return {"kind": "project", "key": base, "project": origin["project"], "revision": revision,
                    "url": url, "provider": "github"}
    except (HTTPException, KeyError, TypeError, ValueError, AttributeError):
        return None


def provenance(store, task, *, project_origin=None):
    """Resolve the submitted revision separately from the latest synchronized content."""
    meta = task["metadata"]
    annotations = meta.get("annotations") or {}
    saved = store.one("SELECT * FROM task_sources WHERE uid=?", (meta.get("uid"),))
    if PROJECT_CODE in annotations:
        source = None if saved else _project_source(store, task, project_origin)
        if source:
            return {"state": "direct", "binding": "project", "source": source}
        return {"state": "unverified"}
    origin = ((task.get("status") or {}).get("plan") or {}).get("origin")
    if not saved and origin is None and SOURCE_KEYS.isdisjoint(annotations) and PREFIX + "project-base" not in annotations:
        return {"state": "direct"}

    activity = annotations.get(PREFIX + "source")
    connection = annotations.get(PREFIX + "connection")
    revision = annotations.get(PREFIX + "source-revision")
    if (not _identity(store, meta) or not all(isinstance(v, str) and v for v in (activity, connection, revision))
            or not re.fullmatch(r"[a-f0-9]{64}", revision)):
        return {"state": "unverified"}
    if saved and not _matches(saved, meta, connection, activity, revision):
        return {"state": "unverified"}

    current = store.one(
        """SELECT a.*, c.site, c.project, c.ref, c.enabled FROM connections c
           LEFT JOIN activity a ON a.id=? AND a.connection=c.id WHERE c.id=?""",
        (activity, connection),
    )
    if saved and current and any(saved[k] != current[k] for k in ("site", "project", "ref")):
        return {"state": "unverified"}

    result = {"state": "unavailable"}
    if saved:
        result.update(binding="studio", source=_source(saved, activity, revision))
    elif origin is not None:
        source = _plan_source(origin, current, activity, connection, revision)
        if not source:
            return {"state": "unverified"}
        result.update(binding="plan", source=source)
    else:
        result["binding"] = "annotations"

    if current:
        result["enabled"] = bool(current["enabled"])
    if not current or not current["id"]:
        return result
    if activity_revision(current) != revision:
        result["state"] = "changed"
        return result

    # Exact matches can describe a legacy association, never upgrade it to a Studio observation.
    result["state"] = "current"
    if not saved:
        result["source"] = _source(current, activity, revision)
    return result
