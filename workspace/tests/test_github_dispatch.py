"""Recheck captured imports immediately before dispatch using a synthetic GitHub transport."""

import os
import tempfile
import unittest
from unittest.mock import patch

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException
from hybridteam_workspace.sources import Sources, activity_revision
from hybridteam_workspace.store import Store

PROJECT = "fixture-org/HybridTeam"
WEB = f"https://github.com/{PROJECT}"
API = "https://api.github.com"
REPO = f"{API}/repos/{PROJECT}"
SHA = "0123456789abcdef" * 2 + "12345678"
DATE = "2026-12-15T21:00:00Z"
ISSUE_URL = f"{REPO}/issues/41"
COMMIT_URL = f"{REPO}/commits/{SHA}"


class GitHubDispatch(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Network forbidden")))
        self.enterContext(patch.dict(os.environ, {"KUBECONFIG": os.devnull}, clear=True))
        self.issue = {
            "number": 41, "state": "open", "title": "Recheck the source",
            "body": "Keep the draft.\nHybridTeam-Run: ht-" + "a" * 22,
            "updated_at": DATE, "html_url": f"{WEB}/issues/41", "url": ISSUE_URL, "repository_url": REPO,
        }
        self.commit = {
            "sha": SHA, "html_url": f"{WEB}/commit/{SHA}", "url": COMMIT_URL,
            "commit": {"message": "Protect the draft\n\nAdd a regression test.", "committer": {"date": DATE}},
        }
        self.reads = []
        self.failure = None
        self.site = {"id": "forge", "kind": "github", "base": API, "projects": {PROJECT: {}}}
        self.sources = Sources([self.site], httpx.MockTransport(self.github))
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.store = Store(folder, Fernet.generate_key(), "fixture/engineering")
        with self.store.db(write=True) as db:
            db.execute(
                "INSERT INTO connections(id,name,site,project,ref,owner) VALUES(?,?,?,?,?,?)",
                ("source", "Fixture", "forge", PROJECT, "main", "curator"),
            )
        self.sync()

    def github(self, request):
        self.assertEqual(request.method, "GET")
        url = str(request.url)
        self.reads.append((url, request.headers.get("Authorization")))
        if self.failure is not None:
            return self.failure
        if url.startswith(REPO + "/commits?"):
            return httpx.Response(200, json=[self.commit])
        if url.startswith(REPO + "/issues?"):
            return httpx.Response(200, json=[self.issue])
        self.assertIn(url, (ISSUE_URL, COMMIT_URL))
        return httpx.Response(200, json=self.issue if url == ISSUE_URL else self.commit)

    def sync(self):
        self.assertEqual(self.sources.sync(self.store, "source", None, None), 2)
        self.cfg, = self.store.connections("source")
        self.events = {row["kind"]: row for row in self.store.rows("SELECT * FROM activity")}
        self.reads.clear()

    def denied(self, event, calls, status=409):
        self.reads.clear()
        with self.assertRaises(HTTPException) as denial:
            self.sources.recheck_github(self.cfg, event)
        self.assertEqual(denial.exception.status_code, status)
        self.assertEqual([url for url, _ in self.reads], calls)

    def test_recheck_one_exact_record_with_import_normalization_and_no_writes(self):
        before = self.store.rows("SELECT * FROM activity ORDER BY id")
        self.issue["updated_at"] = "2026-12-15T18:00:00-03:00"
        self.assertIsNone(self.sources.recheck_github(self.cfg, self.events["issue"]))
        self.assertIsNone(self.sources.recheck_github(self.cfg, self.events["commit"]))
        self.assertEqual(self.reads, [(ISSUE_URL, None), (COMMIT_URL, None)])
        self.assertEqual(self.store.rows("SELECT * FROM activity ORDER BY id"), before)
        self.assertEqual(self.store.connections("source"), [self.cfg])
        self.issue["body"] = None
        self.sync()
        self.assertIsNone(self.sources.recheck_github(self.cfg, self.events["issue"]))

    def test_credential_and_project_scope_apply_to_the_targeted_get(self):
        self.site["tokenEnv"] = "FIXTURE_TOKEN"
        self.denied(self.events["issue"], [], 503)
        os.environ["FIXTURE_TOKEN"] = "local-only"
        self.assertIsNone(self.sources.recheck_github(self.cfg, self.events["issue"]))
        self.assertEqual(self.reads, [(ISSUE_URL, "Bearer local-only")])
        self.site["projects"] = {}
        self.denied(self.events["issue"], [], 422)

    def test_invalid_import_never_selects_a_network_destination(self):
        event = self.events["issue"]
        for change in (
            {"kind": "pull request"}, {"kind": "unknown"}, {"connection": "other"}, {"recorded": ""},
            {"url": f"{WEB}/issues/42"}, {"url": f"{WEB}/pull/41"}, {"url": event["url"] + "?secret=x"},
            {"url": "https://github.com/other/repo/issues/41"}, {"url": "https://other.invalid/issues/41"},
            {"url": event["url"] + "/"}, {"url": event["url"] + "#comment"}, {"run_ref": "invalid"},
        ):
            with self.subTest(change=change):
                self.denied({**event, **change}, [])
        for key in ("", "0", "041", "-1", "1/../2", "41?query", "４１", "41\n"):
            self.denied({**event, "source_key": key, "url": f"{WEB}/issues/{key}"}, [])
        for key in (SHA[:7], "main", SHA + "0", "x" * 40, "a" * 64):
            self.denied({**self.events["commit"], "source_key": key, "url": f"{WEB}/commit/{key}"}, [])
        self.site["base"] = "https://other.invalid"
        self.denied(event, [])
        self.site.update(base=API, kind="gitlab")
        self.denied(event, [])

    def test_issue_must_still_be_open_and_match_the_entire_captured_revision(self):
        event, original = self.events["issue"], self.issue
        for change in (
            {"state": "closed"}, {"pull_request": None}, {"title": "Changed"}, {"body": "New body"},
            {"updated_at": "2026-12-15T21:00:01Z"}, {"number": 42}, {"number": "41"},
            {"html_url": f"{WEB}/issues/41#reply"}, {"url": f"{REPO}/issues/42"},
            {"repository_url": f"{API}/repos/other/repo"},
        ):
            with self.subTest(change=change):
                self.issue = {**original, **change}
                self.denied(event, [ISSUE_URL])
        self.issue = original
        self.denied({**event, "run_ref": "[]"}, [ISSUE_URL])
        for field in ("body", "state", "updated_at", "html_url"):
            self.issue = {k: v for k, v in original.items() if k != field}
            self.denied(event, [ISSUE_URL], 502)

    def test_commit_rechecks_exact_sha_and_full_message(self):
        event, original = self.events["commit"], self.commit
        for change in (
            {"sha": "b" * 40}, {"html_url": f"{WEB}/commit/{SHA[:10]}"},
            {"commit": {**original["commit"], "message": "Protect the draft\n\nChanged body."}},
            {"commit": {**original["commit"], "committer": {"date": "2026-12-15T21:00:01Z"}}},
        ):
            with self.subTest(change=change):
                self.commit = {**original, **change}
                self.denied(event, [COMMIT_URL])
        self.commit = {**original, "commit": {}}
        self.denied(event, [COMMIT_URL], 502)

    def test_truncated_import_cannot_hide_a_changed_or_removed_suffix(self):
        for field, limit in (("title", 500), ("body", 4000)):
            with self.subTest(field=field):
                original = self.issue[field]
                self.issue[field] = "x" * limit + "old suffix"
                self.sync()
                captured = self.events["issue"]
                self.issue[field] = "x" * limit
                self.sync()
                self.assertEqual(activity_revision(captured), activity_revision(self.events["issue"]))
                self.denied(captured, [])
                self.issue[field] = original
        self.commit["commit"]["message"] = "Title\n" + "x" * 4000
        self.sync()
        self.denied(self.events["commit"], [])

    def test_missing_redirected_or_malformed_responses_fail_without_retry(self):
        for status in (301, 403, 404, 429, 500):
            self.failure = httpx.Response(status, headers={"Location": "https://other.invalid"})
            self.denied(self.events["issue"], [ISSUE_URL], 502)
        for body in (b"{", b"[]", b"null", b" " * 8_000_001):
            self.failure = httpx.Response(200, content=body)
            self.denied(self.events["commit"], [COMMIT_URL], 502)
