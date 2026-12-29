"""Read commit and work-item metadata from project-approved sources."""

import base64
import hashlib
import json
import os
import re
import subprocess
from contextlib import contextmanager
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit

import httpx
from fastapi import HTTPException

from .review import component_guard, reviewed

RUN_REFERENCE = re.compile(r"^HybridTeam-Run:[ \t]*(ht-[0-9a-f]{22})[ \t]*$", re.IGNORECASE | re.MULTILINE)
SLUG = re.compile(r"^[\w.-]+(?:/[\w.-]+)*$", re.ASCII)
KEY_LIMIT = 180
TITLE_LIMIT = 500
BODY_LIMIT = 4000
GITHUB_API = "https://api.github.com"
GITEA_COMPATIBLE = ("gitea", "forgejo")


class SourceReviewRequired(HTTPException):
    def __init__(self):
        super().__init__(
            409, "This activity source needs an enabled, approved catalog revision for this destination."
        )


class ProviderHTTPError(HTTPException):
    def __init__(self, status):
        self.provider_status = status
        super().__init__(502, f"The provider returned HTTP {status}. Check the project and its credential.")


def identifiers(text):
    return list(dict.fromkeys(v.lower() for v in RUN_REFERENCE.findall(text.replace("\r\n", "\n"))))[:15]


def activity_revision(event) -> str:
    """Identify the stored import, independent of draft edits and later execution status."""
    fields = ("id", "connection", "kind", "source_key", "title", "body", "url", "recorded")
    snapshot = ["activity-v1", *(event[key] for key in fields), json.loads(event["run_ref"])]
    return hashlib.sha256(json.dumps(snapshot, separators=(",", ":")).encode()).hexdigest()


def resolve_activity(store, reference):
    """Look up an imported record. A pasted link is a lookup key, never a network destination."""
    if re.fullmatch(r"[0-9a-fA-F]{7,64}", reference):
        where = "a.source_key GLOB ? AND a.kind='commit'"
        params = (reference.lower() + "*",)
    elif re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,64}-[0-9]+", reference):
        where = "a.source_key=? AND a.kind='issue'"
        params = (reference.upper(),)
    else:
        try:
            url = urlsplit(reference)
        except ValueError:
            url = None
        if (not url or url.scheme != "https" or not url.hostname or url.username is not None
                or not url.path.strip("/") or "\\" in reference or any(c.isspace() for c in reference)):
            raise HTTPException(422, "Paste a source HTTPS link, a Jira key or at least seven Git SHA characters.")
        where = "a.url IN (?, ?)"
        canonical = "https://" + url.netloc.lower() + url.path.rstrip("/")
        params = (canonical, canonical + "/")
    matches = store.rows(
        """SELECT a.id,a.kind,a.source_key,a.title,c.name AS connection_name,c.project,c.ref
           FROM activity a JOIN connections c ON a.connection=c.id
           WHERE c.enabled=1 AND """ + where + " ORDER BY c.name,a.source_key LIMIT 21",
        params,
    )
    if not matches:
        raise HTTPException(404, "No synced item matches. Check the link and sync an active connection.")
    if len(matches) > 20:
        raise HTTPException(409, "Too many matches. Use the full source link or a longer SHA.")
    return matches


def content(value):
    if isinstance(value, str):
        return value
    if not isinstance(value, dict):
        return ""
    if value.get("type") == "text":
        return str(value.get("text", ""))
    sep = "" if value.get("type") in ("paragraph", "heading") else "\n"
    return sep.join(content(item) for item in value.get("content", []))


def item(kind, key, title, body, recorded, link=""):
    safe_link = link if isinstance(link, str) and urlsplit(link).scheme == "https" else ""
    source = str(body or "")[:64000]
    try:
        recorded = (
            datetime.fromisoformat(str(recorded).replace("Z", "+00:00"))
            .astimezone(timezone.utc)
            .isoformat()
        )
    except (TypeError, ValueError):
        recorded = ""
    return {
        "kind": kind,
        "key": str(key)[:KEY_LIMIT],
        "title": str(title or "Untitled")[:TITLE_LIMIT],
        "body": source[:BODY_LIMIT],
        "recorded": str(recorded or "")[:40],
        "url": safe_link[:1600],
        "references": identifiers(str(title or "") + "\n" + source),
    }


def github_commit(data):
    commit = data["commit"]
    message = commit["message"]
    return item(
        "commit",
        data["sha"],
        message.split("\n", 1)[0],
        message,
        commit["committer"]["date"],
        data["html_url"],
    )


