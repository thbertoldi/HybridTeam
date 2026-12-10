"""Transitions specific to a delegated schedule and evidence imported from another system."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException

from hybridteam_workspace.automation import Scheduler
from hybridteam_workspace.sources import Sources, identifiers
from hybridteam_workspace.store import Store

RUN = "ht-" + "a" * 22
DATE = "2026-12-09T18:00:00Z"


class Providers(unittest.TestCase):
    def test_jira_project_and_rich_description(self):
        def serve(request):
            self.assertEqual(request.method, "GET")
            self.assertEqual(request.url.host, "example.atlassian.net")
            self.assertEqual(request.url.path, "/rest/api/3/search/jql")
            self.assertIn('project = "ENG"', request.url.params["jql"])
            fields = {
                "summary": "Check the handoff",
                "description": {
                    "type": "doc",
                    "content": [
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": "Review the evidence."}],
                        },
                        {
                            "type": "paragraph",
                            "content": [{"type": "text", "text": "HybridTeam-Run: " + RUN}],
                        },
                    ],
                },
                "updated": DATE,
            }
            return httpx.Response(200, json={"issues": [{"key": "ENG-2", "fields": fields}]})

        provider = Sources(
            [{"id": "jira", "name": "Jira Cloud", "kind": "jira", "tenantProject": True}],
            httpx.MockTransport(serve),
        )
        records = provider.read({"site": "jira", "project": "example/ENG", "ref": ""})
        self.assertEqual(records[0]["references"], [RUN])
        self.assertEqual(records[0]["url"], "https://example.atlassian.net/browse/ENG-2")
        with self.assertRaises(HTTPException):
            provider.validate("jira", "arbitrary.example/ENG", "")

    def test_forge_activities_and_project_filtering(self):
        for forge in ("github", "gitlab"):
            with self.subTest(forge=forge):

                def serve(request):
                    self.assertEqual(request.method, "GET")
                    path = request.url.path
                    if path.endswith("/commits"):
                        if forge == "gitlab":
                            self.assertIn("/api/v4/projects/group/project/repository/commits", path)
                            data = [
                                {
                                    "id": "c",
                                    "title": "Fix docs",
                                    "message": "Fix docs",
                                    "committed_date": DATE,
                                    "web_url": "https://example.test/c",
                                }
                            ]
                        else:
                            data = [
                                {
                                    "sha": "c",
                                    "commit": {"message": "Fix docs", "committer": {"date": DATE}},
                                    "html_url": "https://example.test/c",
                                }
                            ]
                    elif forge == "github":
                        data = [
                            {
                                "number": 2,
                                "title": "Review",
                                "body": "HybridTeam-Run: " + RUN,
                                "updated_at": DATE,
                                "html_url": "https://example.test/pr",
                                "pull_request": {},
                            }
                        ]
                    else:
                        data = [
                            {
                                "iid": 2,
                                "title": "Review",
                                "description": "HybridTeam-Run: " + RUN,
                                "updated_at": DATE,
                                "web_url": "https://example.test/mr",
                            }
                        ]
                    return httpx.Response(200, json=data)

                provider = Sources(
                    [
                        {
                            "id": "forge",
                            "name": forge,
                            "kind": forge,
                            "base": "https://example.test" + ("/api/v4" if forge == "gitlab" else ""),
                        }
                    ],
                    httpx.MockTransport(serve),
                )
                records = provider.read({"site": "forge", "project": "group/project", "ref": "main"})
                self.assertEqual(records[0]["references"], [])
                self.assertEqual(records[-1]["references"], [RUN])
                self.assertIn(records[-1]["kind"], ("pull request", "merge request"))

    def test_only_explicit_receipts_match(self):
        self.assertEqual(identifiers("Co-authored example from bot\n" + RUN), [])
        self.assertEqual(identifiers("HybridTeam-Run: " + RUN + "\nHybridTeam-Run: " + RUN), [RUN])

    def test_private_site_needs_allowlisted_project(self):
        provider = Sources(
            [
                {
                    "id": "private",
                    "name": "Private",
                    "kind": "gitlab",
                    "tokenEnv": "SAMPLE_TOKEN",
                    "projects": {"team/a": {}},
                }
            ]
        )
        with self.assertRaises(HTTPException):
            provider.validate("private", "team/b", "main")


class Schedule(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Store(self.folder.name, Fernet.generate_key(), "lab/project")
        self.rancher = Mock()
        self.rancher.who.return_value = "owner"
        self.runner = Scheduler(self.store, self.rancher, Mock())
        self.saved = {"fingerprint": "original"}
        with self.store.db(write=True) as db:
            db.execute(
                """INSERT INTO automations(id,name,owner,kind,target,minutes,snapshot,enabled,next_due,credential,expires)
                        VALUES('a','repeat','owner','repeat','source',1,?,1,9999999999,?,9999999999)""",
                (json.dumps(self.saved), self.store.encrypt("delegated")),
            )
            self.tick_id = self.runner.queue(db, "a", 12345, "timer")
            db.execute(
                "UPDATE occurrences SET task=? WHERE id=?", ("scheduled-" + self.tick_id, self.tick_id)
            )

    def test_changed_plan_waits_for_review_and_does_not_dispatch(self):
        self.rancher.task.return_value = {
            "metadata": {
                "uid": "uid",
                "generation": 2,
                "annotations": {"hybridteam.local/occurrence": self.tick_id},
            },
            "spec": {"requestedBy": "owner"},
            "status": {
                "observedGeneration": 2,
                "phase": "Planned",
                "plan": {"ready": True, "fingerprint": "changed"},
            },
        }
        self.runner.step()
        self.rancher.patch.assert_not_called()
        tick = self.store.one("SELECT * FROM occurrences WHERE id=?", (self.tick_id,))
        self.assertEqual(tick["state"], "Needs review")

    def test_revoked_identity_stops_and_drops_the_key(self):
        self.rancher.who.side_effect = HTTPException(403, "Access revoked.")
        self.runner.step()
        self.assertEqual(self.runner.rule("a", "owner")["enabled"], 0)
        self.assertIsNone(self.runner.rule("a", "owner")["credential"])
        self.rancher.patch.assert_not_called()
        self.assertEqual(self.store.one("SELECT state FROM occurrences")["state"], "Needs authorization")

    def test_restart_concurrent_ticks_and_project_scope(self):
        with self.store.db(write=True) as db:
            self.assertEqual(self.runner.queue(db, "a", 12400, "timer"), self.tick_id)
        with self.assertRaises(ValueError):
            Store(self.folder.name, Fernet.generate_key(), "another/project")
        self.assertEqual(len(self.store.rows("SELECT * FROM occurrences")), 1)
        self.assertNotIn(b"delegated", Path(self.store.path).read_bytes())


if __name__ == "__main__":
    unittest.main()
