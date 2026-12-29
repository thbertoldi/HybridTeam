"""Task queue and read-only Case preview checks."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace.app import create_app
from hybridteam_workspace.rancher import task_summary


def summary(phase, generation=2, **fields):
    return task_summary({
        "metadata": {"generation": generation, "name": "example", "uid": "uid", "creationTimestamp": "now"},
        "spec": {"request": "Sketch a migration", "requestedBy": "developer"},
        "status": {"observedGeneration": 2, "phase": phase, **fields},
    })


class QueueTests(unittest.TestCase):
    def test_hints_are_derived_from_current_plan_and_terminal_receipt(self):
        self.assertTrue(summary("Planned", plan={"ready": True})["planReady"])
        self.assertFalse(summary("Planned", plan={"ready": "true"})["planReady"])
        self.assertFalse(summary("Blocked", plan={"ready": True})["planReady"])
        self.assertFalse(summary("Failed", run={})["hasRun"])
        self.assertFalse(summary("Running", run={"agent": "executor"})["hasRun"])
        for phase in ("Failed", "Succeeded"):
            value = summary(phase, run={"result": "private"}, evaluation={"verdict": "needs-work"})
            self.assertTrue(value["hasRun"])
            self.assertEqual(value["accepted"], "needs-work")
            self.assertNotIn("private", str(value))

    def test_pending_generation_does_not_prompt_a_decision(self):
        for generation, observed in ((3, 2), (None, None), (0, 0), (1, True)):
            value = summary("Succeeded", generation, observedGeneration=observed,
                            run={"agent": "executor"}, evaluation={"verdict": "accepted"})
            self.assertEqual(value["phase"], "Processing")
            self.assertIsNone(value["accepted"])
            self.assertFalse(value["hasRun"])
            self.assertFalse(summary("Planned", generation, observedGeneration=observed,
                                     plan={"ready": True})["planReady"])


class ProjectTaskViews(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        sources = folder / "sources.json"
        sources.write_text('{"sites":[]}')
        self.enterContext(patch.dict(os.environ, {
            "HT_CLUSTER": "local", "HT_NAMESPACE": "engineering", "HT_ORIGIN": "http://testserver",
            "HT_RANCHER_API": "https://rancher.example.test", "HT_DATA": str(folder),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(), "HT_SOURCES": str(sources),
            "HT_STATIC": str(folder),
        }))
        rancher = self.enterContext(patch("hybridteam_workspace.app.Rancher")).return_value
        rancher.login.return_value = "fixture"
        rancher.who.return_value = "developer"
        rancher.manages_sources.return_value = False
        self.enterContext(patch("hybridteam_workspace.app.Scheduler.serve"))
        client = self.enterContext(TestClient(create_app()))
        self.assertEqual(client.get("/api/session").status_code, 401)
        self.grants = set()
        rancher.permitted.side_effect = lambda token, verb, kind: (
            token == "fixture" and (kind == "catalogentries" or verb in self.grants)
        )
        login = client.post("/api/login", json={"username": "user", "password": "test"},
                            headers={"Origin": "http://testserver", "X-HybridTeam-Workspace": "1"})
        self.assertEqual(login.status_code, 200)
        self.rancher, self.client = rancher, client
        self.client.headers.update({"Origin": "http://testserver", "X-HybridTeam-Workspace": "1"})

    def test_edit_hint_requires_read_and_patch_independently_of_creation(self):
        for grants in (set(), {"list", "get", "create"}, {"list", "patch"}, {"list", "get", "patch"}):
            self.grants = grants
            session = self.client.get("/api/session").json()
            self.assertEqual(session["editTasks"], {"list", "get", "patch"} <= grants)
            self.assertEqual(session["author"], "create" in grants)
            self.assertEqual(session["proposeCases"], "list" in grants)
        self.rancher.patch.assert_not_called()

    def preview(self, **changes):
        body = {"uid": "abc", "revision": "123", "optIn": True, "name": "count-rule", "version": "1.0.0",
                    "lesson": "Accept zero.", "applicability": "A count.", "counterexample": "A duration."}
        return self.client.post("/api/tasks/one/case-draft", json={**body, **changes})

    def test_preview_checks_current_rights_and_version_before_using_project_evidence(self):
        self.rancher.require.side_effect = [None, HTTPException(403, "Denied")]
        self.assertEqual(self.preview().status_code, 403)
        self.assertEqual([call.args for call in self.rancher.require.call_args_list], [
            ("fixture", "list", "engineeringtasks"), ("fixture", "create", "catalogentries"),
        ])
        self.rancher.task.assert_not_called()
        self.rancher.require.side_effect = None
        source = {"metadata": {"namespace": "engineering", "name": "one", "uid": "abc", "resourceVersion": "123"}}
        self.rancher.task.return_value = source
        with patch("hybridteam_workspace.app.draft_case", return_value={"spec": {"category": "Case"}}) as build:
            self.assertEqual(self.preview(uid="replaced").status_code, 409)
            self.assertEqual(self.preview(revision="122").status_code, 409)
            self.assertEqual(self.preview(status={"decision": "Approved"}).status_code, 422)
            self.assertEqual(self.preview(optIn="yes").status_code, 422)
            build.assert_not_called()
            reply = self.preview()
            self.assertEqual(reply.status_code, 200)
            self.assertEqual(reply.headers["Cache-Control"], "no-store")
            self.assertNotIn("status", reply.json())
            self.assertEqual(build.call_args.args, (source,))
            self.assertTrue(build.call_args.kwargs["opt_in"])
        self.rancher.task.assert_called_with("fixture", "one")
        self.rancher.patch.assert_not_called()
        self.rancher.create.assert_not_called()
        self.rancher.call.assert_not_called()

    def test_case_scope_stays_offline_and_rejects_overbroad_or_sensitive_rules(self):
        self.rancher.task.return_value = {
            "metadata": {"namespace": "engineering", "name": "one", "uid": "abc", "resourceVersion": "123"}
        }
        rule = {"scopeRequiredTerms": "retry count, Python", "scopeExcludedTerms": "duration, fraction"}
        revision = {"componentRevisionDigest": "a" * 64}
        with patch("hybridteam_workspace.app.draft_case", return_value={"spec": {"settings": dict(revision)}}):
            self.assertEqual(self.preview(**rule).json()["spec"]["settings"], {**revision, **rule})
            self.assertEqual(self.preview(scopeRequiredTerms="review").status_code, 422)
            self.assertEqual(self.preview(**{**rule, "scopeExcludedTerms": "password"}).status_code, 422)
        self.rancher.create.assert_not_called()
        self.rancher.patch.assert_not_called()

    def test_preview_rejects_missing_opt_in_and_incomplete_evidence(self):
        self.rancher.task.return_value = {
            "apiVersion": "hybridteam.local/v1alpha1", "kind": "EngineeringTask",
            "metadata": {"namespace": "engineering", "name": "one", "uid": "abc", "resourceVersion": "123"},
            "spec": {"request": "private message"},
        }
        self.assertIn("opt-in", self.preview(optIn=False).json()["detail"])
        response = self.preview()
        self.assertEqual(response.status_code, 422)
        self.assertNotIn("private", response.text)
        self.client.cookies.clear()
        self.assertEqual(self.preview().status_code, 401)
