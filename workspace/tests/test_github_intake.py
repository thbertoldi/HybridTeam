"""Rehearse issue intake against Studio with a synthetic, read-only HybridTeam repository."""

import json
import os
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

# Keep the standalone lab launcher from changing import paths for other tests.
with patch.object(sys, "path", sys.path.copy()):
    from lab import source_fixture

from hybridteam_workspace import app as studio
from hybridteam_workspace.sources import Sources

REPO = "fixture-org/HybridTeam"
WEB = f"https://github.com/{REPO}"
API = "https://api.github.com"
# Fixed local history excerpt so the trial also works in a source archive.
SHA = "33f495eccfa014122457b583d343696c7b8b072a"
COMMIT = {
    "sha": SHA,
    "html_url": f"{WEB}/commit/{SHA}",
    "commit": {
        "message": "Validate imported revisions at task creation and preserve drafts and exact retries",
        "committer": {"date": "2026-12-16T02:20:10Z"},
    },
}
PR = {
    "number": 42,
    "title": "Check the import again before creating the task",
    "body": "Preserve the owner's edits while reviewing a newer issue.",
    "html_url": f"{WEB}/pull/42",
    "pull_request": {"url": f"{API}/repos/{REPO}/pulls/42"},
    "updated_at": "2026-12-16T03:00:00Z",
}


