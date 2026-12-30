"""Offline Studio checks of the two independent consents behind a delivery follow-up."""

import json
import os
import sqlite3
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from lab import pilot_followup as checks

if __package__:
    from . import test_direct_studio as documents
    from . import test_pilot_attachments as evidence
    from . import test_pilot_conversation as conversation
    from . import test_studio_dispatch as code
else:
    import test_direct_studio as documents
    import test_pilot_attachments as evidence
    import test_pilot_conversation as conversation
    import test_studio_dispatch as code

CASE = "Count.test_zero"
PROPOSAL = {
    "kind": "test",
    "reason": "",
    "title": "Check the initial count",
    "expected": "The initial count is zero.",
    "limitation": "The check covers initialization only.",
    "test": (
        "import unittest\nfrom hybridteam_workspace.metrics import count\n"
        "class Count(unittest.TestCase):\n"
        "    def test_zero(self):\n"
        "        self.assertEqual(count, 0)\n"
    ),
}
OBSERVATION = {
    "original": [{"name": CASE, "state": "failed"}],
    "candidate": [{"name": CASE, "state": "passed"}],
}
USAGE = {"inputTokens": 130, "outputTokens": 75, "cachedInputTokens": 0}


def plan(info, turn, **updates):
    return {**{k: info[k] for k in ("execution", "receipt", "preview")}, "turn": turn,
            "criterion": "C1", "goal": "", "requestId": str(uuid4()), "confirm": True, **updates}


def run(info, index=-1):
    return {**{k: info[k] for k in ("execution", "receipt")},
            "proposalDigest": info["items"][index]["proposalDigest"], "confirm": True}


