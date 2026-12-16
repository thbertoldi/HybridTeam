"""Exercise Studio activity and task creation with an in-process tracker and project."""

import json
import os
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

from hybridteam_workspace.app import create_app
from hybridteam_workspace.rancher import Rancher
from hybridteam_workspace.sources import Sources


class TaskInputs(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Network forbidden")))
        folder = self.enterContext(tempfile.TemporaryDirectory())
        sites = [{"id": "tracker", "name": "Tracker", "kind": "jira",
                  "base": "https://tracker.invalid", "projects": {"ENG": {}}}]
        config = Path(folder, "sites.json")
        config.write_text(json.dumps({"sites": sites}))
        env = {
            "KUBECONFIG": os.devnull, "HT_CLUSTER": "trial", "HT_NAMESPACE": "engineering",
            "HT_ORIGIN": "http://testserver", "HT_RANCHER_API": "https://project.invalid",
            "HT_DATA": folder, "HT_STATIC": folder, "HT_SOURCES": str(config),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
        }
        self.enterContext(patch.dict(os.environ, env, clear=True))
        self.source = {
            "metadata": {"name": "tracker-items", "namespace": "engineering", "uid": "fixture", "generation": 1},
            "spec": {"category": "Integration", "enabled": True, "version": "1.0", "reviewRequired": True,
                     "displayName": "Tracker issues",
                     "settings": {"purpose": "activity", "site": "tracker", "project": "ENG", "ref": ""}},
            "status": {"decision": "Approved", "observedGeneration": 1, "approvedBy": "synthetic-reviewer"},
        }
        self.tasks = {}
        self.fields = {"summary": "Document pagination", "description": "Show the next page.",
                       "updated": "2026-01-01T00:00:00Z"}
        self.tracker = Mock(side_effect=self.read_issue)
        provider = Sources(sites, httpx.MockTransport(self.tracker))
        self.enterContext(patch("hybridteam_workspace.app.Sources", return_value=provider))
        self.enterContext(patch("hybridteam_workspace.sources.component_guard", return_value=True))
        self.enterContext(patch("hybridteam_workspace.app.Scheduler.serve"))
        self.enterContext(patch.multiple(
            Rancher, login=Mock(return_value="fixture"), who=Mock(return_value="owner"),
            permitted=Mock(return_value=True), call=Mock(side_effect=self.project_api),
        ))
        self.client = self.enterContext(TestClient(
            create_app(), headers={"Origin": env["HT_ORIGIN"], "X-HybridTeam-Workspace": "1"}
        ))
        self.post("login", {"username": "fixture", "password": "fixture"})
        option, = self.client.get("/api/connections").json()["integrations"]
        option["name"] = option.pop("displayName")
        self.connection = self.post("connections", option, 201)
        self.path = "connections/" + self.connection["id"]
        self.original = self.sync()

    def read_issue(self, request):
        self.assertEqual((request.method, request.url.host, request.url.path),
                         ("GET", "tracker.invalid", "/rest/api/3/search/jql"))
        self.assertIn('project = "ENG"', request.url.params["jql"])
        return httpx.Response(200, json={"issues": [{"key": "ENG-7", "fields": self.fields}]})

    def project_api(self, method, path, token, data=None):
        """Retain submitted resources and simulate name conflicts for Rancher.create."""
        name = path.rsplit("/", 1)[-1]
        if method == "GET":
            if name == "catalogentries":
                return {"items": [self.source]}
            if name == "tracker-items":
                return self.source
            if name == "engineeringtasks":
                return {"items": list(self.tasks.values())}
            return deepcopy(self.tasks[name])
        self.assertEqual((method, name), ("POST", "engineeringtasks"))
        key = data["metadata"]["name"]
        if key in self.tasks:
            raise HTTPException(409, "Already exists")
        task = deepcopy(data)
        task["metadata"].update(uid="task-" + key, resourceVersion="1", generation=1,
                                creationTimestamp="2026-01-01T12:00:00Z")
        self.tasks[key] = task
        return deepcopy(task)

    def post(self, path, body, expected=200):
        response = self.client.post("/api/" + path, json=body)
        self.assertEqual(response.status_code, expected, response.text)
        return response.json()

    def sync(self):
        self.assertEqual(self.post(self.path + "/sync", {}), {"read": 1})
        item, = self.client.get("/api/activity").json()
        return item

    def test_resync_replaces_activity_without_rewriting_the_linked_task(self):
        original = self.original
        self.assertEqual(self.sync(), original)
        request = original["title"] + "\n\n" + original["body"]
        draft = {"key": str(uuid4()), "request": request, "source": original["id"]}
        created = self.post("tasks", draft, 201)
        self.fields.update(summary="Document the last page", description="Explain an empty cursor.",
                           updated="2026-01-02T00:00:00Z")
        changed = self.sync()
        self.assertEqual(changed["id"], original["id"])
        self.assertEqual(changed["title"], self.fields["summary"])
        self.assertEqual(changed["body"], self.fields["description"])
        self.assertNotEqual(changed["recorded"], original["recorded"])
        found, = self.post("activity/resolve", {"reference": "ENG-7"})
        self.assertEqual((found["id"], found["title"]), (original["id"], changed["title"]))
        self.assertEqual(self.post("tasks", draft, 201), created)
        task, = self.client.get("/api/tasks").json()
        self.assertEqual((task["origin"], task["request"]), (changed["id"], request))
        self.assertEqual(created["metadata"]["annotations"], {
            "hybridteam.local/source": original["id"], "hybridteam.local/connection": self.connection["id"],
        })
        # A second owner-edited draft can still refer to the old text after sync.
        stale = self.post("tasks", {**draft, "key": str(uuid4())}, 201)
        self.assertNotEqual(stale["metadata"]["uid"], created["metadata"]["uid"])
        self.assertEqual(stale["spec"]["request"], request)
        self.assertEqual(stale["metadata"]["annotations"]["hybridteam.local/source"], changed["id"])

    def test_pause_blocks_new_reads_and_linked_starts_but_keeps_imports(self):
        draft = {"key": str(uuid4()), "request": "Explain pagination.", "source": self.original["id"]}
        task = self.post("tasks", draft, 201)
        self.post(self.path + "/state", {"enabled": False, "revision": self.connection["revision"]})
        self.post(self.path + "/sync", {}, 409)
        self.post("activity/resolve", {"reference": "ENG-7"}, 404)
        self.post("tasks", {**draft, "key": str(uuid4())}, 409)
        self.tracker.assert_called_once()
        self.assertEqual(self.client.get("/api/activity", params={"item": draft["source"]}).json(), [self.original])
        self.assertEqual(self.client.get("/api/tasks/" + task["metadata"]["name"]).json(), task)

    def test_a_later_run_reference_does_not_attach_a_source_to_an_existing_task(self):
        draft = {"key": str(uuid4()), "request": "Explain pagination."}
        meta = self.post("tasks", draft, 201)["metadata"]
        self.post("tasks", {**draft, "source": self.original["id"]}, 409)
        error = self.post("tasks/" + meta["name"] + "/actions", {
            "uid": meta["uid"], "revision": meta["resourceVersion"], "action": "reply",
            "answer": "Show the last page.", "source": self.original["id"],
        }, 422)
        self.assertEqual(error["detail"][0]["loc"], ["body", "source"])
        self.assertEqual(self.tasks[meta["name"]]["metadata"]["annotations"], {})
        run = "ht-" + "a" * 22
        self.tasks[meta["name"]]["status"] = {
            "executionId": run, "run": {"taskId": "fixture-substrate", "agent": "fixture-runtime"},
            "phase": "Succeeded", "observedGeneration": 1,
        }
        self.fields["description"] += "\nHybridTeam-Run: " + run
        ref, = self.sync()["refs"]
        self.assertEqual((ref["id"], ref["task"]), (run, meta["name"]))
        task, = self.client.get("/api/tasks").json()
        self.assertIsNone(task["origin"])
        self.fields["description"] = "Show the last page."
        self.assertEqual(self.sync()["refs"], [])