class GitHubIntake(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Network forbidden")))
        self.issue = {
            "number": 41,
            "title": "Regression: a stale Studio draft starts after a sync",
            "body": "Open a draft, change the issue and sync again. Require review before submission.",
            "html_url": f"{WEB}/issues/41",
            "user": {"login": "gh-reporter"},
            "assignee": {"login": "gh-triager"},
            "assignees": [{"login": "gh-triager"}],
            "updated_at": "2026-12-16T04:00:00Z",
        }
        folder = self.enterContext(tempfile.TemporaryDirectory())
        sites = [{"id": "github", "kind": "github", "name": "GitHub", "base": API, "projects": {REPO: {}}}]
        config = Path(folder, "sites.json")
        config.write_text(json.dumps({"sites": sites}))
        env = {
            "KUBECONFIG": os.devnull, "HT_ORIGIN": "http://testserver", "HT_CLUSTER": "trial",
            "HT_NAMESPACE": "engineering", "HT_RANCHER_API": "https://project.invalid",
            "HT_DATA": folder, "HT_STATIC": folder, "HT_SOURCES": str(config),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
        }
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.entry = deepcopy(source_fixture.SOURCE)
        self.entry["spec"].update(displayName="HybridTeam on GitHub", settings={
            "purpose": "activity", "site": "github", "project": REPO, "ref": "main",
        })
        self.reads = []
        reader = Sources(sites, httpx.MockTransport(self.github))
        self.enterContext(patch.object(source_fixture, "SOURCE", self.entry))
        self.enterContext(patch.object(studio, "Rancher", source_fixture.FixtureRancher))
        self.enterContext(patch.object(studio, "Sources", return_value=reader))
        self.enterContext(patch.object(studio.Scheduler, "serve"))
        self.client = self.enterContext(TestClient(
            studio.create_app(), headers={"Origin": env["HT_ORIGIN"], "X-HybridTeam-Workspace": "1"}
        ))
        self.login("connection-manager")
        self.option, = self.get("connections")["integrations"]
        self.option["name"] = self.option.pop("displayName")
        self.connection = self.post("connections", self.option, 201)
        self.path = "connections/" + self.connection["id"]

    def github(self, request):
        self.assertEqual(request.method, "GET")
        self.assertNotIn("Authorization", request.headers)
        endpoint = request.url.path.rsplit("/", 1)[-1]
        self.assertEqual(str(request.url).split("?")[0], f"{API}/repos/{REPO}/{endpoint}")
        self.reads.append(endpoint)
        if endpoint == "commits":
            self.assertEqual(request.url.params["sha"], "main")
            return httpx.Response(200, json=[COMMIT])
        self.assertEqual(endpoint, "issues")
        self.assertEqual(request.url.params["state"], "all")
        self.assertNotIn("sha", request.url.params)
        return httpx.Response(200, json=[self.issue, PR])

    def get(self, path):
        return self.client.get("/api/" + path).raise_for_status().json()

    def post(self, path, body, expected=200):
        response = self.client.post("/api/" + path, json=body)
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def login(self, owner):
        with patch.object(source_fixture.FixtureRancher, "who", return_value=owner):
            self.post("login", {"username": "fixture", "password": "fixture"})
        self.assertEqual(self.get("session")["owner"], owner)

    def sync(self):
        start = len(self.reads)
        self.assertEqual(self.post(self.path + "/sync", {}), {"read": 3})
        self.assertCountEqual(self.reads[start:], ["commits", "issues"])
        rows = self.get("activity")
        self.assertCountEqual([row["kind"] for row in rows], ["issue", "pull request", "commit"])
        return {row["kind"]: row for row in rows}

    def resolve(self, reference):
        hit, = self.post("activity/resolve", {"reference": reference})
        self.assertEqual((hit["project"], hit["ref"]), (REPO, "main"))
        row, = self.get("activity?item=" + hit["id"])
        return row

    @staticmethod
    def draft(issue):
        return {
            "key": str(uuid4()), "source": issue["id"], "sourceRevision": issue["sourceRevision"],
            "request": f"{issue['title']}\n\n{issue['body']}\n\nKeep my edits. Reproduce against {SHA}.",
        }

    def test_urls_and_code_sha_resolve_locally_but_only_the_selected_import_can_start(self):
        items = self.sync()
        self.assertEqual(self.sync(), items)
        self.assertEqual(self.resolve(PR["html_url"] + "#discussion"), items["pull request"])
        self.assertEqual(self.resolve(COMMIT["html_url"]), items["commit"])
        self.assertEqual(self.resolve(SHA[:10]), items["commit"])
        self.assertEqual(items["commit"]["source_key"], SHA)
        issue = self.resolve(self.issue["html_url"] + "?view=1#issuecomment-1")
        self.assertEqual(issue, items["issue"])
        self.assertEqual(issue["source_key"], "41")
        self.assertRegex(issue["sourceRevision"], r"^[0-9a-f]{64}$")
        draft = self.draft(issue)
        self.post("tasks", {**draft, "sourceRevision": SHA}, 422)
        self.post("tasks", {**draft, "sourceRevision": items["commit"]["sourceRevision"]}, 409)
        self.assertEqual(self.get("tasks"), [])
        self.assertEqual(len(self.reads), 4)

    def test_repository_and_project_boundaries_precede_provider_reads(self):
        another = {**self.option, "name": "Second connection"}
        self.post("connections", {**another, "project": "other/HybridTeam"}, 422)
        self.post("connections", {**another, "ref": "other"}, 409)
        self.post("connections", another, 409)
        self.assertEqual(self.reads, [])
        self.sync()
        self.post("activity/resolve", {"reference": "https://github.com/other/HybridTeam/issues/41"}, 404)
        draft = self.draft(self.resolve(self.issue["html_url"]))
        self.entry["metadata"]["namespace"] = "other-project"
        self.assertEqual(self.get("connections")["integrations"], [])
        self.post(self.path + "/sync", {}, 409)
        self.post("tasks", draft, 409)
        self.assertEqual(self.get("tasks"), [])
        self.assertEqual(len(self.reads), 2)

    def test_review_changed_issue_then_recover_exact_submission_during_pause(self):
        initial = self.sync()
        draft = self.draft(self.resolve(self.issue["html_url"]))
        self.issue["body"] += " Also check retry after a lost response."
        current = self.sync()
        self.assertEqual(current["commit"], initial["commit"])
        self.assertEqual(current["pull request"], initial["pull request"])
        issue = current["issue"]
        self.assertEqual(issue["id"], draft["source"])
        self.assertNotEqual(issue["sourceRevision"], draft["sourceRevision"])
        self.assertEqual(issue["body"], self.issue["body"])
        self.post("tasks", draft, 409)
        self.assertEqual(self.get("tasks"), [])
        confirmed = {**draft, "sourceRevision": issue["sourceRevision"]}
        task = self.post("tasks", confirmed, 201)
        self.assertEqual(task["spec"]["request"], draft["request"])
        self.assertEqual(task["metadata"]["annotations"], {
            "hybridteam.local/source": issue["id"], "hybridteam.local/connection": self.connection["id"],
            "hybridteam.local/source-revision": issue["sourceRevision"],
        })
        self.assertEqual(self.post("tasks", confirmed, 201), task)
        self.post("tasks", draft, 409)
        self.post("tasks", {**confirmed, "request": "Different text"}, 409)
        pr = current["pull request"]
        self.post("tasks", {**confirmed, "source": pr["id"], "sourceRevision": pr["sourceRevision"]}, 409)
        self.issue["body"] += " Check the stored task after the next sync."
        latest = self.sync()["issue"]
        self.assertNotEqual(latest["sourceRevision"], issue["sourceRevision"])
        paused = self.post(self.path + "/state", {"enabled": False, "revision": self.connection["revision"]})
        self.post(self.path + "/sync", {}, 409)
        self.post("activity/resolve", {"reference": self.issue["html_url"]}, 404)
        self.assertIn("paused", self.post("tasks", self.draft(latest), 409)["detail"])
        self.assertEqual(self.post("tasks", confirmed, 201), task)
        self.assertEqual(len(self.reads), 6)
        self.post(self.path + "/state", {"enabled": True, "revision": paused["revision"]})
        self.assertEqual(self.resolve(self.issue["html_url"]), latest)
        summary, = self.get("tasks")
        self.assertEqual(summary["uid"], task["metadata"]["uid"])
        self.assertEqual(summary["originRevision"], issue["sourceRevision"])

    def test_github_assignment_is_not_task_ownership_or_revision_evidence(self):
        issue = self.sync()["issue"]
        self.assertEqual(self.connection["owner"], "connection-manager")
        self.post("logout", {})
        self.login("studio-author")
        draft = self.draft(issue)
        task = self.post("tasks", draft, 201)
        summary, = self.get("tasks")
        self.assertEqual(task["metadata"]["namespace"], "engineering")
        self.assertEqual(task["spec"]["requestedBy"], "studio-author")
        self.assertEqual(summary["owner"], "studio-author")
        for username in ("gh-reporter", "gh-triager"):
            self.assertNotIn(username, json.dumps([issue, task, summary]))
        # Hold the timestamp fixed to isolate the effect of changing only assignment.
        self.issue.update(assignee=None, assignees=[])
        current = self.sync()["issue"]
        self.assertEqual(current.pop("tasks"), [{"name": task["metadata"]["name"], "current": True,
                                               "phase": summary["phase"], "binding": "studio"}])
        self.assertEqual(current, issue)
        self.post("logout", {})
        self.login("connection-manager")
        self.post("tasks", draft, 409)
        self.assertEqual(self.get("tasks"), [summary])