class Followup(unittest.TestCase):
    def fixture(self, cls=code.StudioDispatch):
        p = cls()
        self.addCleanup(p.doCleanups)
        p.setUp()
        self.db = p.state / "workspace.sqlite3"
        self.enterContext(patch.dict(os.environ, HT_CODEX_CONVERSATION="1", HT_CODEX_FOLLOWUP="1"))
        self.install = self.enterContext(patch.object(checks, "install", wraps=checks.install))
        self.observer = self.enterContext(patch("codex_followup.observe", return_value=OBSERVATION))
        if cls is code.StudioDispatch:
            self.enterContext(patch.object(subprocess, "run", side_effect=AssertionError("No live CLI")))
        return p

    def start(self, p, document=False):
        self.project = self.install.call_args.args[0]
        self.task = p.finish(p.plan(p.brief()) if document else p.plan())
        self.path = evidence.route(self.task)
        self.route = self.path + "/followups"
        self.model = self.enterContext(patch.object(checks.codex_exec, "execute"))
        self.turn = self.ask(p, "What needs verification?", document)
        self.preview = self.route + "?turn=" + self.turn
        self.info = p.get(self.preview)
        self.request = plan(self.info, self.turn, goal="Check initialization.")
        self.authorize = self.route + "/" + self.request["requestId"] + "/run"
        self.model.return_value = PROPOSAL, USAGE

    def ask(self, p, question, document=False):
        route = self.path + "/conversation"
        answer = dict(conversation.ANSWER, sources=["C1", "document" if document else "patch-1"])
        self.model.return_value = answer, USAGE
        preview = p.get(route)
        body = conversation.ask(preview, question, "C1")
        if "testsDigest" in preview:
            body["testsDigest"] = preview["testsDigest"]
        self.submitted = body
        p.post(route, **body)
        self.model.reset_mock()
        return body["requestId"]

    def test_design_requires_both_grants_and_a_completed_exchange(self):
        p = self.fixture()
        for flags in ({"HT_CODEX_CONVERSATION": "0"}, {"HT_CODEX_FOLLOWUP": "false"}):
            with patch.dict(os.environ, **flags), p.studio() as session:
                self.assertFalse(session["codexFollowup"])
                self.assertNotIn(checks.AGENT, [e["name"] for e in p.get("catalog")])
                self.assertIn(p.client.get("/api/tasks/missing/followups").status_code, (404, 405))
        with p.studio() as session:
            profile = session["codexFollowup"]
            entries = {entry["name"]: entry["spec"] for entry in p.get("catalog")}
            self.assertNotEqual(profile["agent"], session["codexConversation"]["agent"])
            self.assertEqual({entries[key]["category"] for key in entries[profile["agent"]]["components"]},
                             {"Permission", "Skill", "Harness", "Model"})
            self.assertEqual(entries[checks.GRANT]["settings"]["verb"], "get")
            self.assertEqual(entries[checks.SKILL]["settings"]["instructions"], checks.INSTRUCTION)
            self.start(p)
            self.assertEqual(self.info["profile"], profile["profile"])
            self.assertEqual(self.info["items"], [])
            self.assertEqual(self.info["digest"], "")
            self.assertEqual(p.client.get("/api/" + self.route + "?turn=unknown").status_code, 409)
            p.post(self.route, 409, **dict(self.request, turn="unknown"))
            self.model.assert_not_called()
            self.observer.assert_not_called()

    def test_exact_module_and_independent_consents_survive_restart(self):
        p = self.fixture()
        with p.studio(memory=False):
            self.start(p)
            receipt = p.state / "runs" / self.task["metadata"]["name"] / "task.json"
            saved = receipt.read_bytes()
            original = p.get(self.path + "/conversation")
            proposal = p.post(self.route, **self.request)
            self.assertEqual(proposal, p.post(self.route, **self.request))
            self.assertEqual(proposal, p.get(self.route))
            self.model.assert_called_once()
            self.observer.assert_not_called()
            self.assertEqual(self.model.call_args.kwargs, {"output_schema": checks.SCHEMA})
            self.assertEqual(self.model.call_args.args[1:], (self.info["model"], self.info["effort"]))
            self.assertEqual(json.loads(self.model.call_args.args[0].removeprefix(checks.INSTRUCTION)),
                             {**self.info["context"], "criterion": "C1", "goal": self.request["goal"]})
            (item,) = proposal["items"]
            self.assertEqual((item["state"], item["usage"], item["turn"]), ("proposed", USAGE, self.turn))
            self.assertEqual(item["proposal"], {key: PROPOSAL[key] for key in ("title", "expected", "limitation", "test")})
            self.assertIsNone(item["observation"])
            self.assertEqual(p.get(self.path + "/conversation"), original)
            self.ask(p, "Can we discuss another aspect?")
            self.assertEqual(p.get(self.route), proposal)
        with p.studio(enabled=False, memory=False):
            result = p.post(self.authorize, **run(proposal))
            self.assertNotEqual(result["digest"], proposal["digest"])
            self.assertEqual(result, p.post(self.authorize, **run(proposal)))
            (record,) = result["items"]
            self.assertEqual((record["state"], record["observation"]), ("completed", OBSERVATION))
            self.assertLessEqual(record["created"], record["started"])
            self.assertLessEqual(record["started"], record["finished"])
            self.observer.assert_called_once()
            inputs, test = self.observer.call_args.args
            self.assertEqual(test, PROPOSAL["test"])
            self.assertEqual(dict(inputs.original), self.info["context"]["originals"])
            self.assertEqual(dict(inputs.candidate), {"workspace/hybridteam_workspace/metrics.py": "count = 0\n"})
            self.assertEqual(receipt.read_bytes(), saved)
            self.assertEqual(p.get(self.path)["status"], self.task["status"])
            self.model.assert_not_called()

    def test_minimum_context_for_code_excludes_other_exchanges_and_private_dependencies(self):
        p = self.fixture()
        scope = json.loads(p.scope.read_text())
        module = scope["file"]
        extra = "workspace/hybridteam_workspace/app.py"
        local = "workspace/hybridteam_workspace/store.py"
        scope.update(acceptance="Keep zero.", delivery={"files": [module, extra], "dependencies": [local]})
        scope["skills"].append("explain-delivery")
        p.scope.write_text(json.dumps(scope))
        code.worker.blob.side_effect = lambda _, path, **kwargs: {
            module: "count = 1\n# https://internal.example/confidential\n",
            local: "private_dependency = 1\n", extra: "untouched = 1\n",
        }.get(path, "local test module")
        p.execute.return_value = ({
            "summary": "Preserve zero.", "diagram": {"title": "Count flow", "criterion": "C1", "steps": [
                {"label": "Count", "detail": "Change the count", "alternative": ""}] * 3},
            "evidence": [{"criterion": "C1", "change": "Count", "verify": "Test", "limitation": "Unknown"}],
            "edits": [{"path": module, "before": "count = 1", "after": "count = 0"}],
        }, {})
        delivery = code.worker.codex_delivery
        with patch.object(delivery, "coverage", return_value={"C1": "C1"}), patch.object(
            delivery, "check_files", side_effect=lambda files, *_: files[module].startswith("count = 0")
        ), p.studio(memory=False):
            self.start(p)
            self.ask(p, "Other inquiry about a different scenario")
            self.model.return_value = PROPOSAL, USAGE
            p.post(self.route, **self.request)
            context = self.info["context"]
            self.assertEqual(context["localOnly"], [local])
            self.assertEqual(context["files"], [module, extra, local])
            self.assertEqual(list(context["originals"]), [module])
            self.assertIn("count = 1", context["originals"][module])
            for text in ("untouched =", "private_dependency", "internal.example", "Other inquiry", "local test module"):
                self.assertNotIn(text, self.model.call_args.args[0])
            self.observer.assert_not_called()

    def test_document_abstention_keeps_usage_without_a_runnable_module(self):
        p = self.fixture(documents.DirectStudio)
        with p.studio():
            self.start(p, document=True)
            context = self.info["context"]
            self.assertEqual((context["kind"], context["files"], context["originals"]),
                             ("document", ["delivery_document.py"], {}))
            self.assertNotIn("A private intake record", str(context))
            self.model.return_value = ({
                "kind": "abstain", "title": "", "expected": "", "limitation": "", "test": "",
                "reason": "The physical parcel cannot be inspected here.",
            }, USAGE)
            data = p.post(self.route, **self.request)
            (item,) = data["items"]
            self.assertEqual((item["state"], item["usage"]), ("abstained", USAGE))
            self.assertIn("physical parcel", item["reason"])
            self.assertIsNone(item["proposal"])
            self.assertIsNone(item["proposalDigest"])
            p.post(self.authorize, 409, **dict(run(data), proposalDigest="1" * 64))
            self.observer.assert_not_called()

    def test_stale_requests_cli_and_client_supplied_programs_never_cross_the_boundary(self):
        import codex_followup as runner

        p = self.fixture()
        with p.studio():
            self.start(p)
            for overrides in ({"confirm": 1}, {"confirm": False}, {"criterion": ""}, {"criterion": "C2"},
                              {"requestId": ""}, {"goal": "senha=private"}, {"test": "print('fake')"},
                              {"model": "other"}, {"files": []}, {"answer": "unverified"}):
                p.post(self.route, 422, **(self.request | overrides))
            for key in ("receipt", "preview", "execution"):
                p.post(self.route, 409, **(self.request | {key: "0" * 64 if key != "execution" else "ht-" + "0" * 32}))
            with patch.object(subprocess, "check_output", return_value="other-cli"):
                p.post(self.route, 409, **self.request)
            with patch.object(subprocess, "check_output", side_effect=OSError):
                p.post(self.route, 409, **self.request)
            with patch.dict(self.project.entries, {checks.GRANT: {}}):
                p.post(self.route, 403, **self.request)
            with patch.dict(self.project.followup, model="other"):
                p.post(self.route, 403, **self.request)
            self.model.assert_not_called()
            proposal = p.post(self.route, **self.request)
            p.post(self.route, 409, **dict(self.request, goal="Different goal"))
            p.post(self.route, 409, **dict(self.request, requestId="another"))
            approval = run(proposal)
            for overrides in ({"confirm": 1}, {"confirm": False}, {"test": PROPOSAL["test"]}, {"goal": "x"}):
                p.post(self.authorize, 422, **(approval | overrides))
            p.post(self.authorize, 409, **dict(approval, proposalDigest="0" * 64))
            with patch.dict(self.project.entries, {checks.GRANT: {}}):
                p.post(self.authorize, 403, **approval)
            with patch.object(code.worker, "blob", return_value="changed"):
                p.post(self.authorize, 409, **approval)
            original_plan = runner.plan
            with patch.object(runner, "plan", side_effect=lambda x: {**original_plan(x), "runner": "changed"}):
                p.post(self.authorize, 409, **approval)
            with self.project.store.db(write=True) as db:
                db.execute("UPDATE connections SET enabled=0")
            p.post(self.authorize, 409, **approval)
            p.post("logout")
            p.post(self.authorize, 401, **approval)
            self.model.assert_called_once()
            self.observer.assert_not_called()

    def test_invalid_design_records_usage_and_never_offers_execution_or_retries(self):
        p = self.fixture()
        with p.studio():
            self.start(p)
            for index, changes in enumerate(({"test": ""}, {"test": "not valid!"}, {"title": " "},
                                             {"reason": "unexpected"}, {"kind": "abstain"},
                                             {"command": "run something"}), start=1):
                self.model.return_value = PROPOSAL | changes, USAGE
                request = plan(p.get(self.preview), self.turn)
                p.post(self.route, 409, **request)
                row = p.post(self.route, **request)["items"][-1]
                self.assertEqual(self.model.call_count, index)
                self.assertEqual((row["state"], row["usage"]), ("failed", USAGE))
                self.assertIsNone(row["proposal"])
                self.assertIsNone(row["observation"])
            self.observer.assert_not_called()

    def test_duplicate_submissions_during_both_operations_and_interrupted_run(self):
        p = self.fixture()
        started, release = Event(), Event()

        def pause(result):
            def call(*args, **kwargs):
                started.set()
                self.assertTrue(release.wait(6))
                return result
            return call

        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            self.start(p)
            self.model.side_effect = pause((PROPOSAL, USAGE))
            pending = pool.submit(p.post, self.route, **self.request)
            try:
                self.assertTrue(started.wait(5))
                duplicate = p.post(self.route, **self.request)
                self.assertEqual(duplicate["items"][0]["state"], "planning")
                p.post(self.route, 409, **plan(p.get(self.preview), self.turn))
            finally:
                release.set()
            proposal = pending.result()
            self.model.assert_called_once()
            started.clear()
            release.clear()
            self.observer.side_effect = pause(OBSERVATION)
            pending = pool.submit(p.post, self.authorize, **run(proposal))
            try:
                self.assertTrue(started.wait(5))
                running = p.post(self.authorize, **run(proposal))
                self.assertEqual(running["items"][0]["state"], "running")
                p.post(self.route, 409, **plan(p.get(self.preview), self.turn))
                with sqlite3.connect(self.db) as db:
                    saved = db.execute("SELECT record,digest FROM pilot_followups").fetchone()
            finally:
                release.set()
            self.assertEqual(pending.result()["items"][0]["state"], "completed")
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE pilot_followups SET state='running', record=?, digest=?", saved)
        with patch.dict(os.environ, HT_CODEX_FOLLOWUP="0"), p.studio():
            report = p.get(self.path)["deliveryReview"]["followups"]
            self.assertEqual(report["items"][0]["state"], "failed")
        with p.studio():
            item = p.post(self.authorize, **run(proposal))["items"][0]
            self.assertEqual(item["state"], "failed")
            self.assertIsNotNone(item["proposal"])
            self.assertIsNone(item["observation"])
            self.observer.assert_called_once()

    def test_session_loss_discards_design_but_preserves_call_usage(self):
        p = self.fixture()

        def expire(*args, **kwargs):
            with sqlite3.connect(self.db) as db:
                db.execute("DELETE FROM sessions")
            return PROPOSAL, USAGE

        with p.studio():
            self.start(p)
            self.model.side_effect = expire
            p.post(self.route, 409, **self.request)
            self.assertEqual(p.client.get("/api/" + self.route).status_code, 401)
        with p.studio():
            item = p.post(self.route, **self.request)["items"][0]
            self.assertEqual((item["state"], item["usage"]), ("failed", USAGE))
            self.assertIsNone(item["proposal"])
            self.model.assert_called_once()

    def test_environment_change_during_observation_discards_result(self):
        p = self.fixture()

        def revoke(*args):
            self.project.entries[checks.GRANT] = {}
            return OBSERVATION

        with p.studio():
            self.start(p)
            proposal = p.post(self.route, **self.request)
            self.observer.side_effect = revoke
            p.post(self.authorize, 409, **run(proposal))
            item = p.get(self.route)["items"][0]
            self.assertEqual(item["state"], "failed")
            self.assertIsNone(item["observation"])
            self.assertEqual(item["proposalDigest"], proposal["items"][0]["proposalDigest"])
        with p.studio():
            self.assertEqual(p.post(self.authorize, **run(proposal))["items"], [item])
            self.observer.assert_called_once()

    def test_changed_evidence_during_plan_cannot_attach_it_to_a_different_revision(self):
        p = self.fixture()
        with p.studio():
            self.start(p)

            def amend(*args, **kwargs):
                evidence.attach(p, self.task, evidence.TEST)
                return PROPOSAL, USAGE

            self.model.side_effect = amend
            p.post(self.route, 409, **self.request)
            fresh = p.get(self.route)
            self.assertNotEqual(fresh["receipt"], self.info["receipt"])
            self.assertEqual((fresh["items"], fresh["digest"]), ([], ""))
            old = p.get(self.path)["deliveryReview"]["followups"]["previous"]
            self.assertEqual(old[0]["state"], "failed")
            p.post(self.route, 409, **self.request)
            self.model.assert_called_once()

    def test_tampered_turn_prevents_authorization_and_assessment(self):
        p = self.fixture()
        with p.studio():
            self.start(p)
            proposal = p.post(self.route, **self.request)
            with sqlite3.connect(self.db) as db:
                db.execute("UPDATE pilot_conversation SET question='changed'")
            self.assertEqual(p.client.get("/api/" + self.route).status_code, 409)
            p.post(self.authorize, 409, **run(proposal))
            p.act(self.task, "evaluate", 409, evidenceDigest=self.info["receipt"],
                  followupDigest=proposal["digest"], **evidence.ACCEPT)
            self.observer.assert_not_called()

    def test_assessment_retires_unexecuted_proposals_and_new_requests(self):
        p = self.fixture()
        with p.studio():
            self.start(p)
            proposal = p.post(self.route, **self.request)
            another = plan(p.get(self.preview), self.turn)
            p.act(self.task, "evaluate", evidenceDigest=self.info["receipt"],
                  followupDigest=proposal["digest"], **evidence.ACCEPT)
            p.post(self.authorize, 409, **run(proposal))
            p.post(self.route, 409, **another)
            self.assertEqual(p.get(self.route), proposal)
            self.model.assert_called_once()
            self.observer.assert_not_called()

    def test_new_observations_require_fresh_consent_without_changing_prior_exchanges(self):
        p = self.fixture()
        with p.studio():
            self.start(p)
            dialogue = self.path + "/conversation"
            before = p.get(dialogue)
            proposal = p.post(self.route, **self.request)
            self.assertEqual(p.get(dialogue), before)
            p.post(self.authorize, **run(proposal))
            after = p.get(dialogue)
            for key in ("execution", "receipt", "snapshot", "preview", "turns", "profile"):
                self.assertEqual(after[key], before[key])
            self.assertEqual(p.post(dialogue, **self.submitted), after)
            self.assertRegex(after["testsDigest"], r"^[0-9a-f]{64}$")
            self.assertEqual(after["sources"][:-1], before["sources"])
            source = after["sources"][-1]
            self.assertEqual(source["id"], "check-" + self.request["requestId"])
            self.assertEqual((source["kind"], source["criterion"]), ("additional", "C1"))
            for included in (PROPOSAL["expected"], PROPOSAL["limitation"], CASE, "failed", "passed"):
                self.assertIn(included, source["text"])
            for omitted in (self.request["goal"], self.submitted["question"], "import unittest", "assertEqual"):
                self.assertNotIn(omitted, str(source))
            question = conversation.ask(after, "What does the new check cover?", "C1")
            p.post(dialogue, 409, **question)
            p.post(dialogue, 409, **dict(question, testsDigest="0" * 64))
            self.model.assert_called_once()
            question["testsDigest"] = after["testsDigest"]
            self.model.return_value = dict(conversation.ANSWER, sources=[source["id"]]), USAGE
            result = p.post(dialogue, **question)
            self.assertEqual(conversation.payload(self.model)["sources"], after["sources"])
            self.assertEqual(result["turns"][-1]["testSources"], [source["id"]])
            self.assertEqual(result["turns"][-1]["testsDigest"], after["testsDigest"])
            self.assertEqual(p.post(dialogue, **question), result)
            p.post(dialogue, 409, **dict(question, testsDigest=None))
            self.assertEqual(self.model.call_count, 2)
            self.assertEqual(p.get(self.preview)["context"], self.info["context"])
            cited = p.get(self.route + "?turn=" + question["requestId"])
            self.assertEqual(cited["context"]["sources"], after["sources"])
        with patch.dict(os.environ, HT_CODEX_FOLLOWUP="0"), p.studio():
            self.assertEqual(p.get(dialogue), result)
        with patch.object(checks.guide, "INSTRUCTION", checks.guide.INSTRUCTION + "Be brief.\n"), p.studio():
            changed = p.get(dialogue)
            self.assertNotIn("testsDigest", changed)
            self.assertEqual(changed["sources"], before["sources"])
            self.assertEqual(changed["turns"], [])
        with p.studio():
            self.assertEqual(p.get(dialogue), result)
            # An answer cannot silently lose a cited check, even if the whole check row was removed.
            with sqlite3.connect(self.db) as db:
                db.execute("DELETE FROM pilot_followups")
            self.assertEqual(p.client.get("/api/" + dialogue).status_code, 409)
            self.assertEqual(p.client.get("/api/" + self.preview).status_code, 409)

    def test_later_checks_do_not_expand_the_design_context_of_an_existing_turn(self):
        p = self.fixture()
        with p.studio():
            self.start(p)
            dialogue = self.path + "/conversation"
            first = p.post(self.route, **self.request)
            second = plan(p.get(self.preview), self.turn, goal="Measure another condition.")
            other = p.post(self.route, **second)
            p.post(self.route + "/" + second["requestId"] + "/run", **run(other))
            prior = p.get(dialogue)
            selected = prior["sources"][-1]["id"]
            question = dict(conversation.ask(prior), testsDigest=prior["testsDigest"])
            self.model.return_value = dict(conversation.ANSWER, sources=[selected]), USAGE
            p.post(dialogue, **question)
            path = self.route + "?turn=" + question["requestId"]
            original = p.get(path)
            p.post(self.authorize, **run(first))
            updated = p.get(dialogue)
            self.assertNotEqual(prior["testsDigest"], updated["testsDigest"])
            self.assertEqual(updated["turns"][-1]["testSources"], [selected])
            self.assertEqual(updated["turns"][-1]["testsDigest"], prior["testsDigest"])
            self.assertEqual(updated["sources"][-2]["id"], "check-" + self.request["requestId"])
            self.assertEqual(p.get(path)["context"], original["context"])
            self.assertEqual(p.get(self.preview)["context"], self.info["context"])
            self.assertEqual(p.post(dialogue, **question), updated)
            p.post(dialogue, 409, **dict(conversation.ask(updated), testsDigest=prior["testsDigest"]))
            self.assertEqual(self.model.call_count, 3)

    def test_only_observed_document_results_enter_the_conversation(self):
        p = self.fixture(documents.DirectStudio)
        with p.studio():
            self.start(p, document=True)
            self.model.return_value = PROPOSAL | {
                "test": (
                    "import unittest\nfrom delivery_document import ARTIFACT\n"
                    "class Intake(unittest.TestCase):\n"
                    "    def test_batch(self):\n"
                    "        self.assertIn('batch', ARTIFACT)\n"
                ),
                "title": "Check the batch",
                "expected": "The identifier is mentioned.",
                "limitation": "This does not verify the physical label.",
            }, USAGE
            self.observer.return_value = {"original": None, "candidate": [{"name": "Intake.test_batch", "state": "error"}]}
            proposal = p.post(self.route, **self.request)
            p.post(self.authorize, **run(proposal))
            dialogue = self.path + "/conversation"
            after = p.get(dialogue)
            extra = after["sources"][-1]
            self.assertEqual(extra["title"], "Check the batch")
            self.assertIn("Intake.test_batch · Delivery — error", extra["text"])
            for omitted in ("Original", "assertIn", "from delivery_document", self.request["goal"]):
                self.assertNotIn(omitted, extra["text"])
            self.model.return_value = conversation.ANSWER | {"sources": ["C1"]}, USAGE
            body = dict(conversation.ask(after), testsDigest=after["testsDigest"])
            p.post(dialogue, **body)
            draft = p.get(self.route + "?turn=" + body["requestId"])
            self.assertNotIn(extra, draft["context"]["sources"])

    def test_observation_arriving_during_guide_call_discards_stale_answer(self):
        p = self.fixture()
        started, release = Event(), Event()

        def reply(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(8))
            return conversation.ANSWER, USAGE

        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            self.start(p)
            dialogue = self.path + "/conversation"
            first = p.post(self.route, **self.request)
            p.post(self.authorize, **run(first))
            second = plan(p.get(self.preview), self.turn)
            other = p.post(self.route, **second)
            prior = p.get(dialogue)
            question = dict(conversation.ask(prior), testsDigest=prior["testsDigest"])
            self.model.side_effect = reply
            pending = pool.submit(p.post, dialogue, 409, **question)
            try:
                self.assertTrue(started.wait(5))
                current = p.get(dialogue)
                self.assertEqual(current["turns"][-1]["state"], "running")
                self.assertEqual(current["turns"][-1]["testsDigest"], prior["testsDigest"])
                self.assertEqual(p.post(dialogue, **question), current)
                p.post(self.route + "/" + second["requestId"] + "/run", **run(other))
            finally:
                release.set()
            pending.result()
            latest = p.post(dialogue, **question)
            self.assertNotEqual(latest["testsDigest"], prior["testsDigest"])
            turn = latest["turns"][-1]
            self.assertEqual((turn["usage"], turn["state"], turn["answer"]), (USAGE, "failed", None))
            self.assertEqual(turn["testsDigest"], prior["testsDigest"])
            self.assertEqual(turn["testSources"], ["check-" + first["items"][0]["id"]])
            self.assertEqual(self.model.call_count, 3)