def github_issue(data):
    return item(
        "pull request" if "pull_request" in data else "issue",
        data["number"],
        data["title"],
        data.get("body"),
        data["updated_at"],
        data["html_url"],
    )


def public_activity(kind, project, records):
    """Limit public imports to web links on the selected project, without local run associations."""
    if kind == "github":
        web = f"https://github.com/{project}"
        pages = {"commit": "commit", "issue": "issues", "pull request": "pull"}
    elif kind == "gitlab":
        web = f"https://gitlab.com/{project}/-"
        pages = {"commit": "commit", "issue": "issues", "merge request": "merge_requests"}
    else:
        raise HTTPException(422, "Unknown public provider.")
    for record in records:
        page = pages.get(record["kind"])
        key = record["key"]
        pattern = r"[a-f0-9]{40}|[a-f0-9]{64}" if page == "commit" else r"[1-9][0-9]{0,18}"
        if not page or not re.fullmatch(pattern, key):
            raise HTTPException(502, "The provider returned an invalid activity identifier.")
        record["url"] = f"{web}/{page}/{key}"
        record["references"] = []
    return records


def forge_api(base):
    """Accept an operator's HTTPS origin or API v1 base, including a deployment prefix."""
    try:
        url = urlsplit(base if isinstance(base, str) else "")
        if (
            url.scheme == "https"
            and url.hostname
            and url.port != 0
            and re.fullmatch(r"(?:[\w.-]+|\[[0-9a-fA-F:]+\])(?::\d{1,5})?", url.netloc, re.ASCII)
            and not re.search(r"[?#\s\x00-\x1f\x7f]", base)
            and re.fullmatch(r"(?:(?:/[\w.-]+)*/api/v1)?/?", url.path, re.ASCII)
            and not {".", ".."}.intersection(url.path.split("/"))
        ):
            path = url.path.rstrip("/") or "/api/v1"
            return "https://" + url.netloc.lower() + path
    except ValueError:
        pass
    raise HTTPException(422, "Choose a configured HTTPS site with an API v1 endpoint.")


def forge_activity(get, base, project, ref):
    """Read Gitea and Forgejo metadata. Only the approved site can supply link destinations."""
    repo = "/repos/" + quote(project, safe="/")
    web = base.removesuffix("/api/v1") + "/" + project
    records = {}

    def page(endpoint, **params):
        rows = get(repo + "/" + endpoint, limit=50, **params)
        if not isinstance(rows, list) or len(rows) > 50:
            raise HTTPException(502, "The provider returned an invalid activity page.")
        return rows

    params = {"sha": ref} if ref else {}
    empty = False
    try:
        commits = page("commits", stat=False, verification=False, files=False, **params)
    except ProviderHTTPError as exc:
        # Both APIs return 409 for commits and 404 for pulls before the first commit.
        if exc.provider_status != 409:
            raise
        metadata = get(repo)
        if metadata.get("full_name") != project or metadata.get("empty") is not True:
            raise
        commits, empty = [], True
    for row in commits:
        sha = row["sha"]
        commit = row["commit"]
        message = commit["message"]
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
            raise HTTPException(502, "The provider returned an invalid commit ID.")
        records["commit", sha] = item(
            "commit", sha, message.split("\n", 1)[0], message, commit["committer"]["date"],
            f"{web}/commit/{sha}",
        )
    for endpoint, kind, options in (
        ("issues", "issue", {"type": "issues"}),
        ("pulls", "pull request", {"sort": "recentupdate"}),
    ):
        if empty and endpoint == "pulls":
            continue
        for row in page(endpoint, state="all", **options):
            # Some versions also include pull requests in the issue feed.
            if endpoint == "issues" and row.get("pull_request") is not None:
                continue
            number = row["number"]
            if (
                type(number) is not int or not 0 < number < 2**63
                or not isinstance(row["title"], str)
                or row.get("body") is not None and not isinstance(row["body"], str)
            ):
                raise HTTPException(502, "The provider returned an invalid work item.")
            records[kind, number] = item(
                kind, number, row["title"], row.get("body"), row["updated_at"],
                f"{web}/{endpoint}/{number}",
            )
    return list(records.values())


