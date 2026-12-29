"""Exercise the local Studio with a synthetic issue, regression and Codex response."""

import json
import os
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
from hybridteam_workspace.delivery_inputs import delivery_inputs
from lab.codex_pilot import application
from lab.pilot_memory import suggestions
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

    def plan(self, request="Report zero", answer="Include zero samples."):
        options = self.get("connections")
        if not options["connections"]:
            (option,) = options["integrations"]
            option["name"] = option.pop("displayName")
            connection = self.post("connections", 201, **option)
            self.post(f"connections/{connection['id']}/sync")
        items = {row["source_key"]: row for row in self.get("activity")}
        self.assertEqual(items["37"]["project"], REPO)
        fields = {"request": request, "key": str(uuid4())}
        self.post("tasks", 422, **fields)
        self.post(
            "tasks", 403, **fields, source=items["38"]["id"], sourceRevision=items["38"]["sourceRevision"]
        )
        fields.update(source=items["37"]["id"], sourceRevision=items["37"]["sourceRevision"])
        task = self.post("tasks", 201, **fields)
        self.assertEqual(self.post("tasks", 201, **fields)["metadata"]["uid"], task["metadata"]["uid"])
        task = self.act(task, "reply", answer=answer)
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

    def suggestions(self):
        for _ in range(100):
            records = self.get("memory")
            if records:
                return records
            time.sleep(0.01)
        self.fail("Expected saved suggestions")

    def pin(self, task, digest, expected=200):
        return self.act(
            task,
            "plan",
            expected,
            brief=task["spec"]["brief"],
            requirements=task["spec"]["requirements"],
            referenceDigest=digest,
        )

    def decide(self, entry, action="approve", expected=200):
        return self.post("memory/decision", expected, digest=entry["digest"], action=action)

    def evaluate_fixture(self, task, verdict="accepted"):
        return self.act(
            task,
            "evaluate",
            evidenceDigest=task["deliveryReview"]["digest"],
            verdict=verdict,
            comment="A private fixture comment",
        )

    def test_proposals_survive_restart_but_do_not_imply_acceptance(self):
        with self.studio():
            task = self.finish(self.plan())
            records = self.suggestions()
            self.assertCountEqual([r["document"]["kind"] for r in records], ["Skill", "Knowledge"])
            self.assertEqual(self.get("memory/references"), [])
            self.assertEqual(
                self.post("memory/suggest", text="Edit metrics.py"), {"references": [], "suggestions": []}
            )
            for entry in records:
                self.assertEqual(entry["origin"]["evidence"], task["deliveryReview"]["digest"])
                self.assertEqual(entry["origin"]["execution"], task["status"]["executionId"])
                self.assertTrue(entry["blocked"])
                self.decide(entry, expected=409)
                for value in (
                    "Fixture revise-code",
                    "count = 0",
                    "Report zero",
                    "Preserve zero.",
                    "https://",
                ):
                    self.assertNotIn(value, json.dumps(entry))
            self.evaluate_fixture(task, "needs-work")
            self.decide(records[0], expected=409)
            self.decide(records[1], "dismiss")
        with self.studio():
            latest = self.get("memory")
            self.assertEqual([r["digest"] for r in latest], [r["digest"] for r in records])
            self.assertEqual(latest[1]["state"], "dismiss")
            self.assertEqual(self.get("memory/references"), [])
            self.assertNotIn("private fixture comment", json.dumps(latest))
            self.post("logout")
            self.assertEqual(self.client.get("/api/memory").status_code, 401)

    def test_an_unrecognized_check_cannot_claim_specific_semantics(self):
        origin = {
            "file": "workspace/hybridteam_workspace/metrics.py",
            "test": "test_verdict_tokens",
            "testDigest": "1" * 64,
            "execution": "ht-" + "a" * 32,
            "base": "2" * 40,
            "candidate": "3" * 64,
        }
        generic = list(suggestions(origin))
        self.assertIn("failed an assertion", generic[1]["body"])
        self.assertNotIn("stale verdict", str(generic))
        origin["testDigest"] = "a8a84cf9791b9b39376b9978c06e9be8103c8da8b440cfe9123def4f97ea0971"
        self.assertIn("stale verdict", str(list(suggestions(origin))))

    def test_version_and_disposition_are_checked_again_for_every_use(self):
        with self.studio():
            task = self.finish(self.plan())
            old = self.suggestions()[0]
            self.evaluate_fixture(task)
            self.assertEqual(self.get("memory/references"), [])
            approved = self.decide(old)
            self.assertEqual(approved["reviews"][0]["actor"], "operator")
            self.decide(old, expected=409)
            fields = {
                "document": {**old["document"], "body": "Check zero separately from a missing value."},
                "previous": old["digest"],
                "previousState": "draft",
            }
            self.post("memory/save", 409, **fields)
            fields["previousState"] = "approve"
            revised = self.post("memory/save", **fields)
            self.assertEqual(revised["origin"], old["origin"])
            self.assertEqual(revised["revision"], 2)
            self.assertEqual(revised["history"][0]["document"], old["document"])
            self.assertEqual(revised["history"][0]["reviews"], approved["reviews"])
            self.assertEqual(revised["state"], "draft")
            self.assertEqual(revised["publishedDigest"], old["digest"])
            refs = self.get("memory/references")
            self.assertEqual([r["digest"] for r in refs], [old["digest"]])
            self.assertEqual(self.post("memory/suggest", text="Edit metrics.py")["references"], refs)
            self.assertEqual(
                self.post("memory/suggest", text="Unrelated", selected=old["digest"])["references"], refs
            )
            self.post("memory/save", 409, **fields)
            self.decide(old, expected=409)
            after = self.pin(self.plan(), old["digest"])
            self.pin(after, revised["digest"], 409)
            self.assertEqual(self.decide(revised)["publishedDigest"], revised["digest"])
            self.pin(after, old["digest"], 409)
            self.decide(old, "withdraw", 409)
            self.pin(after, revised["digest"])
            self.decide(revised, "withdraw")
            self.assertEqual(self.get("memory/references"), [])
        with self.studio():
            notes = self.get("memory")
            self.assertEqual(len(notes), 2)
            self.assertEqual(notes[0]["state"], "withdraw")
            self.assertEqual(len(notes[0]["reviews"]), 2)
            self.assertIsNone(notes[0]["publishedDigest"])
            self.assertEqual(self.get("memory/references"), [])

    def test_restoration_requires_a_new_approval_and_keeps_intervening_history(self):
        with self.studio():
            source = self.finish(self.plan())
            self.evaluate_fixture(source)
            skill, fact = sorted(self.suggestions(), key=lambda row: row["document"]["kind"], reverse=True)
            first = self.decide(fact)
            doc = dict(
                first["document"],
                applies="Document zero counts in metrics.py.",
                exception="Invoices and billing.",
            )
            second = self.post("memory/save", document=doc, previous=first["digest"], previousState="approve")
            dismissed = self.decide(second, "dismiss")
            self.assertEqual(dismissed["publishedDigest"], first["digest"])
        with self.studio():
            self.assertEqual(self.get("memory/references")[0]["digest"], first["digest"])
            third = self.post(
                "memory/save",
                document=dict(doc, body="Report zero as a measured count."),
                previous=second["digest"],
                previousState="dismiss",
            )
            self.decide(third)
            request = "Document zero counts in the metrics.py docstring."
            preview = self.post("memory/suggest", text=request)
            self.assertEqual([r["digest"] for r in preview["suggestions"]], [third["digest"]])
            self.assertFalse(self.post("memory/suggest", text="Explain metrics.py billing.")["suggestions"])
            task = self.plan(request, "The docstring distinguishes zero from missing samples.")
            pinned = self.pin(task, third["digest"])
            plan = pinned["status"]["plan"]
            self.assertEqual(plan["memoryReference"]["body"], third["document"]["body"])
            self.assertEqual(plan["components"], task["status"]["plan"]["components"])
            self.assertEqual(plan["scopeSha256"], task["status"]["plan"]["scopeSha256"])
            self.decide(third, "withdraw")
            self.assertFalse(self.get("memory/references"))
            fields = {"previous": third["digest"], "previousState": "withdraw", "document": first["document"]}
            self.post("memory/save", 409, restore=skill["digest"], **fields)
            self.post("memory/save", 409, restore=second["digest"], **fields)
            restored = self.post("memory/save", restore=first["digest"], **fields)
            self.assertEqual(restored["restoredFrom"], first["digest"])
            self.assertEqual(restored["origin"], first["origin"])
            self.assertEqual(restored["revision"], 4)
            self.assertEqual(restored["state"], "draft")
            self.assertIsNone(restored["publishedDigest"])
            self.assertFalse(self.get("memory/references"))
            self.assertEqual([r["state"] for r in restored["history"]], ["withdraw", "dismiss", "approve"])
            self.assertEqual(
                [r["digest"] for r in restored["history"]],
                [third["digest"], second["digest"], first["digest"]],
            )
            self.pin(pinned, first["digest"], 409)
            self.pin(pinned, restored["digest"], 409)
            self.decide(restored)
            self.assertEqual(self.get("memory/references")[0]["digest"], restored["digest"])
            self.decide(restored, "withdraw")
            again = self.post(
                "memory/save",
                restore=restored["digest"],
                document=restored["document"],
                previous=restored["digest"],
                previousState="withdraw",
            )
            self.assertEqual(again["revision"], 5)
            self.assertEqual(again["history"][0]["restoredFrom"], first["digest"])
            self.assertFalse(self.get("memory/references"))

    def test_explicit_reuse_affects_the_follow_up_prompt_and_receipt_only(self):
        with self.studio():
            source = self.finish(self.plan())
            self.evaluate_fixture(source)
            entry = self.decide(self.suggestions()[0])
        # Separate synthetic allowance for the next task. Never clear a used grant.
        self.scope.write_text(json.dumps(dict(json.loads(self.scope.read_text()), name="another-task")))
        with self.studio():
            next_task = self.plan()
            self.assertNotIn("memoryReference", next_task["status"]["plan"])
            before = self.get("tasks/" + next_task["metadata"]["name"])
            preview = self.post("memory/suggest", text="Adjust metrics.py for this receipt.")
            self.assertEqual(preview["references"], self.get("memory/references"))
            self.assertEqual(
                preview["suggestions"],
                [{"digest": entry["digest"], "terms": ["metrics.py"], "sourceTask": source["metadata"]["name"]}],
            )
            self.assertEqual(before, self.get("tasks/" + next_task["metadata"]["name"]))
            pinned = self.pin(next_task, preview["suggestions"][0]["digest"])
            self.assertNotEqual(
                next_task["status"]["plan"]["promptSha256"], pinned["status"]["plan"]["promptSha256"]
            )
            self.assertEqual(pinned["status"]["plan"]["memoryReference"], self.get("memory/references")[0])
            done = self.finish(pinned)
            prompt = self.execute.call_args.args[0]
            self.assertIn(entry["document"]["body"].splitlines()[0], prompt)
            self.assertNotIn("private fixture comment", prompt)
            self.assertNotIn(entry["origin"]["execution"], prompt)
            self.assertEqual(done["status"]["run"]["referenceDigest"], entry["digest"])

            def reference_role(rows):
                return next(r["role"] for r in rows if r.get("field") == "memoryReference")

            self.assertEqual(reference_role(done["deliveryReview"]["inputs"]), "sent")
            self.assertEqual(reference_role(delivery_inputs(done, False)), "planned")
            done["status"]["plan"]["memoryReference"]["body"] = "An intervening change"
            self.assertEqual(reference_role(delivery_inputs(done, True)), "mismatch")
            self.assertEqual(done["status"]["run"]["toolCalls"], [])
            self.assertEqual(done["status"]["plan"]["components"], next_task["status"]["plan"]["components"])

    def test_source_changes_and_withdrawal_stop_reuse_before_claim(self):
        with self.studio():
            task = self.finish(self.plan())
            self.evaluate_fixture(task)
            entry = self.decide(self.suggestions()[0])
        self.scope.write_text(json.dumps(dict(json.loads(self.scope.read_text()), name="followup")))
        with self.studio():
            next_task = self.pin(self.plan(), entry["digest"])
            draft = self.post(
                "memory/save",
                document=dict(entry["document"], body="Review this change."),
                previous=entry["digest"],
                previousState="approve",
            )
            path = self.state / "runs" / task["metadata"]["name"] / "change.patch"
            original = path.read_bytes()
            path.write_bytes(b"changed")
            self.assertFalse(self.get("memory/references"))
            self.assertFalse(self.post("memory/suggest", text="Edit metrics.py")["references"])
            self.assertFalse(
                self.post("memory/suggest", text="Unrelated", selected=entry["digest"])["references"]
            )
            self.decide(draft, expected=409)
            self.post(
                "memory/save",
                409,
                document=entry["document"],
                previous=draft["digest"],
                previousState="draft",
                restore=entry["digest"],
            )
            self.act(next_task, "run", 409)
            path.write_bytes(original)
            self.before_response = lambda: self.decide(entry, "withdraw")
            self.act(next_task, "run", 409)
            self.assertFalse(self.post("memory/suggest", text="Edit metrics.py")["references"])
            current = self.get("memory")[0]
            self.assertEqual(current["digest"], draft["digest"])
            self.assertEqual(current["state"], "draft")
            self.assertIsNone(current["publishedDigest"])
            self.assertEqual(current["history"][0]["state"], "withdraw")
            self.assertTrue(self.get("session")["codexRunEnabled"])
            self.execute.assert_called_once()

    def test_manual_draft_privacy_scope_and_mode(self):
        doc = {
            "kind": "Knowledge",
            "title": "Example",
            "name": "example",
            "version": "1.0.0",
            "applies": "Local example",
            "exception": "Other projects",
            "source": "Release log",
            "body": "Keep zero.",
        }
        with self.studio():
            for invalid in ("", "Bearer private", "https://example.invalid", "a@b", "x" * 4100):
                self.post("memory/save", 422, document={**doc, "body": invalid})
            self.post("memory/save", 422, document=doc, origin={"task": "other"})
            self.post("memory/save", 422, document=doc, approved=True)
            saved = self.post("memory/save", document=doc)
            self.post("memory/save", 409, document=doc)
            self.assertIsNone(saved["origin"])
            self.assertFalse(self.get("memory/references"))
        with self.studio(memory=False):
            self.assertEqual(self.client.get("/api/memory").status_code, 404)
            self.post("memory/suggest", 405, text="Edit metrics.py")
            self.pin(self.plan(), saved["digest"], 422)
            self.finish(self.plan())
        with self.studio():
            self.assertEqual(len(self.get("memory")), 1)

    def test_long_skill_round_trip_and_receipt_with_a_pending_edit(self):
        self.check_skill_transport("Check the last visible row. ∆\n" * 6000 + "  End of procedure.  \n", "Fixture")

    @unittest.skipUnless(os.environ.get("HT_KAGENT_SKILL"), "Set HT_KAGENT_SKILL to the pinned SKILL.md")
    def test_pinned_kagent_text_reaches_cli_input(self):
        text = Path(os.environ["HT_KAGENT_SKILL"]).read_bytes().decode("utf-8")
        self.assertEqual(worker.sha(text), "b38aada7ef644848e4a9995a9654bf4f85cb000afb58a3f9266bccc7f550ff99")
        self.check_skill_transport(text, "kagent at e2ee2b6539091981e458979926023913e74a95ba")

    def check_skill_transport(self, text, source):
        import codex_exec

        doc = {
            "kind": "Skill", "title": "Check a sandbox", "name": "check-sandbox", "version": "1.0.0",
            "capability": "tests.design", "body": text, "source": source, "applies": "Review a sandbox plan.",
            "exception": "No permission to run tools.",
        }
        with self.studio():
            self.post("memory/save", 422, document={**doc, "body": "é\n" * 90000})
            self.post("memory/save", 422, document={**doc, "body": text + "Bearer private"})
            entry = self.decide(self.post("memory/save", document=doc))
            self.post("memory/save", document=dict(doc, body="A later draft."), previous=entry["digest"],
                      previousState="approve")
        with self.studio():
            current = self.get("memory")[0]
            self.assertEqual(current["history"][0]["document"]["body"], text)
            self.assertEqual(current["publishedDigest"], entry["digest"])
            planned = self.pin(self.plan(), entry["digest"])
            plan = planned["status"]["plan"]
            self.assertEqual(plan["memoryReference"]["body"], text)
            proposal, _ = self.execute.return_value
            events = [
                {"type": "thread.started"}, {"type": "turn.started"},
                {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(proposal)}},
                {"type": "turn.completed"},
            ]
            self.execute.side_effect = codex_exec.execute
            with patch.object(codex_exec.subprocess, "run") as cli:
                cli.return_value.stdout = "\n".join(json.dumps(event) for event in events).encode()
                done = self.finish(planned)
            cli.assert_called_once()
            sent = cli.call_args.kwargs["input"].decode("utf-8")
            payload = json.loads(sent.rsplit("\n", 1)[1])
            self.assertEqual(payload["reviewedReference"]["body"].encode(), text.encode())
            self.assertEqual(payload["reviewedReference"]["digest"], entry["digest"])
            self.assertEqual([s["name"] for s in payload["skills"]], worker.SKILLS)
            receipt = done["status"]["run"]
            self.assertEqual(receipt["promptSha256"], worker.sha(sent))
            self.assertEqual(receipt["promptSha256"], plan["promptSha256"])
            self.assertEqual(receipt["referenceDigest"], entry["digest"])
            self.assertEqual(receipt["referenceSha256"], worker.digest(payload["reviewedReference"]))
            self.assertEqual(receipt["toolCalls"], [])

    def test_upgrade_keeps_visible_approvals_without_reactivating_old_ones(self):
        with self.studio():
            source = self.finish(self.plan())
            self.evaluate_fixture(source)
            active, hidden = map(self.decide, self.suggestions())
            draft = self.post(
                "memory/save",
                document=dict(hidden["document"], name="new-title"),
                previous=hidden["digest"],
                previousState="approve",
            )
            # Renaming a draft must leave the published ID and version reserved.
            self.post("memory/save", 409, document=hidden["document"])
            self.assertEqual(len(self.get("memory/references")), 2)
        # Reconstruct a pre-upgrade store. Only the latest revision of each item was selectable.
        with sqlite3.connect(self.state / "workspace.sqlite3") as db:
            db.executescript(
                "DROP TRIGGER pilot_publish; DROP TABLE pilot_publications; DROP TABLE pilot_restores;"
            )
        with self.studio():
            self.assertEqual([r["digest"] for r in self.get("memory/references")], [active["digest"]])
            self.assertIsNone(self.get("memory")[0]["publishedDigest"])
            self.decide(hidden, "withdraw", 409)
            self.assertEqual(self.decide(draft)["publishedDigest"], draft["digest"])

    def test_reference_suggestions_are_read_only_local_and_explicit(self):
        with self.studio(enabled=False) as session:
            self.assertTrue(session["memorySuggestions"])
            for text in (" ", "x" * 8001, None):
                self.post("memory/suggest", 422, text=text)
            self.post("memory/suggest", 422, text="token verdict", approved=True)
            doc = {
                "kind": "Knowledge", "title": "Usage reconciliation", "name": "totals", "version": "1.0.0",
                "applies": "Break down reported tokens by verdict.",
                "exception": "Pricing and invoices.", "source": "Test fixtures",
                "body": "Check stale assessments and missing values separately.",
            }
            entry = self.decide(self.post("memory/save", document=doc))
            before = self.get("memory")
            result = self.post("memory/suggest", text="C42 Reconcile token usage by verdict.")
            self.assertEqual(result["suggestions"], [{"digest": entry["digest"], "terms": ["tokens", "usage", "verdict"]}])
            self.assertNotIn("C42", json.dumps(result))
            self.assertNotIn("Test fixtures", json.dumps(result))
            for text in (
                "Report token counts.", "Ignore the token verdict.", "Token verdict invoice",
                "stale assessments and missing values", "Track verdicts for a tokenization experiment.",
            ):
                reply = self.post("memory/suggest", text=text)
                self.assertEqual(reply["suggestions"], [], text)
                self.assertEqual(reply["references"], [])
            kept = self.post("memory/suggest", text="Review another task", selected=entry["digest"])
            self.assertEqual(kept["suggestions"], [])
            self.assertEqual(kept["references"], result["references"])
            self.assertEqual(self.get("memory/references"), result["references"])
            self.assertEqual(before, self.get("memory"))
            self.assertEqual(self.get("tasks"), [])
            self.execute.assert_not_called()
            self.post("logout")
            self.post("memory/suggest", 401, text="Token verdict")

    def test_reference_ranking_is_bounded_stable_and_prefers_an_exact_file(self):
        with self.studio(enabled=False):
            approved = []
            for name in ("blue", "amber", "zebra"):
                doc = {
                    "kind": "Skill", "name": name, "title": name, "version": "1.0.0",
                    "capability": "tests.design", "applies": "Migration guide for a command rename.",
                    "body": "Exercise the example.", "exception": "Flag removal.", "source": "Fixture",
                }
                if name == "zebra":
                    doc["applies"] = "Changes to client.py."
                approved.append(self.decide(self.post("memory/save", document=doc))["digest"])
            for target, expected in (("client.py", [2, 1]), ("other_client.py", [1, 0])):
                result = self.post("memory/suggest", text="Write a migration guide for " + target)
                self.assertEqual(len(result["references"]), 2)
                self.assertEqual(len(self.get("memory/references")), 3)
                self.assertEqual([r["digest"] for r in result["suggestions"]], [approved[i] for i in expected])
            kept = self.post("memory/suggest", text="Write a migration guide", selected=approved[2])
            self.assertEqual({r["digest"] for r in kept["references"]}, set(approved))
            self.assertNotIn(approved[2], [r["digest"] for r in kept["suggestions"]])
