"""Exercise Studio activity and task creation with an in-process tracker and project."""

import json
import os
import sqlite3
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
            if name not in self.tasks:
                raise HTTPException(404, "No such task")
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

    def draft(self, **changes):
        return {
            "key": str(uuid4()), "request": "Keep the owner's edited pagination example.",
            "source": self.original["id"], "sourceRevision": self.original["sourceRevision"], **changes,
        }

    def test_resync_requires_the_confirmed_revision_and_preserves_existing_tasks(self):
        original = self.original
        self.assertEqual(self.sync(), original)
        self.assertRegex(original["sourceRevision"], r"^[0-9a-f]{64}$")
        self.assertIs(original["sourceEnabled"], True)
        draft = self.draft()
        request = draft["request"]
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
        self.assertEqual(task["originRevision"], original["sourceRevision"])
        self.assertEqual(created["metadata"]["annotations"], {
            "hybridteam.local/source": original["id"], "hybridteam.local/connection": self.connection["id"],
            "hybridteam.local/source-revision": original["sourceRevision"],
        })
        self.assertNotEqual(changed["sourceRevision"], original["sourceRevision"])
        pending = self.draft()
        with patch.object(Rancher, "create", side_effect=AssertionError("Stale request submitted")):
            self.assertIn("source changed", self.post("tasks", pending, 409)["detail"])
        pending["sourceRevision"] = changed["sourceRevision"]
        confirmed = self.post("tasks", pending, 201)
        self.assertEqual(confirmed["spec"]["request"], request)
        self.assertEqual(confirmed["metadata"]["annotations"]["hybridteam.local/source-revision"],
                         changed["sourceRevision"])
        self.assertEqual(self.post("tasks", pending, 201), confirmed)
        detail = self.client.get("/api/tasks/" + created["metadata"]["name"]).json()
        trace = detail.pop("provenance")
        self.assertEqual(detail, created)
        self.assertEqual((trace["state"], trace["binding"]), ("changed", "studio"))
        self.assertEqual(trace["source"]["title"], original["title"])
        self.assertEqual(trace["source"]["revision"], original["sourceRevision"])
        self.assertEqual(len(self.tasks), 2)

    def test_the_same_timestamp_or_missing_date_cannot_hide_a_content_change(self):
        self.fields["description"] = "Add an example with a blank cursor."
        same_time = self.sync()
        self.assertEqual(same_time["recorded"], self.original["recorded"])
        self.assertNotEqual(same_time["sourceRevision"], self.original["sourceRevision"])
        self.post("tasks", self.draft(), 409)
        self.fields["updated"] = ""
        first = self.sync()
        self.fields["summary"] = "Document the next cursor"
        second = self.sync()
        self.assertEqual((first["recorded"], second["recorded"]), ("", ""))
        self.assertNotEqual(first["sourceRevision"], second["sourceRevision"])
        self.post("tasks", self.draft(sourceRevision=first["sourceRevision"]), 409)
        self.assertFalse(self.tasks)

    def test_pause_blocks_new_starts_but_preserves_history_and_exact_retries(self):
        draft = self.draft()
        created = self.post("tasks", draft, 201)
        paused = self.post(self.path + "/state", {"enabled": False, "revision": self.connection["revision"]})
        self.post(self.path + "/sync", {}, 409)
        self.post("activity/resolve", {"reference": "ENG-7"}, 404)
        pending = self.draft()
        with patch.object(Rancher, "create", side_effect=AssertionError("Paused source submitted")):
            self.assertIn("paused", self.post("tasks", pending, 409)["detail"])
            self.assertEqual(self.post("tasks", draft, 201), created)
            self.post("tasks", {**draft, "request": "Other text"}, 409)
        self.tracker.assert_called_once()
        current, = self.client.get("/api/activity", params={"item": draft["source"]}).json()
        self.assertEqual(current.pop("tasks"), [{"name": created["metadata"]["name"], "current": True,
                                               "phase": "Processing", "binding": "studio"}])
        self.assertEqual(current, {**self.original, "sourceEnabled": False})
        detail = self.client.get("/api/tasks/" + created["metadata"]["name"]).json()
        trace = detail.pop("provenance")
        self.assertEqual(detail, created)
        self.assertEqual((trace["enabled"], trace["binding"]), (False, "studio"))
        self.post(self.path + "/state", {"enabled": True, "revision": paused["revision"]})
        self.post("tasks", pending, 201)
        self.assertEqual(len(self.tasks), 2)

    def test_missing_or_invalid_revisions_cannot_start_a_new_linked_task(self):
        self.post("tasks", self.draft(sourceRevision=None), 409)
        self.post("tasks", self.draft(sourceRevision="a" * 64), 409)
        self.post("tasks", self.draft(sourceRevision="bad"), 422)
        self.post("tasks", self.draft(source=None), 422)
        self.post("tasks", self.draft(source="c" * 32), 404)
        self.post("tasks", self.draft(request=" \n\t "), 422)
        self.assertFalse(self.tasks)

    def test_preserve_indentation_and_newlines_on_creation_and_retry(self):
        draft = self.draft(request="    use_cursor()\n    # keep indentation\n")
        task = self.post("tasks", draft, 201)
        self.assertEqual(task["spec"]["request"], draft["request"])
        self.assertEqual(self.post("tasks", draft, 201), task)
        self.post("tasks", {**draft, "request": draft["request"].strip()}, 409)

    def test_read_denial_cannot_return_an_existing_record_or_submit_stale_input(self):
        draft = self.draft()
        self.post("tasks", draft, 201)
        self.fields["description"] = "Updated."
        self.sync()
        with patch.object(Rancher, "task", side_effect=HTTPException(403, "No access")), \
                patch.object(Rancher, "create", side_effect=AssertionError("Stale request submitted")):
            self.assertIn("source changed", self.post("tasks", draft, 409)["detail"])

    def test_retry_cannot_drop_replace_or_revise_origin_or_change_owner(self):
        draft = self.draft()
        task = self.post("tasks", draft, 201)
        self.post("tasks", {**draft, "request": "Other wording"}, 409)
        self.post("tasks", {**draft, "sourceRevision": None}, 409)
        self.post("tasks", {**draft, "source": None, "sourceRevision": None}, 409)
        self.fields.update(description="Explain a changed cursor.")
        updated = self.sync()
        self.post("tasks", {**draft, "sourceRevision": updated["sourceRevision"]}, 409)
        self.tasks[task["metadata"]["name"]]["spec"]["requestedBy"] = "other-owner"
        self.post("tasks", draft, 409)
        self.assertEqual(len(self.tasks), 1)

    def test_old_task_without_revision_can_be_read_and_replayed_but_never_backfilled(self):
        draft = self.draft()
        record = self.post("tasks", draft, 201)
        prior = self.tasks[record["metadata"]["name"]]
        prior["metadata"]["annotations"].pop("hybridteam.local/source-revision")
        old = {k: v for k, v in draft.items() if k != "sourceRevision"}
        self.assertEqual(self.post("tasks", old, 201), prior)
        self.assertEqual(self.post("tasks", {**old, "request": " " + old["request"] + "\n"}, 201), prior)
        self.post("tasks", draft, 409)
        self.post("tasks", {**old, "key": str(uuid4())}, 409)
        task, = self.client.get("/api/tasks").json()
        self.assertEqual(task["origin"], self.original["id"])
        self.assertIsNone(task["originRevision"])
        detail = self.client.get("/api/tasks/" + task["name"]).json()
        self.assertEqual(detail.pop("provenance"), {"state": "unverified"})
        self.assertEqual(detail, prior)

    def test_snapshot_write_failure_preserves_creation_and_never_backfills_on_retry(self):
        draft = self.draft()
        with (
            patch("hybridteam_workspace.app.record_source", side_effect=sqlite3.OperationalError),
            self.assertLogs("hybridteam_workspace.app", level="WARNING"),
        ):
            created = self.post("tasks", draft, 201)
        self.assertEqual(self.post("tasks", draft, 201), created)
        path = "/api/tasks/" + created["metadata"]["name"]
        self.assertEqual(self.client.get(path).json()["provenance"]["binding"], "annotations")
        with patch.object(Rancher, "permitted", return_value=False):
            self.assertNotIn("provenance", self.client.get(path).json())
        self.assertEqual(len(self.tasks), 1)

    def test_local_update_during_catalog_check_is_rechecked_before_submit(self):
        check = Sources.require_revision

        def update(provider, *args):
            check(provider, *args)
            with patch.object(Sources, "require_revision", check):
                self.fields["description"] = "A concurrent edit."
                self.sync()

        with patch.object(Sources, "require_revision", update):
            self.post("tasks", self.draft(), 409)
        self.assertFalse(self.tasks)

    def test_pause_during_catalog_check_is_rechecked_before_submit(self):
        def pause(*args):
            self.post(self.path + "/state", {"enabled": False, "revision": self.connection["revision"]})

        with patch.object(Sources, "require_revision", pause):
            self.assertIn("paused", self.post("tasks", self.draft(), 409)["detail"])
        self.assertFalse(self.tasks)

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