class Sources:
    def __init__(self, sites, transport=None):
        self.sites = {s["id"]: s for s in sites}
        self.transport = transport
        self.tls = httpx.create_ssl_context(trust_env=False)

    def is_public_forge(self, site_id):
        return False

    def options(self):
        return [
            {
                "id": s["id"],
                "name": s["name"],
                "kind": s["kind"],
                "projects": list(s.get("projects", {})),
            }
            for s in self.sites.values()
        ]

    def catalog_source(self, entry, namespace):
        spec, meta = entry.get("spec", {}), entry.get("metadata", {})
        settings = spec.get("settings", {})
        if (
            spec.get("category") != "Integration"
            or settings.get("purpose") != "activity"
            or spec.get("reviewRequired") is not True
            or spec.get("enabled") is not True
            or meta.get("namespace") != namespace
            or not reviewed(entry)
        ):
            return None
        scope = {
            "site": settings.get("site", ""),
            "project": settings.get("project", ""),
            "ref": settings.get("ref", ""),
        }
        try:
            self.validate(scope["site"], scope["project"], scope["ref"])
        except HTTPException:
            return None
        return {
            **scope,
            "displayName": spec["displayName"],
            "catalogRevision": {
                "name": meta["name"],
                "uid": meta["uid"],
                "generation": meta["generation"],
                "version": spec["version"],
            },
        }

    def catalog_options(self, rancher, token):
        if not component_guard(rancher, token):
            return []
        return [
            option
            for item in rancher.items(token, "catalogentries")
            if (option := self.catalog_source(item, rancher.namespace))
        ]

    def require_revision(self, rancher, token, revision, scope):
        if not component_guard(rancher, token):
            raise SourceReviewRequired()
        path = rancher.project + "/catalogentries/" + quote(revision["name"], safe="")
        try:
            entry = rancher.call("GET", path, token)
        except HTTPException as exc:
            if exc.status_code == 404:
                raise SourceReviewRequired() from exc
            raise
        option = self.catalog_source(entry, rancher.namespace)
        if (
            not option
            or option["catalogRevision"] != revision
            or any(option[key] != scope[key] for key in ("site", "project", "ref"))
        ):
            raise SourceReviewRequired()

    def validate(self, site_id, project, ref):
        site = self.sites.get(site_id)
        if not site or not SLUG.fullmatch(project) or any(p in (".", "..") for p in project.split("/")):
            raise HTTPException(422, "Choose an available source and enter a valid project.")
        projects = site.get("projects", {})
        if site["kind"] in GITEA_COMPATIBLE:
            if not isinstance(projects, dict) or project not in projects:
                raise HTTPException(422, "Choose a repository allowed on this site.")
            site = {**site, "base": forge_api(site.get("base", ""))}
        elif (site["kind"] == "git" or projects or site.get("tokenEnv")) and project not in projects:
            raise HTTPException(
                422, "This repository or project is outside the configured connection scope."
            )
        if site["kind"] == "jira":
            pattern = r"([a-z0-9][a-z0-9-]{0,60}[a-z0-9]|[a-z0-9])/" if site.get("tenantProject") else ""
            if not re.fullmatch(pattern + r"[A-Z][A-Z0-9_]{0,64}", project) or ref:
                raise HTTPException(422, "Choose a Jira site and project key, without a branch.")
        if site["kind"] in ("github", "gitlab", *GITEA_COMPATIBLE) and (
            "/" not in project or site["kind"] != "gitlab" and project.count("/") != 1
        ):
            raise HTTPException(422, "Use the repository path, including its owner or group.")
        if ref and (
            not SLUG.fullmatch(ref) or ref.startswith("-") or ".." in ref or ref.endswith(("/", "."))
        ):
            raise HTTPException(422, "Enter a branch such as main.")
        return site

    @contextmanager
    def _reader(self, site, base):
        if urlsplit(base).scheme != "https" and self.transport is None:
            raise HTTPException(503, "The remote provider needs a configured HTTPS endpoint.")
        headers = {"Accept": "application/json"}
        if site.get("tokenEnv"):
            token = os.environ.get(site["tokenEnv"])
            if not token:
                raise HTTPException(503, "The provider credential is unavailable.")
            if site["kind"] == "jira" and site.get("email"):
                headers["Authorization"] = (
                    "Basic " + base64.b64encode((site["email"] + ":" + token).encode()).decode()
                )
            elif site["kind"] in GITEA_COMPATIBLE:
                if not re.fullmatch(r"[!-~]+", token):
                    raise HTTPException(503, "The provider credential is unavailable.")
                headers["Authorization"] = "token " + token
            else:
                headers["Authorization"] = "Bearer " + token
        with httpx.Client(
            base_url=base,
            headers=headers,
            timeout=12,
            trust_env=False,
            follow_redirects=False,
            verify=self.tls,
            transport=self.transport,
        ) as client:

            def get(path, **params):
                try:
                    with client.stream("GET", path, params=params) as response:
                        if response.status_code != 200:
                            raise ProviderHTTPError(response.status_code)
                        data = bytearray()
                        for chunk in response.iter_bytes():
                            data.extend(chunk)
                            if len(data) > 8_000_000:
                                raise HTTPException(
                                    502, "The provider response exceeded the import window."
                                )
                    return json.loads(data)
                except (httpx.RequestError, ValueError) as exc:
                    raise HTTPException(502, "The provider could not return its activity.") from exc

            yield get

    def read(self, cfg):
        site = self.validate(cfg["site"], cfg["project"], cfg["ref"])
        if site["kind"] == "git":
            return self.git(site["projects"][cfg["project"]], cfg["ref"])
        project = cfg["project"]
        if site["kind"] == "jira" and site.get("tenantProject"):
            tenant, project = project.split("/")
            base = "https://" + tenant + ".atlassian.net"
        else:
            base = site["base"].rstrip("/")
        with self._reader(site, base) as get:
            if site["kind"] in GITEA_COMPATIBLE:
                return forge_activity(get, base, project, cfg["ref"])
            if site["kind"] == "github":
                path = "/repos/" + quote(project, safe="/")
                params = {"sha": cfg["ref"]} if cfg["ref"] else {}
                commits = get(path + "/commits", per_page=50, **params)
                issues = get(
                    path + "/issues", per_page=50, state="all", sort="updated", direction="desc"
                )
                return [github_commit(c) for c in commits] + [github_issue(i) for i in issues]
            if site["kind"] == "gitlab":
                path = "/projects/" + quote(project, safe="")
                params = {"ref_name": cfg["ref"]} if cfg["ref"] else {}
                commits = get(path + "/repository/commits", per_page=50, **params)
                records = [
                    item("commit", c["id"], c["title"], c["message"], c["committed_date"], c["web_url"])
                    for c in commits
                ]
                for endpoint, kind in (("issues", "issue"), ("merge_requests", "merge request")):
                    for i in get(
                        path + "/" + endpoint,
                        per_page=50,
                        scope="all",
                        order_by="updated_at",
                        sort="desc",
                    ):
                        records.append(
                            item(
                                kind,
                                i["iid"],
                                i["title"],
                                i.get("description"),
                                i["updated_at"],
                                i["web_url"],
                            )
                        )
                return records
            if site["kind"] == "jira":
                result = get(
                    "/rest/api/3/search/jql",
                    jql='project = "' + project + '" ORDER BY updated DESC',
                    fields="summary,description,updated",
                    maxResults=50,
                )
                return [
                    item(
                        "issue",
                        i["key"],
                        i["fields"]["summary"],
                        content(i["fields"].get("description")),
                        i["fields"]["updated"],
                        base + "/browse/" + quote(i["key"], safe=""),
                    )
                    for i in result["issues"]
                ]
            raise HTTPException(422, "Unknown provider.")

    def recheck_github(self, cfg, event):
        """Check one captured import before dispatch without updating the stored revision."""
        invalid = "Select a complete GitHub issue or commit from the configured repository."
        changed = "The GitHub activity changed or is no longer eligible. Sync and review it again."
        try:
            project, connection = cfg["project"], cfg["id"]
            site = self.validate(cfg["site"], project, cfg["ref"])
            kind, key = event["kind"], event["source_key"]
            if (
                site["kind"] != "github"
                or site["base"] not in (GITHUB_API, GITHUB_API + "/")
                or not connection
                or event["connection"] != connection
                or not event["id"]
                or not event["recorded"]
                or len(key) >= KEY_LIMIT
            ):
                raise HTTPException(409, invalid)
            if kind == "issue" and re.fullmatch(r"[1-9][0-9]*", key):
                page, endpoint = "issues", "issues"
            elif kind == "commit" and re.fullmatch(r"[0-9a-f]{40}", key):
                page, endpoint = "commit", "commits"
            else:
                raise HTTPException(409, invalid)
            url = f"https://github.com/{project}/{page}/{key}"
            if event["url"] != url:
                raise HTTPException(409, invalid)
            # Earlier imports have no truncation flag. At either limit a removed
            # suffix could otherwise leave the same stored revision.
            if len(event["title"]) >= TITLE_LIMIT or len(event["body"]) >= BODY_LIMIT:
                raise HTTPException(
                    409, "This GitHub import may be truncated. Dispatch requires complete text."
                )
            expected = activity_revision(event)
        except (KeyError, TypeError, ValueError, RecursionError) as exc:
            raise HTTPException(409, invalid) from exc

        repo = "/repos/" + quote(project, safe="/")
        path = f"{repo}/{endpoint}/{key}"
        try:
            with self._reader(site, GITHUB_API) as get:
                data = get(path)
            if (
                data["html_url"] != url
                or data.get("url", GITHUB_API + path) != GITHUB_API + path
                or data.get("repository_url", GITHUB_API + repo) != GITHUB_API + repo
                or "pull_request" in data
            ):
                raise HTTPException(409, changed)
            if kind == "issue":
                if (
                    data["state"] != "open"
                    or type(data["number"]) is not int
                    or not isinstance(data["title"], str)
                    or not data["title"]
                    or (data["body"] is not None and not isinstance(data["body"], str))
                    or not isinstance(data["updated_at"], str)
                ):
                    raise HTTPException(409, changed)
                record = github_issue(data)
            else:
                if (
                    data["sha"] != key
                    or not isinstance(data["commit"]["message"], str)
                    or not isinstance(data["commit"]["committer"]["date"], str)
                ):
                    raise HTTPException(409, changed)
                record = github_commit(data)
        except (KeyError, TypeError, ValueError, OverflowError, RecursionError) as exc:
            raise HTTPException(502, "GitHub returned an invalid activity.") from exc
        current = {
            **record,
            "id": event["id"],
            "connection": connection,
            "source_key": record["key"],
            "run_ref": json.dumps(record["references"]),
        }
        if activity_revision(current) != expected:
            raise HTTPException(409, changed)

    @staticmethod
    def git(repo, ref):
        revision = "refs/heads/" + ref if ref else "HEAD"
        try:
            result = subprocess.run(
                [
                    "git",
                    "--no-pager",
                    "--no-replace-objects",
                    "-C",
                    repo,
                    "-c",
                    "log.showSignature=false",
                    "log",
                    "-50",
                    "-z",
                    "--no-decorate",
                    "--notes=hybridteam",
                    "--format=%H%x00%cI%x00%s%x00%b%x00%N",
                    revision,
                    "--",
                ],
                capture_output=True,
                timeout=12,
                check=True,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise HTTPException(
                502, "The registered Git repository or branch could not be read."
            ) from exc
        fields = result.stdout.decode("utf-8", "replace").split("\0")
        values = []
        for index in range(0, len(fields) - 4, 5):
            sha, date, title, body, notes = fields[index : index + 5]
            if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", sha):
                values.append(item("commit", sha, title, body + "\n" + notes, date))
        return values

    def sync(self, store, key, rancher, token, *, schedule=None):
        rows = store.connections(key)
        connection = rows[0] if rows else None
        if not connection or not connection["enabled"]:
            raise HTTPException(409, "This connection is offline.")
        revision = connection.get("catalogRevision")
        if not revision and self.sites.get(connection["site"], {}).get("kind") in GITEA_COMPATIBLE:
            raise SourceReviewRequired()
        if schedule is not None and revision != schedule.get("catalogRevision"):
            raise SourceReviewRequired()
        if revision:
            self.require_revision(rancher, token, revision, connection)
        try:
            records = self.read(connection)
        except (KeyError, TypeError, IndexError, AttributeError) as exc:
            raise HTTPException(502, "The provider returned an unexpected activity format.") from exc
        from .store import now

        if revision:
            self.require_revision(rancher, token, revision, connection)
        with store.db(write=True) as db:
            current = db.execute(
                "SELECT revision,enabled FROM connections WHERE id=?", (connection["id"],)
            ).fetchone()
            if not current or not current["enabled"] or current["revision"] != connection["revision"]:
                raise HTTPException(409, "The connection changed during sync. Review its settings.")
            for record in records:
                identity = hashlib.sha256(
                    json.dumps([connection["id"], record["kind"], record["key"]]).encode()
                ).hexdigest()[:32]
                db.execute(
                    """INSERT INTO activity(id,connection,kind,source_key,title,body,url,recorded,run_ref)
                           VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(connection,kind,source_key) DO UPDATE SET
                           title=excluded.title,body=excluded.body,url=excluded.url,recorded=excluded.recorded,run_ref=excluded.run_ref""",
                    (
                        identity,
                        connection["id"],
                        record["kind"],
                        record["key"],
                        record["title"],
                        record["body"],
                        record["url"],
                        record["recorded"],
                        json.dumps(record["references"]),
                    ),
                )
            db.execute(
                "UPDATE connections SET synced=?,message=? WHERE id=?",
                (now(), f"Read {len(records)} activities.", connection["id"]),
            )
        return len(records)
