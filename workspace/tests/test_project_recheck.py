"""Check main through the project API using the exact delivery and synthetic transport."""

import json
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

if __package__:
    from . import test_project_bundle as fixture
else:
    import test_project_bundle as fixture

from fastapi import HTTPException
from lab.codex_review import catalog
from lab.followup_cluster import ClusterError

from lab import project_recheck, project_recheck_job, project_work

MAIN = "a" * 40


class RecheckAPI(unittest.TestCase):
    deliver = fixture.ProjectBundle.deliver

    def setUp(self):
        fixture.ProjectBundle.setUp(self)
        self.deliver()
        self.project.enabled = True
        self.project.check_destination = Mock()
        self.project.entries.update(catalog({"task": self.task}))
        self.url = f"/api/tasks/{self.name}/project-check"
        self.git = self.enterContext(patch.object(project_work.worker, "git", return_value=MAIN))
        self.run = self.enterContext(patch.object(project_recheck_job, "run", side_effect=self.observe))
        self.values = [True, True]

    def observe(self, cluster, request_id, prepared, verify, checkpoint):
        verify()
        checkpoint({"name": "private", "version": "main", "uid": "private-id"})
        verify()
        checkpoint({"name": "private", "version": "main", "uid": "private-id", "cleaned": True})
        return self.values

    def preview(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn("private", response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        return response.json()

    def authorize(self):
        info = self.preview()
        return {"confirm": True, "execution": info["execution"], "preview": info["preview"], "requestId": str(uuid4())}

    def test_tests_only_on_pinned_revision_and_replay_never_repeats_job(self):
        info = self.preview()
        self.assertEqual((info["baseCommit"], info["commit"]), (self.base, MAIN))
        self.assertEqual(info["files"], [fixture.COUNTS, fixture.RANK, fixture.HELPER])
        self.assertEqual((info["cluster"], info["namespace"]), ("offline", "test-only"))
        self.assertIsNone(info["latest"])
        self.run.assert_not_called()
        auth = self.authorize()
        newer = {**fixture.FILES, fixture.COUNTS: "count = 0\n"}
        self.blob.side_effect = lambda ref, path, **_: newer[path] if ref == MAIN else fixture.FILES[path]
        self.assertEqual(self.client.post(self.url, json=auth).status_code, 409)
        auth = self.authorize()
        with patch.object(project_recheck_job, "prepare", wraps=project_recheck_job.prepare) as prepare:
            response = self.client.post(self.url, json=auth)
        self.assertEqual(response.status_code, 200, response.text)
        prepare.assert_called_once_with(self.project.agent_cluster, newer, fixture.TEST, ["C1", None])
        out = response.json()
        self.assertEqual(out["latest"]["checks"], {"C1": True, "C2": None})
        self.assertIs(out["latest"]["suitePassed"], True)
        self.assertIs(out["latest"]["cleaned"], True)
        self.assertNotIn("private", response.text)
        self.assertNotEqual(auth["preview"], out["preview"])
        self.assertEqual(self.client.post(self.url, json=auth).json(), out)
        self.assertEqual(self.client.post(self.url, json={**auth, "requestId": str(uuid4())}).status_code, 409)
        self.assertEqual(self.client.post(self.url, json={**self.authorize(), "requestId": auth["requestId"]}).status_code, 409)
        self.run.assert_called_once()
        self.assertEqual(json.loads(self.db.execute("SELECT data FROM pilot_tasks").fetchone()[0]), self.task)
        self.assertEqual(self.db.execute("SELECT count(*) FROM pilot_runs").fetchone()[0], 1)
        self.assertIn(unittest.mock.call("merge-base", "--is-ancestor", self.base, MAIN), self.git.call_args_list)

    def test_regression_is_a_result_and_latest_is_identified_by_revision(self):
        self.values = [False, False]
        self.assertEqual(self.client.post(self.url, json=self.authorize()).status_code, 200)
        self.git.return_value = "b" * 40
        info = self.preview()
        self.assertNotEqual(info["latest"]["commit"], info["commit"])
        self.assertEqual(info["latest"]["checks"], {"C1": False, "C2": None})
        self.assertEqual(info["latest"]["state"], "completed")
        self.assertIs(info["latest"]["suitePassed"], False)
        self.values = [True, False]
        out = self.client.post(self.url, json=self.authorize()).json()["latest"]
        self.assertEqual(out["checks"], {"C1": True, "C2": None})
        self.assertIs(out["suitePassed"], False)
        self.assertEqual(out["commit"], "b" * 40)
        self.assertEqual(self.run.call_count, 2)

    def test_unapproved_or_stale_main_and_replaced_patch_never_dispatch(self):
        auth = self.authorize()
        for change, code in (({"confirm": False}, 422), ({"confirm": 1}, 422), ({"requestId": "bad"}, 422),
                             ({"execution": "other"}, 409), ({"files": []}, 422)):
            self.assertEqual(self.client.post(self.url, json={**auth, **change}).status_code, code)
        self.git.return_value = "b" * 40
        self.assertEqual(self.client.post(self.url, json=auth).status_code, 409)
        auth = self.authorize()
        (self.folder / "change.patch").write_text("private data")
        self.assertEqual(self.client.post(self.url, json=auth).status_code, 409)
        self.run.assert_not_called()

    def test_current_permission_session_catalog_and_cluster_are_required(self):
        auth = self.authorize()
        for obj, attr, value in ((self.project, "enabled", False), (self.project.agent_cluster, "allowed_dependencies", ()),
                                 (self.project, "entries", {}), (self.project, "permitted", Mock(return_value=False)),
                                 (self.project, "check_destination", Mock(side_effect=HTTPException(403))),
                                 (self.project, "check_scope", Mock(side_effect=HTTPException(403)))):
            with patch.object(obj, attr, value):
                self.assertEqual(self.client.post(self.url, json=auth).status_code, 403, attr)
        self.db.execute("DELETE FROM sessions")
        self.db.commit()
        self.assertEqual(self.client.post(self.url, json=auth).status_code, 403)
        self.run.assert_not_called()

    def test_job_failures_keep_the_last_cleanup_and_never_claim_a_pass(self):
        def interrupted(cluster, request_id, prepared, verify, checkpoint):
            checkpoint({"cleaned": False})
            raise ClusterError("private")
        self.run.side_effect = interrupted
        response = self.client.post(self.url, json=self.authorize())
        self.assertNotIn("private", response.text)
        item = response.json()["latest"]
        self.assertEqual((item["state"], item["failure"], item["cleaned"]), ("failed", "cluster", False))
        self.assertEqual(item["checks"], {})
        self.assertIsNone(item["suitePassed"])
        self.run.side_effect = self.observe
        self.values = [True]
        self.assertEqual(self.client.post(self.url, json=self.authorize()).json()["latest"]["state"], "failed")

    def test_restart_and_double_submission_preserve_the_unfinished_attempt(self):
        auth = self.authorize()
        body = project_recheck.Authorization(**auth)
        project_recheck._reserve(self.project, self.user, self.name, body)
        self.assertEqual(self.preview()["latest"]["state"], "running")
        self.assertEqual(self.client.post(self.url, json=self.authorize()).status_code, 409)
        self.assertEqual(self.client.post(self.url, json=auth).json()["latest"]["state"], "running")
        project_recheck.install(self.db)
        self.db.commit()
        self.assertEqual(self.client.post(self.url, json=auth).json()["latest"]["state"], "interrupted")
        self.run.assert_not_called()
        self.db.execute("UPDATE pilot_rechecks SET data=json_set(data,'$.suitePassed',1)")
        self.db.commit()
        self.assertEqual(self.client.get(self.url).status_code, 409)

    def test_access_checked_again_at_dispatch(self):
        def withdrawn(cluster, request_id, prepared, verify, checkpoint):
            self.project.check_destination.side_effect = [HTTPException(403), None]
            verify()
            self.fail("Did not stop after revocation")
        self.run.side_effect = withdrawn
        result = self.client.post(self.url, json=self.authorize())
        self.assertEqual(result.json()["latest"]["failure"], "authorization")
        self.assertEqual(result.json()["latest"]["checks"], {})

    def test_corrupted_pending_row_does_not_prevent_another_delivery_from_recovering(self):
        invalid = self.authorize()
        project_recheck._reserve(self.project, self.user, self.name, project_recheck.Authorization(**invalid))
        corrupt_url = self.url
        self.db.execute("UPDATE pilot_rechecks SET data='{' WHERE request=?", (invalid["requestId"],))
        self.db.commit()
        self.deliver()
        self.url = f"/api/tasks/{self.name}/project-check"
        self.project.entries.update(catalog({"task": self.task}))
        running, *_ = project_recheck._reserve(
            self.project, self.user, self.name, project_recheck.Authorization(**self.authorize())
        )
        project_recheck._update(self.db, running, job={"uid": "uncertain"})
        self.db.commit()
        project_recheck.install(self.db)
        self.db.commit()
        latest = self.preview()["latest"]
        self.assertEqual(latest["state"], "interrupted")
        self.assertIs(latest["cleaned"], False)
        self.assertEqual(self.client.get(corrupt_url).status_code, 409)
        self.assertEqual(self.db.execute("SELECT data FROM pilot_rechecks WHERE request=?",
                                        (invalid["requestId"],)).fetchone()[0], "{")
        self.run.assert_not_called()

    def test_runner_change_invalidates_preview_and_labels_earlier_result(self):
        response = self.client.post(self.url, json=self.authorize())
        self.assertIs(response.json()["latest"]["environmentChanged"], False)
        auth = self.authorize()
        with patch.object(project_recheck.delivery_payload, "fingerprint", return_value="a" * 64):
            info = self.preview()
            self.assertEqual(info["commit"], info["latest"]["commit"])
            self.assertIs(info["latest"]["environmentChanged"], True)
            self.assertEqual(self.client.post(self.url, json=auth).status_code, 409)
        self.run.assert_called_once()
