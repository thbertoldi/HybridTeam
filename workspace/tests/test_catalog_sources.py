"""A reviewed Jira source through the Studio API and a loopback HTTP provider."""

import json
import os
import tempfile
import threading
import unittest
from copy import deepcopy
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

import httpx
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient

from hybridteam_workspace.app import create_app
from hybridteam_workspace.automation import Scheduler
from hybridteam_workspace.sources import Sources
from hybridteam_workspace.store import Store


class CatalogActivity(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.requests = []
        self.after_read = lambda: None

        test = self

        class Jira(BaseHTTPRequestHandler):
            def do_GET(self):
                test.requests.append((self.path, self.headers.get("Authorization")))
                test.after_read()
                body = json.dumps(
                    {
                        "issues": [
                            {
                                "key": "ENG-17",
                                "fields": {
                                    "summary": "Document cursor pagination",
                                    "updated": "2026-12-10T10:11:00Z",
                                    "description": {
                                        "type": "doc",
                                        "content": [
                                            {
                                                "type": "paragraph",
                                                "content": [
                                                    {
                                                        "type": "text",
                                                        "text": "Describe the empty last page.",
                                                    }
                                                ],
                                            }
                                        ],
                                    },
                                },
                            }
                        ]
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Jira)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        config = Path(folder.name) / "sources.json"
        sites = [
            {
                "id": "work",
                "kind": "jira",
                "name": "Engineering Jira",
                "base": f"http://127.0.0.1:{server.server_port}",
                "projects": {"ENG": {}},
                "tokenEnv": "FIXTURE_JIRA_KEY",
                "email": "reader@example.invalid",
            }
        ]
        config.write_text(json.dumps({"sites": sites}))
        workspace_key = Fernet.generate_key().decode()
        env = {
            "HT_CLUSTER": "cluster",
            "HT_NAMESPACE": "engineering",
            "HT_ORIGIN": "http://testserver",
            "HT_RANCHER_API": "https://fixture.invalid",
            "HT_DATA": folder.name,
            "HT_WORKSPACE_KEY": workspace_key,
            "HT_SOURCES": str(config),
            "HT_STATIC": folder.name,
            "FIXTURE_JIRA_KEY": "fixture-only",
        }
        self.enterContext(patch.dict(os.environ, env))
        self.entry = {
            "metadata": {
                "name": "work-items",
                "namespace": "engineering",
                "uid": "fixture-uid",
                "resourceVersion": "100",
                "generation": 1,
            },
            "spec": {
                "category": "Integration",
                "enabled": True,
                "reviewRequired": True,
                "version": "1.0",
                "reference": "hybridteam://sources/work-items/1.0",
                "displayName": "Team work items",
                "settings": {"purpose": "activity", "site": "work", "project": "ENG", "ref": ""},
            },
            "status": {
                "observedGeneration": 1,
                "approvedBy": "fixture-reviewer",
                "decision": "Approved",
            },
        }
        self.allow = True
        self.enterContext(
            patch("hybridteam_workspace.sources.component_guard", side_effect=lambda *_: self.allow)
        )
        self.rancher = Mock(namespace="engineering", project="/k8s/project", apis="/k8s/apis")
        self.rancher.login.return_value = "fixture-rancher"
        self.rancher.who.return_value = "person"
        self.rancher.items.side_effect = lambda token, kind: (
            [deepcopy(self.entry)] if kind == "catalogentries" else []
        )
        self.rancher.call.side_effect = lambda *_: deepcopy(self.entry)
        self.rancher.delegate.return_value = ("fixture-id", "fixture-delegated", 3999999999)
        self.enterContext(patch("hybridteam_workspace.app.Rancher", return_value=self.rancher))
        self.provider = Sources(sites, httpx.HTTPTransport())
        self.enterContext(patch("hybridteam_workspace.app.Sources", return_value=self.provider))
        self.enterContext(patch("hybridteam_workspace.app.Scheduler.serve"))
        self.client = self.enterContext(
            TestClient(create_app(), headers={"Origin": env["HT_ORIGIN"], "X-HybridTeam-Workspace": "1"})
        )
        self.assertEqual(
            self.post("login", {"username": "fixture", "password": "fixture"}).status_code, 200
        )
        self.store = Store(folder.name, workspace_key, env["HT_RANCHER_API"] + "/cluster/engineering")

    def post(self, path, payload):
        return self.client.post("/api/" + path, json=payload)

    def options(self):
        return self.client.get("/api/connections").json()["integrations"]

    def connect(self):
        (option,) = self.options()
        payload = dict(option)
        payload["name"] = payload.pop("displayName")
        response = self.post("connections", payload)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def test_draft_by_key_checks_active_approval_and_preserves_source(self):
        connection = self.connect()
        self.post("connections/" + connection["id"] + "/sync", {})
        self.requests.clear()
        result = self.post("activity/resolve", {"reference": "eng-17"})
        self.assertEqual(result.status_code, 200, result.text)
        match, = result.json()
        self.assertEqual(match["source_key"], "ENG-17")
        self.assertNotIn("body", match)
        self.assertEqual(self.requests, [])
        self.rancher.create.assert_not_called()
        self.rancher.create.return_value = {"metadata": {"name": "draft"}}
        activity, = self.client.get("/api/activity?item=" + match["id"]).json()
        draft = {"source": match["id"], "sourceRevision": activity["sourceRevision"],
                 "request": "Check the final page.",
                 "key": "4438bc76-5966-4d5f-8342-a6bc537d7762"}
        self.assertEqual(self.post("tasks", draft).status_code, 201)
        self.assertEqual(self.rancher.create.call_args.args[-1], {
            "hybridteam.local/source": match["id"], "hybridteam.local/connection": connection["id"],
            "hybridteam.local/source-revision": activity["sourceRevision"],
        })
        self.rancher.task.side_effect = HTTPException(404, "Missing")
        self.entry["status"]["decision"] = "Rejected"
        self.assertEqual(self.post("tasks", draft).status_code, 409)
        self.post("connections/" + connection["id"] + "/state", {"enabled": False, "revision": 1})
        self.assertEqual(self.post("activity/resolve", {"reference": "ENG-17"}).status_code, 404)
        self.assertEqual(self.post("tasks", draft).status_code, 409)
        self.rancher.create.assert_called_once()
        self.assertEqual(self.requests, [])

    def test_plan_attributes_an_explicit_case_choice_to_the_displayed_revision(self):
        brief = {"outcome": "Validate a retry count", "context": "Python", "constraints": "No dependencies",
                 "acceptance": "Reject negative counts.\nAccept zero."}
        task = {
            "metadata": {"uid": "task-id", "generation": 2, "resourceVersion": "19"},
            "spec": {"requestedBy": "person"},
            "status": {"phase": "AwaitingConfirmation", "observedGeneration": 2,
                       "caseSuggestion": {"id": "f" * 64, "acceptance": "Accept zero."}},
        }
        self.rancher.task.return_value = task
        self.rancher.patch.return_value = task
        action = {"action": "plan", "uid": "task-id", "revision": "19", "brief": brief,
                  "requirements": {"source": "brief"}}
        endpoint = "tasks/retry/actions"
        self.assertEqual(self.post(endpoint, action).status_code, 200)
        self.assertNotIn("caseDecision", self.rancher.patch.call_args.args[-1])
        action["caseDecision"] = {"suggestionId": "b" * 64, "decision": "accepted"}
        self.assertEqual(self.post(endpoint, action).status_code, 409)
        self.rancher.patch.assert_called_once()
        action["caseDecision"]["suggestionId"] = "f" * 64
        for decision in ("accepted", "edited", "dismissed"):
            action["caseDecision"]["decision"] = decision
            self.assertEqual(self.post(endpoint, action).status_code, 200)
            patch = self.rancher.patch.call_args.args[-1]
            self.assertEqual(patch["caseDecision"], action["caseDecision"])
            self.assertEqual(patch["brief"], brief)
        action["caseDecision"].update(decision="edited", editedCheck="Check zero independently.")
        self.assertEqual(self.post(endpoint, action).status_code, 200)
        self.assertEqual(self.rancher.patch.call_args.args[-1]["caseDecision"], action["caseDecision"])
        self.assertEqual(self.rancher.patch.call_args.args[-1]["brief"], brief)
        excessive = {**action, "caseDecision": {**action["caseDecision"], "editedCheck": "X" * 3001}}
        self.assertEqual(self.post(endpoint, excessive).status_code, 422)
        task["status"]["phase"] = "Planned"
        task["spec"].update(brief=deepcopy(brief), caseDecision=action.pop("caseDecision"))
        brief["acceptance"] = "Only check negative counts."
        self.assertEqual(self.post(endpoint, action).status_code, 200)
        self.assertIsNone(self.rancher.patch.call_args.args[-1]["caseDecision"])

    def test_lookup_by_link_or_sha_reaches_older_imports_and_handles_ambiguity(self):
        c = self.connect()
        def insert(db, index, kind, key, link=""):
            db.execute("INSERT INTO activity VALUES(?,?,?,?,?,?,?,?,?)",
                       (f"{index:032x}", c["id"], kind, key, "Title", "Text", link, f"{index:04d}", "[]"))

        with self.store.db(write=True) as db:
            insert(db, 1, "pull request", "34", "https://github.com/team/lib/pull/34")
            insert(db, 2, "merge request", "19", "https://gitlab.com/g/p/-/merge_requests/19")
            insert(db, 3, "commit", "abcdef1" + "a" * 33)
            insert(db, 4, "commit", "abcdef1" + "b" * 33)
            for i in range(5, 260):
                insert(db, i, "issue", str(i))
        self.assertEqual(len(self.client.get("/api/activity").json()), 250)
        for ref, index in [("https://github.com/team/lib/pull/34/?tab=files#discussion", 1),
                           ("https://gitlab.com/g/p/-/merge_requests/19", 2), ("ABCDEF1A", 3)]:
            response = self.post("activity/resolve", {"reference": ref})
            match, = response.json()
            self.assertEqual(match["id"], f"{index:032x}")
            selected, = self.client.get("/api/activity?item=" + match["id"]).json()
            self.assertEqual(selected["id"], match["id"])
            self.assertRegex(selected["sourceRevision"], "^[a-f0-9]{64}$")
            self.assertIs(selected["sourceEnabled"], True)
        self.assertEqual(len(self.post("activity/resolve", {"reference": "abcdef1"}).json()), 2)
        self.assertEqual(self.post("activity/resolve", {"reference": "https://elsewhere.test/x"}).status_code, 404)
        for invalid in ["http://github.com/team/lib/pull/34", "https://token@github.com/a", "abcdef", "*"]:
            self.assertEqual(self.post("activity/resolve", {"reference": invalid}).status_code, 422)
        self.assertEqual(self.requests, [])
        self.rancher.create.assert_not_called()

    def test_connect_sync_revise_and_adopt(self):
        direct = {"name": "Remote", "site": "work", "project": "ENG", "ref": ""}
        self.assertEqual(self.post("connections", direct).status_code, 422)
        self.entry["status"]["decision"] = "Rejected"
        self.assertEqual(self.options(), [])
        self.entry["status"]["decision"] = "Approved"
        connection = self.connect()
        key, pin = connection["id"], connection["catalogRevision"]
        self.assertEqual(pin["uid"], self.entry["metadata"]["uid"])
        path = "connections/" + key + "/sync"
        self.assertEqual(self.post(path, {}).json(), {"read": 1})
        self.assertEqual(self.post(path, {}).json(), {"read": 1})
        target, auth = self.requests[0]
        self.assertEqual(urlsplit(target).path, "/rest/api/3/search/jql")
        self.assertIn('project = "ENG"', parse_qs(urlsplit(target).query)["jql"][0])
        self.assertTrue(auth.startswith("Basic "))
        self.assertNotIn("fixture-only", target)
        events = self.client.get("/api/activity").json()
        self.assertEqual(
            [(e["source_key"], e["body"]) for e in events], [("ENG-17", "Describe the empty last page.")]
        )

        self.entry["metadata"]["generation"] = 2
        self.assertEqual(self.post(path, {}).status_code, 409)
        self.entry["status"]["observedGeneration"] = 2
        self.assertEqual(self.post(path, {}).status_code, 409)
        self.assertEqual(len(self.requests), 2)
        (updated,) = self.options()
        body = {"catalogRevision": updated["catalogRevision"], "revision": connection["revision"]}
        self.assertEqual(self.post("connections/" + key + "/revision", body).status_code, 200)
        self.assertEqual(self.post("connections/" + key + "/revision", body).status_code, 409)
        self.assertEqual(self.post(path, {}).json(), {"read": 1})
        self.entry["metadata"]["uid"] = "recreated"
        self.assertEqual(self.post(path, {}).status_code, 409)

    def test_policy_loss_discards_in_flight_results(self):
        c = self.connect()
        self.after_read = lambda: setattr(self, "allow", False)
        self.assertEqual(self.post("connections/" + c["id"] + "/sync", {}).status_code, 409)
        self.assertEqual(len(self.requests), 1)
        self.assertEqual(self.client.get("/api/activity").json(), [])
        self.assertEqual(self.post("connections/" + c["id"] + "/sync", {}).status_code, 409)
        self.assertEqual(len(self.requests), 1)

    def test_scheduled_sync_rechecks_consent_and_destination_scope(self):
        c = self.connect()
        pin = c["catalogRevision"]
        for project in ("OTHER", "ENG/../../OTHER"):
            self.assertEqual(
                self.post(
                    "connections",
                    {
                        "name": project,
                        "site": "work",
                        "ref": "",
                        "project": project,
                        "catalogRevision": pin,
                    },
                ).status_code,
                422,
            )
        rule = self.post(
            "automations", {"name": "Sync", "kind": "sync", "target": c["id"], "minutes": 1}
        ).json()
        state = self.post("automations/" + rule["id"] + "/state", {"revision": 1, "enabled": True})
        self.assertEqual(state.status_code, 200, state.text)
        self.post("automations/" + rule["id"] + "/run", {})
        self.entry["status"]["decision"] = "Rejected"
        scheduler = Scheduler(self.store, self.rancher, self.provider)
        scheduler.step()
        self.assertEqual(self.requests, [])
        self.assertEqual(self.store.one("SELECT state FROM occurrences")["state"], "Needs review")
        self.rancher.require_source_manager.assert_called_with("fixture-delegated")
