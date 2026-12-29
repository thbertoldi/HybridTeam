"""Public pilot imports through the real Studio routes with a local, in-memory HTTP transport."""

import json
import os
import secrets
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace.app import create_app
from hybridteam_workspace.sources import Sources
from lab.pilot_project import ACCOUNT, PilotProject, worker
from lab.pilot_sources import REPO, SCOPE, PilotSources

ORIGIN = "http://127.0.0.6:4321"
GITHUB = "https://api.github.com/repos/team/studio"
GITLAB = "https://gitlab.com/api/v4/projects/team%2Fgroup%2Fstudio"
SHA = "a" * 40
DATE = "2026-01-01T01:00:00Z"
RUN = "HybridTeam-Run: ht-" + "a" * 22
GH = {
    "site": "public-github",
    "project": "team/studio",
    "ref": "",
    "name": "GitHub Studio",
}
GL = {
    "site": "public-gitlab",
    "project": "team/group/studio",
    "ref": "release/v2",
    "name": "GitLab Studio",
}


class PublicForges(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch(
                "socket.socket.connect", side_effect=AssertionError("Live connection")
            )
        )
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "HT_CLUSTER": "local",
                    "HT_NAMESPACE": "engineering",
                    "HT_ORIGIN": ORIGIN,
                    "HT_DATA": str(self.root),
                    "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
                    "HT_RANCHER_API": "https://project.invalid",
                    "HT_STATIC": str(self.root),
                    "HT_PUBLIC_FORGES": "1",
                },
            )
        )
        self.calls = []
        self.pages = {
            GITHUB: {
                "full_name": "Team/Studio",
                "private": False,
                "visibility": "public",
                "default_branch": "main",
            },
            GITHUB + "/branches/main": {"name": "main"},
            GITHUB + "/commits": [
                {
                    "sha": SHA,
                    "commit": {"message": RUN, "committer": {"date": DATE}},
                    "html_url": "https://elsewhere.invalid/commit",
                }
            ],
            GITHUB + "/issues": [
                {
                    "number": 37,
                    "title": "Check",
                    "body": RUN,
                    "updated_at": DATE,
                    "html_url": "https://elsewhere.invalid/issue",
                }
            ],
            GITLAB: {
                "path_with_namespace": GL["project"],
                "visibility": "public",
                "default_branch": "main",
            },
            GITLAB + "/repository/branches/release%2Fv2": {"name": GL["ref"]},
            GITLAB + "/repository/commits": [
                {
                    "id": SHA,
                    "title": "Edit",
                    "message": RUN,
                    "committed_date": DATE,
                    "web_url": "https://elsewhere.invalid",
                }
            ],
            GITLAB + "/issues": [],
            GITLAB + "/merge_requests": [
                {
                    "iid": 15,
                    "title": "Review",
                    "description": RUN,
                    "updated_at": DATE,
                    "web_url": "https://elsewhere.invalid",
                }
            ],
        }
        self.transport = httpx.MockTransport(self.forge)

    def forge(self, request):
        self.assertEqual(request.method, "GET")
        self.assertFalse(
            {"authorization", "cookie", "private-token"} & set(request.headers)
        )
        url = str(request.url).split("?")[0].replace("/Team/Studio", "/team/studio")
        self.calls.append(url)
        page = self.pages[url]
        if isinstance(page, int):
            return httpx.Response(
                page, headers={"Location": "https://elsewhere.invalid"}
            )
        if url.endswith("/commits"):
            expected = (
                {"sha": "main"} if url.startswith(GITHUB) else {"ref_name": GL["ref"]}
            )
            self.assertEqual(dict(request.url.params), {"per_page": "50", **expected})
        return httpx.Response(200, json=page)

    def studio(self):
        scope = self.root / "scope.json"
        scope.write_text(
            json.dumps({"project": REPO, "model": "fixture-model", "effort": "high"})
        )
        password = secrets.token_urlsafe()
        self.pilot = PilotProject(
            self.root, password, scope, documents=True, transport=self.transport
        )
        app = create_app(pilot=self.pilot)
        self.client = self.enterContext(
            TestClient(
                app,
                base_url=ORIGIN,
                headers={
                    "Origin": ORIGIN,
                    "X-HybridTeam-Workspace": "1",
                },
            )
        )
        self.assertEqual(self.client.post("/api/connections", json=GH).status_code, 401)
        self.post("login", {"username": ACCOUNT, "password": password})

    def post(self, path, data, expected=200):
        response = self.client.post("/api/" + path, json=data)
        self.assertEqual(response.status_code, expected, response.text[:180])
        return response.json()

    def test_public_imports_are_not_task_sources(self):
        self.studio()
        data = self.client.get("/api/connections").json()
        self.assertEqual(data["integrations"], [])
        self.assertEqual(
            [s["id"] for s in data["sites"] if s["publicReadOnly"]],
            [GH["site"], GL["site"]],
        )
        for spec in (GH, GL):
            c = self.post("connections", spec, 201)
            self.assertIsNone(c["catalogRevision"])
            self.assertEqual(c["ref"], spec["ref"] or "main")
            self.post("connections", dict(spec, name="Another"), 409)
            path = "connections/" + c["id"]
            self.post(
                path + "/revision",
                {"revision": 1, "catalogRevision": self.pilot.sources.pin},
                403,
            )
            self.assertEqual(self.post(path + "/sync", {}), {"read": 2})
            self.post(path + "/sync", {})
        events = self.client.get("/api/activity").json()
        self.assertEqual(len(events), 4)
        self.assertEqual(
            {e["url"] for e in events},
            {
                f"https://github.com/Team/Studio/commit/{SHA}",
                "https://github.com/Team/Studio/issues/37",
                f"https://gitlab.com/team/group/studio/-/commit/{SHA}",
                "https://gitlab.com/team/group/studio/-/merge_requests/15",
            },
        )
        for event in events:
            self.assertEqual(event["refs"], [])
            self.post(
                "tasks",
                {
                    "key": str(uuid4()),
                    "request": "Review",
                    "source": event["id"],
                    "sourceRevision": event["sourceRevision"],
                },
                409,
            )
        self.assertEqual(self.client.get("/api/tasks").json(), [])

    def test_denies_untrusted_paths_and_credentials_before_network(self):
        self.studio()
        for project in (
            "https://example.test/r",
            "a/../b",
            "a%2fb",
            "a@b/c",
            "a/b?token",
            "//other/x",
        ):
            self.post("connections", dict(GH, project=project), 422)
        for change in (
            {"site": "github"},
            {"ref": "../other"},
            {"base": "https://elsewhere.invalid"},
            {"token": "fixture"},
            {"site": "public-forgejo"},
        ):
            self.post("connections", {**GH, **change}, 422)
        self.post("connections", dict(GH, catalogRevision=self.pilot.sources.pin), 403)
        self.assertFalse(self.calls)

    def test_redirect_private_or_changed_identity_fails_closed(self):
        self.studio()
        meta = self.pages[GITHUB]
        for page, status in [
            (302, 502),
            (404, 422),
            (dict(meta, private=True), 422),
            (dict(meta, full_name="team/other"), 422),
            (dict(meta, visibility="internal"), 422),
        ]:
            self.pages[GITHUB] = page
            self.post("connections", GH, status)
        self.assertEqual(self.calls, [GITHUB] * 5)
        self.assertEqual(self.client.get("/api/connections").json()["connections"], [])

    def test_sync_rechecks_visibility_and_does_not_store_partial_pages(self):
        self.studio()
        c = self.post("connections", GL, 201)
        sync = "connections/" + c["id"] + "/sync"
        self.pages[GITLAB]["visibility"] = "private"
        self.post(sync, {}, 422)
        self.pages[GITLAB]["visibility"] = "public"
        self.pages[GITLAB + "/merge_requests"][0]["iid"] = "../../other"
        self.post(sync, {}, 502)
        self.assertEqual(self.client.get("/api/activity").json(), [])
        self.assertIsNone(self.pilot.store.connections(c["id"])[0]["synced"])

    def test_opt_in_is_exact_and_pilot_only(self):
        self.assertFalse(Sources([]).is_public_forge("public-github"))
        for value in ("", "true", "yes", "0"):
            with patch.dict(os.environ, HT_PUBLIC_FORGES=value):
                sources = PilotSources(Mock(has_code=False), self.transport)
                self.assertEqual(sources.options(), [])
                with self.assertRaises(HTTPException):
                    sources.verify_public("public-github", "team/studio", "")
        self.assertFalse(self.calls)

    def test_local_pin_stays_scoped_to_the_original_site(self):
        pilot = Mock(has_code=True)
        sources = PilotSources(pilot, self.transport)
        self.assertEqual(sources.pin["uid"], worker.digest(SCOPE))
        sources.require_revision(pilot, "local", sources.pin, SCOPE)
        pilot.check_scope.assert_called_once()
        for change in (
            {"site": "public-github"},
            {"ref": "other"},
            {"project": "team/studio"},
        ):
            with self.assertRaises(HTTPException):
                sources.require_revision(
                    pilot, "local", sources.pin, {**SCOPE, **change}
                )
        with self.assertRaises(HTTPException):
            sources.recheck_github({**SCOPE, "site": "public-github"}, {})
        self.assertFalse(self.calls)
