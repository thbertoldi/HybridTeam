"""Keep an owner's assessment tied to the additional observations available for review."""

import json
import os
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from lab.pilot_project import PilotProject

if __package__:
    from . import test_direct_studio as documents
    from . import test_pilot_attachments as evidence
    from . import test_pilot_conversation as conversation
else:
    import test_direct_studio as documents
    import test_pilot_attachments as evidence
    import test_pilot_conversation as conversation


ANSWER = {
    "text": "The document tells staff to record the batch identifier.",
    "limitation": "It does not identify the inspector.",
    "sources": ["document", "C1"],
}
PROPOSAL = {
    "kind": "test",
    "title": "Check batch identification",
    "expected": "The procedure mentions the batch identifier.",
    "limitation": "This checks wording only.",
    "reason": "",
    "test": (
        "import unittest\n"
        "from delivery_document import ARTIFACT\n\n"
        "class Intake(unittest.TestCase):\n"
        "    def test_identifier(self):\n"
        "        self.assertIn('batch identifier', ARTIFACT)\n"
    ),
}
OBSERVATION = {
    "original": None,
    "candidate": [{"name": "Intake.test_identifier", "state": "passed"}],
}


class FollowupDecision(unittest.TestCase):
    def setUp(self):
        self.p = documents.DirectStudio()
        self.addCleanup(self.p.doCleanups)
        self.p.setUp()
        self.enterContext(patch.dict(os.environ, HT_CODEX_CONVERSATION="1", HT_CODEX_FOLLOWUP="1"))
        self.db = self.p.state / "workspace.sqlite3"
        self.observer = self.enterContext(patch("codex_followup.observe", return_value=OBSERVATION))

    def start_review(self):
        p = self.p
        self.task = p.finish(p.plan(p.brief()))
        self.path = evidence.route(self.task)
        self.receipt = self.task["deliveryReview"]["digest"]
        self.model = self.enterContext(patch("codex_exec.execute", return_value=(ANSWER, conversation.USAGE)))
        self.turn = self.ask("Is batch identification covered?")
        self.checks = self.path + "/followups"

    def ask(self, question):
        path = self.path + "/conversation"
        self.model.return_value = ANSWER, conversation.USAGE
        info = self.p.get(path)
        body = conversation.ask(info, question, "C1")
        if "testsDigest" in info:
            body["testsDigest"] = info["testsDigest"]
        self.p.post(path, **body)
        return body["requestId"]

    def propose(self, goal=""):
        preview = self.p.get(self.checks + "?turn=" + self.turn)
        self.key = str(uuid4())
        self.detail = self.checks + "/" + self.key
        self.model.return_value = PROPOSAL, conversation.USAGE
        self.p.post(
            self.checks, execution=preview["execution"], receipt=self.receipt, turn=self.turn,
            preview=preview["preview"], criterion="C1", goal=goal, requestId=self.key, confirm=True,
        )
        return self.p.get(self.path)

    def run_test(self, proposed):
        item = self.p.get(self.detail)["item"]
        return self.p.post(
            self.detail + "/run", execution=proposed["status"]["executionId"], receipt=self.receipt,
            proposalDigest=item["proposalDigest"], confirm=True,
        )

    def decide(self, task, expected=200, digest=None):
        extra = {"followupDigest": digest} if digest is not None else {}
        self.p.act(
            task, "evaluate", expected, evidenceDigest=task["deliveryReview"]["digest"],
            **evidence.ACCEPT, **extra,
        )

    def test_owner_must_review_current_results_even_if_generation_is_disabled(self):
        p = self.p
        with p.studio():
            self.start_review()
            receipt = p.state / "runs" / self.task["metadata"]["name"] / "task.json"
            original = receipt.read_bytes()
            self.run_test(self.propose())
            reviewed = p.get(self.path)
            report = reviewed["deliveryReview"]
            additional = report["followups"]
            (summary,) = additional["items"]
            self.assertEqual(summary["observation"], OBSERVATION)
            self.assertNotIn("proposal", summary)
            self.assertNotIn("question", summary)
            digest = additional["digest"]
            self.assertRegex(digest, "^[a-f0-9]{64}$")
            self.assertNotEqual(digest, self.receipt)
            self.assertEqual(report["digest"], self.receipt)
            self.assertEqual(report["items"], [])
            self.assertEqual(reviewed["status"], self.task["status"])
            self.assertNotIn("evaluation", reviewed["spec"])
            detail = p.get(self.detail)
            self.ask("Can the test establish who inspected the package?")
            self.assertEqual(p.get(self.path)["deliveryReview"]["followups"], additional)

        with patch.dict(os.environ, HT_CODEX_CONVERSATION="0", HT_CODEX_FOLLOWUP="0"), p.studio():
            self.assertFalse(p.get("session")["codexFollowup"])
            self.assertEqual(p.get(self.detail), detail)
            current = p.get(self.path)
            self.assertEqual(current["deliveryReview"]["followups"], additional)
            self.decide(current, 409)
            self.decide(current, 409, self.receipt)
            self.assertNotIn("evaluation", p.get(self.path)["status"])
            self.decide(current, digest=digest)
            sealed = p.get(self.path)
            self.assertEqual(sealed["deliveryReview"]["reviewedDigest"], self.receipt)
            for section in ("spec", "status"):
                self.assertEqual(sealed[section]["evaluation"]["followupDigest"], digest)

        with p.studio():
            self.assertEqual(p.get(self.path)["deliveryReview"]["followups"], additional)
            self.assertEqual(p.get(self.detail), detail)
            self.assertEqual(receipt.read_bytes(), original)
            self.observer.assert_called_once()
            self.assertEqual(self.model.call_count, 3)

    def test_an_attachment_moves_earlier_tests_out_of_the_decision(self):
        p = self.p
        with p.studio():
            self.start_review()
            self.run_test(self.propose())
            tested = p.get(self.path)
            old = tested["deliveryReview"]["followups"]["digest"]
            revised = evidence.attach(p, tested, evidence.TEST, "C2")
            report = revised["deliveryReview"]
            self.assertNotEqual(report["digest"], self.receipt)
            self.assertEqual(report["followups"]["digest"], "")
            self.assertEqual(report["followups"]["items"], [])
            (history,) = report["followups"]["previous"]
            self.assertEqual(history, tested["deliveryReview"]["followups"]["items"][0])
            self.assertNotIn("proposal", history)
            p.get(self.detail, 404)
            self.decide(revised, 409, old)
            self.decide(revised)
            sealed = p.get(self.path)
            self.assertNotIn("followupDigest", sealed["status"]["evaluation"])
            self.assertEqual(sealed["deliveryReview"]["reviewedDigest"], report["digest"])

    def test_a_pending_design_blocks_review_but_the_owner_can_decline_to_run_it(self):
        p = self.p
        started, release = Event(), Event()

        def design(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return PROPOSAL, conversation.USAGE

        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            self.start_review()
            self.model.side_effect = design
            goal = "Check only the first step for the intake team."
            future = pool.submit(self.propose, goal)
            try:
                self.assertTrue(started.wait(5))
                pending = p.get(self.path)
                records = pending["deliveryReview"]["followups"]
                (summary,) = records["items"]
                self.assertEqual((summary["state"], summary["title"]), ("planning", ""))
                self.assertNotIn(goal, str(records))
                self.assertNotIn("Is batch identification covered?", str(records))
                self.decide(pending, 409, records["digest"])
            finally:
                release.set()
            proposed = future.result()
            digest = proposed["deliveryReview"]["followups"]["digest"]
            p.act(proposed, "evaluate", evidenceDigest=self.receipt, followupDigest=digest,
                  verdict="needs-work", comment="Identify the inspector before testing the wording.")
            item = p.get(self.detail)["item"]
            self.assertEqual(item["state"], "proposed")
            self.assertIsNone(item["observation"])
            p.post(self.detail + "/run", 409, execution=proposed["status"]["executionId"],
                   receipt=self.receipt, proposalDigest=item["proposalDigest"], confirm=True)
            self.observer.assert_not_called()

    def test_assessment_cannot_close_a_running_check(self):
        p = self.p
        started, release = Event(), Event()

        def observe(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return OBSERVATION

        self.observer.side_effect = observe
        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            self.start_review()
            future = pool.submit(self.run_test, self.propose())
            try:
                self.assertTrue(started.wait(5))
                running = p.get(self.path)
                digest = running["deliveryReview"]["followups"]["digest"]
                self.decide(running, 409, digest)
                self.assertNotIn("evaluation", p.get(self.path)["status"])
            finally:
                release.set()
            future.result()
            self.assertNotEqual(p.get(self.path)["deliveryReview"]["followups"]["digest"], digest)

    def test_check_finishing_between_action_read_and_write_invalidates_the_verdict(self):
        p = self.p
        started, release = Event(), Event()
        update = PilotProject.update

        def pause(project, name, data):
            if "evaluation" in data["spec"]:
                started.set()
                self.assertTrue(release.wait(5))
            return update(project, name, data)

        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            self.start_review()
            proposed = self.propose()
            digest = proposed["deliveryReview"]["followups"]["digest"]
            with patch.object(PilotProject, "update", pause):
                decision = pool.submit(self.decide, proposed, 409, digest)
                try:
                    self.assertTrue(started.wait(5))
                    self.run_test(proposed)
                finally:
                    release.set()
                decision.result()
            current = p.get(self.path)
            self.assertNotIn("evaluation", current["status"])
            self.assertEqual(current["deliveryReview"]["digest"], self.receipt)
            self.assertEqual(current["metadata"]["resourceVersion"], proposed["metadata"]["resourceVersion"])
            self.assertNotEqual(current["deliveryReview"]["followups"]["digest"], digest)
            self.decide(current, digest=current["deliveryReview"]["followups"]["digest"])

    def test_changed_observation_or_forged_assessment_breaks_the_recorded_link(self):
        p = self.p
        with p.studio():
            self.start_review()
            self.run_test(self.propose())
            current = p.get(self.path)
            self.decide(current, digest=current["deliveryReview"]["followups"]["digest"])
            name = current["metadata"]["name"]
            with sqlite3.connect(self.db) as db:
                original = db.execute("SELECT data FROM pilot_tasks WHERE name=?", (name,)).fetchone()[0]
            for sections in (("status",), ("spec", "status")):
                altered = json.loads(original)
                for key in sections:
                    altered[key]["evaluation"]["followupDigest"] = "0" * 64
                with sqlite3.connect(self.db) as db:
                    db.execute("UPDATE pilot_tasks SET data=? WHERE name=?", (json.dumps(altered), name))
                p.get(self.path, 409)
            with sqlite3.connect(self.db) as db:
                db.execute("UPDATE pilot_tasks SET data=? WHERE name=?", (original, name))
            self.assertEqual(p.get(self.path)["status"]["evaluation"]["verdict"], "accepted")
            with sqlite3.connect(self.db) as db:
                db.execute("UPDATE pilot_followups SET record='{}' WHERE request_id=?", (self.key,))
            p.get(self.path, 409)
