"""Read synthetic Gitea and Forgejo activity through the managed Studio connector."""

import json
import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient

with patch.object(sys, "path", sys.path.copy()):
    from lab import source_fixture

from hybridteam_workspace import app as studio
from hybridteam_workspace.sources import SourceReviewRequired, Sources

PROJECT = "fixture/demo"
SCOPE = {"site": "forge", "project": PROJECT, "ref": "release/next"}
SHA = "0123456789abcdef" * 2 + "12345678"
RUN = "ht-" + "a" * 22
DATE = "2026-02-02T05:40:00+03:00"


class ForgeIntake(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Network forbidden")))
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.site = {
            "id": "forge", "kind": "gitea", "name": "Team forge",
            "base": "https://code.invalid:8443/team/api/v1/", "projects": {PROJECT: {}},
        }
        self.requests = []
        self.issue = {
            "number": 7, "title": "Handle zero retries", "body": "Accept zero.",
            "pull_request": None, "updated_at": DATE, "user": {"login": "ignored-reporter"},
            "html_url": "https://untrusted.invalid/wrong/project/issues/7?token=ignored",
        }
        self.pages = {
            "commits": [{
                "sha": SHA, "html_url": "https://ignored@untrusted.invalid/commit",
                "commit": {"message": "Check retries\n\nAdd tests.", "committer": {"date": DATE}},
            }],
            "issues": [self.issue, self.issue, {"number": 8, "pull_request": {}}],
            "pulls": [{
                "number": 8, "title": "Cover zero", "body": "HybridTeam-Run: " + RUN,
                "updated_at": DATE, "html_url": "javascript:ignored",
            }],
        }
        self.sources = Sources([self.site], httpx.MockTransport(self.respond))

    def respond(self, request):
        self.requests.append(request)
        endpoint = request.url.path.split("/")[-1]
        data = self.pages[endpoint]
        return data if isinstance(data, httpx.Response) else httpx.Response(200, json=data)

    def connect(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        config = Path(folder, "sites.json")
        config.write_text(json.dumps({"sites": [self.site]}))
        os.environ.update({
            "HT_CLUSTER": "trial", "HT_NAMESPACE": "engineering", "HT_RANCHER_API": "https://project.invalid",
            "HT_ORIGIN": "http://testserver", "HT_DATA": folder, "HT_STATIC": folder,
            "HT_SOURCES": str(config), "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
        })
        entry = deepcopy(source_fixture.SOURCE)
        entry["spec"].update(displayName="Team repository", settings={"purpose": "activity", **SCOPE})
        self.enterContext(patch.object(source_fixture, "SOURCE", entry))
        self.enterContext(patch.object(studio, "Rancher", source_fixture.FixtureRancher))
        self.enterContext(patch.object(studio, "Sources", return_value=self.sources))
        self.enterContext(patch.object(studio.Scheduler, "serve"))
        self.client = self.enterContext(TestClient(
            studio.create_app(), headers={"Origin": "http://testserver", "X-HybridTeam-Workspace": "1"}
        ))
        self.post("login", {"username": "fixture", "password": "fixture"})
        self.post("connections", {"name": "Unbound", **SCOPE}, 422)
        choices = self.get("connections")
        self.assertNotIn("tokenEnv", str(choices))
        self.assertNotIn(self.site["base"], str(choices))
        option, = choices["integrations"]
        option["name"] = option.pop("displayName")
        connection = self.post("connections", option, 201)
        self.sync = "connections/" + connection["id"] + "/sync"
        return connection["id"], entry

    def get(self, path):
        return self.client.get("/api/" + path).raise_for_status().json()

    def post(self, path, body, status=200):
        result = self.client.post("/api/" + path, json=body)
        self.assertEqual(result.status_code, status, result.text)
        return result.json()

    def test_gitea_with_operator_token_and_deployment_prefix(self):
        self.site["tokenEnv"] = "FIXTURE_FORGE_TOKEN"
        os.environ["FIXTURE_FORGE_TOKEN"] = "fixture-only"
        self.check_intake("https://code.invalid:8443/team", "token fixture-only")

    def test_forgejo_without_credentials(self):
        self.site.update(kind="forgejo", base="https://code.invalid")
        self.check_intake("https://code.invalid", None)

    def check_intake(self, root, authorization):
        connection, entry = self.connect()
        self.assertEqual(self.requests, [])
        self.assertEqual(self.post(self.sync, {}), {"read": 3})
        expected = {
            "commits": {"sha": "release/next", "files": "false", "stat": "false", "verification": "false"},
            "issues": {"type": "issues", "state": "all"},
            "pulls": {"state": "all", "sort": "recentupdate"},
        }
        self.assertEqual(len(self.requests), 3)
        for request in self.requests:
            endpoint = request.url.path.split("/")[-1]
            self.assertEqual(request.method, "GET")
            self.assertEqual(str(request.url).split("?")[0], f"{root}/api/v1/repos/{PROJECT}/{endpoint}")
            self.assertEqual(dict(request.url.params), {"limit": "50", **expected.pop(endpoint)})
            self.assertEqual(request.headers.get("Authorization"), authorization)

        events = self.get("activity")
        self.assertEqual(len(events), 3)
        self.assertNotIn("ignored", json.dumps(events))
        self.assertNotIn("fixture-only", json.dumps(events))
        self.assertEqual(self.post(self.sync, {}), {"read": 3})
        self.assertEqual(self.get("activity"), events)
        items = {e["kind"]: e for e in events}
        for kind, suffix in (("commit", "commit/" + SHA), ("issue", "issues/7"), ("pull request", "pulls/8")):
            event = items[kind]
            self.assertEqual(event["url"], f"{root}/{PROJECT}/{suffix}")
            self.assertEqual(event["recorded"], "2026-02-02T02:40:00+00:00")
            hit, = self.post("activity/resolve", {"reference": event["url"] + "#discussion"})
            self.assertEqual(hit["id"], event["id"])
        reference, = items["pull request"]["refs"]
        self.assertEqual(reference["id"], RUN)
        self.assertIsNone(reference["task"])
        self.assertEqual(items["commit"]["title"], "Check retries")
        self.assertEqual(self.post("activity/resolve", {"reference": SHA[:8]})[0]["id"], items["commit"]["id"])
        self.assertEqual(self.get("tasks"), [])
        self.assertEqual(len(self.requests), 6)

        issue = items["issue"]
        draft = {
            "key": str(uuid4()), "request": issue["title"] + "\n\n" + issue["body"] + " Keep my edit.",
            "source": issue["id"], "sourceRevision": issue["sourceRevision"],
        }
        self.issue["body"] += " Reject negative counts."
        self.post(self.sync, {})
        current, = self.get("activity?item=" + issue["id"])
        self.assertNotEqual(current["sourceRevision"], issue["sourceRevision"])
        self.post("tasks", draft, 409)
        draft["sourceRevision"] = current["sourceRevision"]
        task = self.post("tasks", draft, 201)
        self.assertEqual(task["metadata"]["annotations"], {
            "hybridteam.local/source": issue["id"], "hybridteam.local/connection": connection,
            "hybridteam.local/source-revision": current["sourceRevision"],
        })
        self.assertEqual(task["spec"]["request"], draft["request"])
        self.assertEqual(self.post("tasks", draft, 201), task)
        self.assertEqual(len(self.get("tasks")), 1)
        entry["metadata"]["generation"] += 1
        self.post(self.sync, {}, 409)
        self.assertEqual(len(self.requests), 9)

    def test_site_scope_and_credentials_are_checked_before_reading(self):
        for base in ("http://code.invalid", "https://user@code.invalid", "https://code.invalid/?token=test",
                     "https://code.invalid/api/v1#", "https://code.invalid/../api/v1", "https://code.invalid:99999",
                     "https://code.invalid\\other", "https://code.invalid/%2e/api/v1", "https://[invalid"):
            with self.subTest(base=base), self.assertRaises(HTTPException) as error:
                self.site["base"] = base
                self.sources.read(SCOPE)
            self.assertEqual(error.exception.status_code, 422)
        self.site["base"] = "https://code.invalid"
        for project in ("repo", "../demo", "extra/fixture/demo", "fixture/demo?x=y", "fixture/%2f"):
            self.site["projects"][project] = {}
            with self.subTest(project=project), self.assertRaises(HTTPException):
                self.sources.read({**SCOPE, "project": project})
        for change in ({"project": "other/demo"}, {"ref": "../other"}, {"site": "unregistered"}):
            with self.assertRaises(HTTPException):
                self.sources.read({**SCOPE, **change})
        self.site["projects"] = {}
        with self.assertRaises(HTTPException):
            self.sources.read(SCOPE)
        self.site.update(projects={PROJECT: {}}, tokenEnv="MISSING_FIXTURE_VALUE")
        with self.assertRaises(HTTPException) as missing:
            self.sources.read(SCOPE)
        self.assertEqual(missing.exception.status_code, 503)
        os.environ["MISSING_FIXTURE_VALUE"] = "invalid\nheader"
        with self.assertRaises(HTTPException) as invalid:
            self.sources.read(SCOPE)
        self.assertEqual(invalid.exception.status_code, 503)
        self.assertEqual(self.requests, [])

    def test_unbound_sync_and_github_dispatch_are_unavailable(self):
        connection = {**SCOPE, "id": "fixture", "enabled": True}
        store = Mock()
        store.connections.return_value = [connection]
        with self.assertRaises(SourceReviewRequired):
            self.sources.sync(store, "fixture", None, None)
        with self.assertRaises(HTTPException) as denied:
            self.sources.recheck_github(connection, {"kind": "issue", "source_key": "7"})
        self.assertEqual(denied.exception.status_code, 409)
        self.assertEqual(self.requests, [])

    def test_first_issue_can_arrive_before_the_first_commit(self):
        self.pages["commits"] = httpx.Response(409)
        self.pages["demo"] = {"full_name": PROJECT, "empty": True}
        self.pages["issues"] = [self.issue]
        records = self.sources.read({**SCOPE, "ref": ""})
        self.assertEqual([(r["kind"], r["key"]) for r in records], [("issue", "7")])
        self.assertNotIn("sha", self.requests[0].url.params)
        self.assertEqual([r.url.path.split("/")[-1] for r in self.requests], ["commits", "demo", "issues"])
        for change in ({"empty": False}, {"full_name": "other/demo"}):
            self.pages["demo"] = {"full_name": PROJECT, "empty": True, **change}
            with self.assertRaises(HTTPException) as conflict:
                self.sources.read(SCOPE)
            self.assertEqual(conflict.exception.status_code, 502)

    def test_redirects_and_malformed_pages_store_no_partial_activity(self):
        self.connect()
        self.pages["issues"] = httpx.Response(302, headers={"Location": "https://untrusted.invalid/"})
        self.post(self.sync, {}, 502)
        self.assertEqual(len(self.requests), 2)
        for page in ({"message": "unexpected"}, [self.issue] * 51, [{**self.issue, "number": "../8"}],
                     [{**self.issue, "body": {"user": "ignored"}}]):
            self.pages["issues"] = page
            self.post(self.sync, {}, 502)
        self.assertEqual(self.get("activity"), [])
