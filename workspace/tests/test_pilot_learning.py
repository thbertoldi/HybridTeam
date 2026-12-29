"""Local learning tests with synthetic deliveries and a blocked network and CLI."""

import json
import os
import sqlite3
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from pathlib import Path
from threading import Event
from unittest.mock import patch
from uuid import uuid4

if __package__:
    from . import test_studio_dispatch as fixtures
else:
    import test_studio_dispatch as fixtures

from lab import pilot_learning as learning

FINDING = {
    "kind": "Knowledge",
    "title": "Preserve reported zero counts",
    "reason": "The candidate passed the regression that failed on the original.",
    "applies": "Comparing usage metrics grouped by verdict.",
    "body": "Compare reported zeros and missing directions separately.",
    "exception": "This check cannot establish the amount billed.",
}
ABSTAIN = {
    "kind": "Abstain",
    "reason": "The check only covers formatting.",
    "title": "",
    "applies": "",
    "body": "",
    "exception": "",
}
DOCUMENT = {
    "summary": "A release checklist",
    "artifact": "Collect the evidence.\nRecord unresolved assumptions.",
    "criterionLinks": [],
    "reviewCriteria": ["Verify each item has an owner."],
    "limits": ["No rollout has taken place."],
}


class Learning(unittest.TestCase):
    def setUp(self):
        self.pilot = fixtures.StudioDispatch()
        self.addCleanup(self.pilot.doCleanups)
        self.pilot.setUp()
        self.enterContext(patch.dict(os.environ, HT_CODEX_LEARNING="1"))
        self.enterContext(patch.object(subprocess, "run", side_effect=AssertionError("No live CLI")))
        self.adapter = learning.codex_exec.execute
        self.model = self.enterContext(
            patch.object(learning.codex_exec, "execute", return_value=(FINDING, {}))
        )

    def delivery(self, document=None):
        p = self.pilot
        if document:
            self.model.return_value = document, {}
            task = p.post("tasks", 201, key=str(uuid4()), request="Private document request")
            task = p.act(task, "reply", answer="Private document outcome")
            plan = p.act(
                task,
                "plan",
                brief=dict(task["status"]["brief"], acceptance="Include next steps."),
                requirements=dict(task["status"]["suggestedRequirements"], materials="Private materials"),
            )
        else:
            plan = p.plan(request="Private task request", answer="Private task outcome")
        self.name = plan["metadata"]["name"]
        self.url = "memory/learning/" + self.name
        self.assertEqual(p.client.get("/api/" + self.url).status_code, 409)
        task = p.finish(plan)
        if document:
            self.model.reset_mock()
            self.model.return_value = FINDING, {}
        else:
            p.suggestions()
        self.files = p.state / "runs" / self.name
        self.ids = {"execution": task["status"]["executionId"], "receipt": task["deliveryReview"]["digest"]}
        return task

    def learn(self, expected=200):
        return self.pilot.post(self.url, expected, **self.ids, confirm=True)

    def save(self, result, expected=200):
        return self.pilot.post(
            self.url + "/draft", expected, **self.ids, proposalDigest=result["proposalDigest"]
        )

    def test_off_without_exact_environment_and_memory(self):
        for flag, memory in (("", True), ("true", True), ("1", False)):
            with patch.dict(os.environ, HT_CODEX_LEARNING=flag), self.pilot.studio(memory=memory) as session:
                self.assertFalse(session["codexLearning"])
                response = self.pilot.client.post("/api/memory/learning/anything", json={"confirm": True})
                self.assertIn(response.status_code, (404, 405))
        self.model.assert_not_called()

    def test_only_confirmed_current_receipt_can_use_one_call(self):
        p = self.pilot
        with p.studio() as session:
            self.assertTrue(session["codexLearning"])
            self.delivery()
            self.assertEqual(p.get(self.url)["state"], "ready")
            for fields in ({}, {"confirm": False}, {"confirm": 1}, {"confirm": True, "model": "other"}):
                p.post(self.url, 422, **self.ids, **fields)
            for item in ({"receipt": "0" * 64}, {"execution": "ht-" + "0" * 32}):
                p.post(self.url, 409, **(self.ids | item), confirm=True)
            with patch.object(subprocess, "check_output", return_value="unexpected"):
                self.learn(409)
            self.assertEqual(p.client.post("/api/" + self.url, headers={"Origin": "other"}).status_code, 403)
            p.post("logout")
            self.learn(401)
            self.model.assert_not_called()

    def test_bounded_turn_saves_one_real_unreviewed_revision_after_separate_action(self):
        p = self.pilot
        with p.studio():
            task = self.delivery()
            preview = p.get(self.url)
            before = p.get("memory")
            self.model.side_effect = self.adapter

            def cli(args, **opts):
                self.assertEqual(
                    json.loads(Path(args[args.index("--output-schema") + 1]).read_text()), learning.SCHEMA
                )
                self.assertIn("--no-subagents", args)
                self.assertIn("read-only", args)
                self.assertIn("shell_tool", args)
                self.assertNotIn("HT_CODEX_LEARNING", opts["env"])
                prompt = opts["input"].decode()
                self.assertEqual(json.loads(prompt.removeprefix(learning.INSTRUCTION)), preview["input"])
                for value in (
                    "Private task",
                    "count = 0",
                    "Fixture revise-code",
                    "Preserve zero.",
                    self.name,
                    self.ids["execution"],
                    "github.com",
                    "change.patch",
                ):
                    self.assertNotIn(value, prompt)
                events = [
                    {"type": "thread.started"},
                    {"type": "turn.started"},
                    {
                        "type": "item.completed",
                        "item": {"type": "agent_message", "text": json.dumps(FINDING)},
                    },
                    {
                        "type": "turn.completed",
                        "usage": {"input_tokens": 431, "cached_input_tokens": 14, "output_tokens": 86},
                    },
                ]
                return subprocess.CompletedProcess(
                    args, 0, b"\n".join(json.dumps(v).encode() for v in events)
                )

            with patch.object(subprocess, "run", side_effect=cli):
                result = self.learn()
            self.assertEqual(result["state"], "proposed")
            self.assertEqual(result["model"], task["status"]["run"]["model"])
            self.assertEqual(result["modelSource"], "requested")
            self.assertEqual(
                result["usage"], {"inputTokens": 431, "cachedInputTokens": 14, "outputTokens": 86}
            )
            self.assertEqual(self.model.call_args.args[1:], (preview["model"], preview["effort"]))
            self.assertEqual(p.get("memory"), before)
            self.assertEqual(self.learn(), result)
            self.save({"proposalDigest": "0" * 64}, 409)
            saved = self.save(result)
            self.assertEqual(saved["state"], "saved")
            self.assertEqual(self.save(result), saved)
            first, *unchanged = p.get("memory")
            self.assertEqual(unchanged, before)
            self.assertEqual(first["digest"], saved["draftDigest"])
            self.assertEqual(first["origin"]["execution"], self.ids["execution"])
            self.assertEqual(first["origin"]["evidence"], self.ids["receipt"])
            self.assertEqual(first["origin"]["task"], self.name)
            self.assertEqual(first["document"], result["document"])
            self.assertIn(result["model"], first["document"]["source"])
            self.assertEqual(first["reviews"], [])
            self.assertEqual(first["state"], "draft")
            self.assertTrue(first["blocked"])
            self.assertEqual(p.get("memory/references"), [])
            self.assertEqual(p.get("tasks/" + self.name), task)
        with p.studio(enabled=False):
            self.assertEqual(self.learn(), saved)
            self.assertEqual(self.save(result), saved)
            self.model.assert_called_once()

    def test_document_skill_uses_verified_excerpt_without_code_or_materials(self):
        p = self.pilot
        with patch.object(fixtures, "application", partial(fixtures.application, documents=True)), p.studio():
            self.delivery(dict(DOCUMENT, artifact="Step one.\n" * 220 + "Omitted tail"))
            self.model.return_value = dict(FINDING, kind="Skill", title="Plan review checks"), {}
            preview = p.get(self.url)
            self.assertEqual(
                set(preview["input"]), {"summary", "artifactExcerpt", "reviewCriteria", "limits"}
            )
            self.assertEqual(len(preview["input"]["artifactExcerpt"]), 2000)
            result = self.learn()
            prompt = self.model.call_args.args[0]
            self.assertNotIn("Private", prompt)
            self.assertNotIn("Omitted tail", prompt)
            self.assertIn("Step one", prompt)
            self.assertEqual(p.get("memory"), [])
            self.save(result)
            (row,) = p.get("memory")
            self.assertEqual(row["document"]["kind"], "Skill")
            self.assertEqual(row["origin"]["kind"], "document")
            self.assertNotIn("file", row["origin"])
            self.assertTrue(row["blocked"])
            self.assertEqual(p.get("memory/references"), [])

    def test_sensitive_document_does_not_reach_learning(self):
        p = self.pilot
        with patch.object(fixtures, "application", partial(fixtures.application, documents=True)), p.studio():
            self.delivery(dict(DOCUMENT, artifact="Contact private@example.invalid"))
            self.assertNotIn("example.invalid", str(self.learn(422)))
            self.model.assert_not_called()

    def test_concurrent_confirmation_and_abstention_are_idempotent(self):
        p = self.pilot
        started, release = Event(), Event()

        def turn(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return ABSTAIN, {"inputTokens": 15, "cachedInputTokens": 0, "outputTokens": 0, "extra": "private"}

        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            self.delivery()
            before = p.get("memory")
            self.model.side_effect = turn
            call = pool.submit(self.learn)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(self.learn()["state"], "running")
            finally:
                release.set()
            result = call.result()
            self.assertEqual(result["state"], "abstained")
            self.assertEqual(result["reason"], ABSTAIN["reason"])
            self.assertEqual(result["usage"], {"inputTokens": 15, "cachedInputTokens": 0, "outputTokens": 0})
            self.assertNotIn("document", result)
            self.save({"proposalDigest": "0" * 64}, 409)
            self.assertEqual(p.get("memory"), before)
        with p.studio():
            self.assertEqual(self.learn(), result)
            self.model.assert_called_once()

    def test_cache_and_invalid_usage_are_never_added_to_input(self):
        self.assertEqual(learning.turn_usage({"inputTokens": 2, "cachedInputTokens": 3}), {"inputTokens": 2})
        self.assertEqual(learning.turn_usage({"inputTokens": False, "outputTokens": -1}), {})
        self.assertEqual(learning.turn_usage({"cachedInputTokens": 1}), {})

    def test_receipt_and_source_are_rechecked_before_dispatch_and_draft(self):
        p = self.pilot
        with p.studio():
            self.delivery()
            path = self.files / "task.json"
            original = path.read_bytes()
            path.write_text("{}")
            self.learn(409)
            path.write_bytes(original)
            self.model.assert_not_called()
            result = self.learn()
            (self.files / "change.patch").write_text("drift")
            self.save(result, 409)
            self.assertEqual(len(p.get("memory")), 2)

    def test_evidence_drift_during_call_discards_answer_and_retains_claim(self):
        p = self.pilot
        with p.studio():
            self.delivery()
            path = self.files / "change.patch"
            original = path.read_bytes()

            def change(*args, **kwargs):
                path.write_text("drift")
                return FINDING, {}

            self.model.side_effect = change
            self.learn(409)
            path.write_bytes(original)
            self.assertEqual(self.learn()["state"], "failed")
            self.model.assert_called_once()

    def test_forged_decision_is_discarded_but_reported_usage_survives(self):
        p = self.pilot
        with p.studio():
            self.delivery()
            before = p.get("memory")
            self.model.return_value = dict(FINDING, action="approve"), {"inputTokens": 7, "outputTokens": 2}
            self.learn(409)
            failure = p.get(self.url)
            self.assertEqual(failure["state"], "failed")
            self.assertEqual(failure["usage"], {"inputTokens": 7, "outputTokens": 2})
            self.assertNotIn("document", failure)
            self.assertNotIn("proposalDigest", failure)
            self.assertEqual(p.get("memory"), before)
            self.assertEqual(p.get("memory/references"), [])

    def test_withdrawn_scope_and_missing_execution_claim_block_learning(self):
        p = self.pilot
        with p.studio():
            self.delivery()
            original = p.scope.read_bytes()
            p.scope.write_text("{}")
            self.learn(403)
            p.scope.write_bytes(original)
            with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                db.execute("DELETE FROM pilot_runs")
            self.learn(409)
            self.model.assert_not_called()

    def test_invalid_output_and_interrupted_turn_never_retry_or_echo_data(self):
        p = self.pilot
        with p.studio():
            self.delivery()
            self.model.return_value = dict(FINDING, reason="Contact private@example.invalid"), {}
            self.assertNotIn("example.invalid", str(self.learn(409)))
            self.assertEqual(self.learn()["state"], "failed")
        with sqlite3.connect(p.state / "workspace.sqlite3") as db:
            self.assertIsNone(db.execute("SELECT result FROM pilot_learning").fetchone()[0])
            db.execute("UPDATE pilot_learning SET state='running'")
        with p.studio():
            self.assertEqual(self.learn()["state"], "failed")
            self.model.assert_called_once()
