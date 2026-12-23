"""Exercise the local Studio with a synthetic issue, regression and Codex response."""

import json
import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from lab.codex_pilot import application
from lab.pilot_project import REPO, PilotProject, worker

ORIGIN = "http://127.0.0.6:4321"
API = "https://api.github.com/repos/" + REPO
SCOPE = Path(__file__).resolve().parents[2] / "docs/examples/studio-codex.json"
LESSON = {
    "optIn": True,
    "name": "count-zero",
    "version": "1.0.0",
    "lesson": "Include zero.",
    "applicability": "Token counts.",
    "counterexample": "Missing data.",
}


class StudioDispatch(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No live access")))
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state, self.dist, self.scope = self.base / "state", self.base / "web", self.base / "scope.json"
        (self.dist / "assets").mkdir(parents=True)
        (self.dist / "index.html").write_text("<html><head></head></html>")
        cfg = dict(json.loads(SCOPE.read_text()), kind="issue", key="37")
        self.scope.write_text(json.dumps(cfg))
        self.issue = {
            "number": 37,
            "state": "open",
            "title": "Handle zero",
            "body": "Add a count.",
            "updated_at": "2026-12-21T00:00:00Z",
            "html_url": f"https://github.com/{REPO}/issues/37",
            "url": API + "/issues/37",
            "repository_url": API,
        }
        self.before_response = lambda: None
        self.enterContext(patch.object(worker, "git", return_value=cfg["baseCommit"]))
        self.enterContext(patch.object(worker, "blob", return_value="count = 1\n"))
        self.enterContext(
            patch.object(
                worker,
                "skill_snapshots",
                return_value=[
                    {
                        "name": name,
                        "category": "Skill",
                        "version": "1.0.0",
                        "settings": {"instructions": "Fixture " + name},
                    }
                    for name in worker.SKILLS
                ],
            )
        )
        self.enterContext(patch("lab.pilot_project.subprocess.check_output", return_value=worker.CLI_VERSION))
        self.check = self.enterContext(
            patch.object(worker, "regression", side_effect=lambda _, text, test: text == "count = 0\n")
        )
        proposal = {
            "summary": "Preserve zero.",
            "check": "Compare counts.",
            "edits": [{"before": "count = 1", "after": "count = 0"}],
        }
        self.execute = self.enterContext(
            patch.object(worker, "execute", return_value=(proposal, {"inputTokens": 7}))
        )

    def github(self, request):
        self.assertEqual(request.method, "GET")
        self.assertNotIn("authorization", request.headers)
        url = str(request.url).split("?")[0]
        if url == API + "/commits":
            return httpx.Response(200, json=[])
        if url == API + "/issues":
            return httpx.Response(200, json=[self.issue, dict(self.issue, number=38)])
        self.assertEqual(url, self.issue["url"])
        self.before_response()
        return httpx.Response(200, json=self.issue)

    @contextmanager
    def studio(self, *, enabled=True, memory=True):
        with application(
            self.state,
            self.dist,
            ORIGIN,
            self.scope,
            enabled=enabled,
            memory=memory,
            transport=httpx.MockTransport(self.github),
        ) as (app, login):
            headers = {"Origin": ORIGIN, "X-HybridTeam-Workspace": "1"}
            with TestClient(app, base_url=ORIGIN, headers=headers) as self.client:
                self.assertEqual(self.client.get("/api/session").status_code, 401)
                self.post("login", **json.loads(login.read_text()))
                session = self.get("session")
                self.assertEqual(session["codexScope"], {"kind": "issue", "key": "37", "project": REPO})
                yield session
        self.assertFalse(login.exists())

    def get(self, path):
        response = self.client.get("/api/" + path)
        self.assertEqual(response.status_code, 200, response.text[:200])
        return response.json()

    def post(self, path, expected=200, **fields):
        response = self.client.post("/api/" + path, json=fields)
        self.assertEqual(response.status_code, expected, response.text[:350])
        return response.json()

    def plan(self):
        options = self.get("connections")
        if not options["connections"]:
            (option,) = options["integrations"]
            option["name"] = option.pop("displayName")
            connection = self.post("connections", 201, **option)
            self.post(f"connections/{connection['id']}/sync")
        items = {row["source_key"]: row for row in self.get("activity")}
        self.assertEqual(items["37"]["project"], REPO)
        fields = {"request": "Report zero", "key": str(uuid4())}
        self.post("tasks", 422, **fields)
        self.post(
            "tasks", 403, **fields, source=items["38"]["id"], sourceRevision=items["38"]["sourceRevision"]
        )
        fields.update(source=items["37"]["id"], sourceRevision=items["37"]["sourceRevision"])
        task = self.post("tasks", 201, **fields)
        self.assertEqual(self.post("tasks", 201, **fields)["metadata"]["uid"], task["metadata"]["uid"])
        task = self.act(task, "reply", answer="Include zero samples.")
        s = task["status"]
        req = s["suggestedRequirements"]
        self.act(task, "plan", 422, brief=s["brief"], requirements=dict(req, preferredAgent="other"))
        return self.act(task, "plan", brief=s["brief"], requirements=req)

    def act(self, task, action, expected=200, **fields):
        meta = task["metadata"]
        if action == "run":
            fields.setdefault("planDigest", task["status"]["plan"]["fingerprint"])
        if action == "case-draft":
            suffix = action
        else:
            suffix = "actions"
            fields.update(action=action)
        return self.post(
            f"tasks/{meta['name']}/{suffix}",
            expected,
            uid=meta["uid"],
            revision=meta["resourceVersion"],
            **fields,
        )

    def finish(self, task):
        claim = self.act(task, "run")
        self.assertEqual(claim["status"]["phase"], "Running")
        self.act(task, "run", 409)
        for _ in range(120):
            delivery = self.get("tasks/" + task["metadata"]["name"])
            if delivery["status"]["phase"] != "Running":
                break
            time.sleep(0.01)
        self.assertEqual(delivery["status"]["phase"], "Succeeded")
        self.assertEqual(claim["status"]["executionId"], delivery["status"]["run"]["executionId"])
        return delivery

    def test_read_only_default_and_anonymous_or_wrong_origin(self):
        with self.studio(enabled=False, memory=False) as session:
            self.assertFalse(session["codexRunEnabled"])
            self.assertFalse(session["proposeCases"])
            self.assertEqual(
                self.client.get("/api/tasks", headers={"Host": "other.invalid"}).status_code, 403
            )
            self.assertEqual(
                self.client.post("/api/tasks", headers={"Origin": "https://other.invalid"}).status_code, 403
            )
            self.assertEqual(self.client.get("/api/automations").status_code, 404)
            self.act(self.plan(), "run", 403)
            self.execute.assert_not_called()

    def test_recheck_live_issue_and_recheck_local_grant_after_network(self):
        with self.studio():
            task = self.plan()
            self.act(task, "run", 409, planDigest="0" * 64)
            self.issue["state"] = "closed"
            self.act(task, "run", 409)
            self.issue.update(state="open", body="New task")
            self.act(task, "run", 409)
            self.issue["body"] = "Add a count."
            self.before_response = self.scope.unlink
            self.act(task, "run", 403)
            self.execute.assert_not_called()

    def test_no_claim_after_a_pause_during_the_remote_read(self):
        with self.studio():
            task = self.plan()

            def pause():
                with sqlite3.connect(self.state / "workspace.sqlite3") as db:
                    db.execute("UPDATE connections SET enabled=0,revision=revision+1")

            self.before_response = pause
            self.act(task, "run", 409)
            self.assertTrue(self.get("session")["codexRunEnabled"])
            self.execute.assert_not_called()

    def test_issue_to_receipt_current_assessment_and_unsigned_export(self):
        with self.studio() as session:
            self.assertTrue(session["codexRunEnabled"])
            task = self.finish(self.plan())
            self.assertEqual(task["status"]["plan"]["origin"]["key"], "37")
            source = self.get("activity?item=" + task["metadata"]["annotations"]["hybridteam.local/source"])[
                0
            ]
            self.assertEqual(source["refs"], [])
            self.assertEqual(
                source["localTasks"],
                [{"name": task["metadata"]["name"], "phase": "Succeeded", "current": True}],
            )
            self.assertIsNone(self.get("usage")["receipts"][0]["evaluation"])
            self.assertFalse(self.get("session")["codexRunEnabled"])
            self.act(task, "case-draft", 422, **LESSON)
            verdict = {"verdict": "accepted", "comment": "Fixture verified."}
            self.act(task, "evaluate", 409, **verdict)
            self.act(task, "evaluate", 409, evidenceDigest="0" * 64, **verdict)
            digest = task["deliveryReview"]["digest"]
            evaluated = self.act(task, "evaluate", evidenceDigest=digest, **verdict)
            self.assertEqual(self.get("usage")["receipts"][0]["evaluation"], "accepted")
            self.act(evaluated, "case-draft", 422, **dict(LESSON, optIn=False))
            case = self.act(evaluated, "case-draft", **LESSON)
            self.assertFalse(case["spec"]["enabled"])
            self.assertNotIn("status", case)
            self.assertEqual(case["spec"]["settings"]["evidenceDigest"], digest)
        with self.studio() as session:
            self.assertFalse(session["codexRunEnabled"])
            self.act(self.plan(), "run", 409)
            self.assertEqual(self.check.call_count, 2)
            self.execute.assert_called_once()

    def test_two_current_plans_racing_for_the_same_grant_send_only_once(self):
        with self.studio():
            first, second = self.plan(), self.plan()
            together = Barrier(2, timeout=5)
            self.before_response = together.wait

            def dispatch(task):
                meta = task["metadata"]
                return self.client.post(
                    f"/api/tasks/{meta['name']}/actions",
                    json={
                        "action": "run",
                        "uid": meta["uid"],
                        "revision": meta["resourceVersion"],
                        "planDigest": task["status"]["plan"]["fingerprint"],
                    },
                ).status_code

            with ThreadPoolExecutor(max_workers=2) as pool:
                self.assertCountEqual(pool.map(dispatch, (first, second)), [200, 409])
        self.execute.assert_called_once()

    def test_interrupted_claim_is_visible_after_restart_without_retry(self):
        with patch.object(PilotProject, "finish", return_value=None), self.studio():
            claim = self.act(self.plan(), "run")
            self.assertEqual(claim["status"]["phase"], "Running")
        with self.studio() as session:
            self.assertFalse(session["codexRunEnabled"])
            task = self.get("tasks/" + claim["metadata"]["name"])
            self.assertEqual(task["status"]["executionId"], claim["status"]["executionId"])
            self.assertEqual(task["status"]["phase"], "Failed")
            self.act(task, "run", 409)
            self.execute.assert_not_called()

    def test_patch_drift_blocks_read_and_assessment(self):
        with self.studio():
            task = self.finish(self.plan())
            name = task["metadata"]["name"]
            (self.state / "runs" / name / "change.patch").write_text("changed")
            self.assertEqual(self.client.get("/api/tasks/" + name).status_code, 409)
            self.act(
                task,
                "evaluate",
                409,
                verdict="accepted",
                comment="Fixture",
                evidenceDigest=task["deliveryReview"]["digest"],
            )
