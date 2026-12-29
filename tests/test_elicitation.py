"""Regression checks for interpreting a read-only brief before dispatch."""

from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog/files"))
from elicitation import classify_brief, elicit, verify_model


class BriefTests(unittest.TestCase):
    @patch("elicitation.model_turn", return_value=({"subject": "ci-report", "additionalActions": []}, {}))
    def test_read_only_constraint_and_requested_write(self, model):
        brief = {"outcome": "Summarize the CI result.", "context": "The project CI run.",
                 "constraints": "Do not change project resources.", "acceptance": "Name the observed check and outcome."}
        self.assertEqual(classify_brief("", "", brief)["classification"], "ci-report")
        self.assertNotIn("constraints", model.call_args.args[3])
        self.assertEqual(classify_brief("", "", {**brief, "outcome": "Summarize the CI result and open a Jira ticket."})
                         ["classification"], "unsupported")

    @classmethod
    def setUpClass(cls):
        chart = Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog"
        objects = yaml.safe_load_all(subprocess.check_output([
            "helm", "template", "intake", str(chart), "--set", "workflow.enabled=true,workflow.projectNamespace=intake",
            "--show-only", "templates/project-components.yaml",
        ]))
        cls.catalog = {e["metadata"]["name"]: e for e in objects if e and e["kind"] == "CatalogEntry"}
        for name, entry in cls.catalog.items():
            entry["metadata"].update(uid="test-" + name, generation=1)

    def setUp(self):
        self.entries = deepcopy(self.catalog)
        self.digest = "d" * 64
        self.reference = "ollama://demo-model@sha256:" + self.digest
        model = self.entries["qwen-coder"]["spec"]
        model["reference"] = self.reference
        model["settings"]["model"] = "demo-model"
        self.profile = self.entries["task-elicitor"]["spec"]
        self.entries["clarify-task"]["spec"]["settings"]["instructions"] = "Ask for missing task details."
        self.request = "Write a migration note. The flag changed. Return plain text."
        self.reply = {"brief": {"outcome": [1], "context": [2], "constraints": [3], "acceptance": [1]},
                      "suggestedAcceptance": "Show the before and after flags."}

    def turn(self, spec=None, previous=None, reply=None):
        with patch("elicitation.verify_model", return_value=self.digest), patch(
                "elicitation.model_turn", return_value=(reply if reply is not None else self.reply, {})) as model:
            result = elicit(spec or {"request": self.request}, previous or {}, self.entries, "", "demo-model")
        self.assertIn("Ask for missing task details.", model.call_args_list[0].args[2])
        return result

    def test_suggestion_requires_confirmation_and_preserves_source_words(self):
        result = self.turn()
        self.assertEqual(result["phase"], "AwaitingConfirmation")
        self.assertEqual(result["brief"], {"outcome": "Write a migration note.", "context": "The flag changed.",
                                          "constraints": "Return plain text."})
        self.assertEqual(result["acceptanceProposal"], self.reply["suggestedAcceptance"])
        self.assertEqual(result["elicitor"]["modelDigest"], self.digest)
        self.assertNotIn("confirmedBy", result)

    def test_owner_acceptance_takes_precedence_over_model_suggestion(self):
        request = self.request + " Acceptance: Include one example."
        result = self.turn({"request": request})
        self.assertEqual(result["brief"]["acceptance"], "Include one example.")
        self.assertNotIn("acceptanceProposal", result)

    def test_invalid_citations_do_not_fill_missing_context(self):
        reply = {**self.reply, "brief": {**self.reply["brief"], "context": [0, -1, True, "2", 7]}}
        result = self.turn(reply=reply)
        self.assertEqual(result["phase"], "Clarifying")
        self.assertNotIn("context", result["brief"])
        self.assertNotIn("acceptanceProposal", result)
        self.assertEqual(result["question"]["field"], "context")

    def test_empty_proposal_gets_a_focused_second_turn_before_asking_the_owner(self):
        first = {**self.reply, "suggestedAcceptance": ""}
        second = {"check": "Name the before and after flags."}
        with patch("elicitation.verify_model", return_value=self.digest), patch(
                "elicitation.model_turn", side_effect=[(first, {"inputTokens": 12}), (second, {"inputTokens": 8})]) as chat:
            result = elicit({"request": self.request}, {}, self.entries, "", "demo-model")
        self.assertEqual(result["acceptanceProposal"], second["check"])
        self.assertNotIn("acceptance", result["brief"])
        self.assertEqual(chat.call_args.args[3], result["brief"])
        self.assertEqual(result["elicitor"]["proposalUsage"]["inputTokens"], 8)

    def test_direct_answer_to_acceptance_question_keeps_owners_words(self):
        no_proposal = {**self.reply, "suggestedAcceptance": ""}
        previous = self.turn(reply=no_proposal)
        self.assertEqual(previous["question"]["field"], "acceptance")
        answer = {"questionId": previous["question"]["id"], "answer": "Show both forms."}
        result = self.turn({"request": self.request, "answers": [answer]}, previous)
        self.assertEqual(result["brief"]["acceptance"], answer["answer"])
        self.assertNotIn("acceptanceProposal", result)

    def test_dedicated_model_must_match_project_pin_and_be_enabled(self):
        self.entries["separate"] = self.entries.pop("qwen-coder")
        self.entries["separate"]["metadata"]["name"] = "separate"
        self.profile["components"].remove("qwen-coder")
        self.profile["components"].append("separate")
        self.profile["settings"]["modelEntry"] = "separate"
        pins = self.profile["componentVersions"]
        pins["separate"] = pins.pop("qwen-coder")
        self.assertEqual(self.turn()["elicitor"]["modelEntry"], "separate")
        for active, revision in [(False, "1"), (True, "outdated")]:
            self.entries["separate"]["spec"].update(enabled=active, version=revision)
            with self.assertRaisesRegex(ValueError, "must be enabled"):
                self.turn()

    def test_uses_the_exact_published_composition(self):
        receipt = self.turn()["elicitor"]
        self.assertEqual(receipt["componentVersions"], self.profile["componentVersions"])
        self.assertEqual(receipt["externalTools"], "None")
        self.assertEqual(receipt["components"]["clarify-task"]["uid"], "test-clarify-task")
        self.assertNotIn("instructions", str(receipt))
        self.assertNotIn(self.request, str(receipt))

    def test_incompatible_composition_stops_before_network_access(self):
        def corruptions(profile, harness, skill):
            return {
                "undeclared skill": lambda: profile["components"].remove("clarify-task"),
                "duplicate": lambda: profile["components"].append("clarify-task"),
                "other purpose": lambda: profile["settings"].update(role="Executor"),
                "tool added": lambda: profile["components"].append("read-ci-report"),
                "extra pin": lambda: profile["componentVersions"].update({"read-ci-report": "1"}),
                "wrong type": lambda: skill["spec"].update(category="Tool"),
                "other project": lambda: skill["metadata"].update(namespace="other"),
                "retired": lambda: skill["metadata"].update(deletionTimestamp="2026-12-29T12:00:00Z"),
                "no instructions": lambda: skill["spec"].update(settings={}),
                "wrong capability": lambda: skill["spec"].update(capabilities=["ci.read-report"]),
                "tool access": lambda: harness["settings"].update(externalTools="Any"),
            }

        for name in corruptions(None, None, None):
            entries = deepcopy(self.entries)
            with self.subTest(name=name), patch("elicitation.verify_model") as verify, patch("elicitation.model_turn") as chat:
                corruptions(entries["task-elicitor"]["spec"], entries["elicitation-harness"]["spec"],
                            entries["clarify-task"])[name]()
                with self.assertRaises(ValueError):
                    elicit({"request": self.request}, {}, entries, "", "demo-model")
                verify.assert_not_called()
                chat.assert_not_called()

    def test_digest_check_fails_before_sending_the_task(self):
        def tags(digest):
            return BytesIO(json.dumps({"models": [{"name": "demo-model", "digest": digest}]}).encode())

        with patch("elicitation.urllib.request.urlopen", return_value=tags(self.digest)):
            self.assertEqual(verify_model("http://project", "demo-model", self.reference), self.digest)
        with patch("elicitation.urllib.request.urlopen", return_value=tags("a" * 64)), patch("elicitation.model_turn") as chat:
            with self.assertRaisesRegex(ValueError, "does not serve"):
                elicit({"request": self.request}, {}, self.entries, "http://project", "demo-model")
            chat.assert_not_called()
        with patch("elicitation.urllib.request.urlopen") as endpoint:
            with self.assertRaisesRegex(ValueError, "pinned"):
                verify_model("http://project", "other-model", self.reference)
            endpoint.assert_not_called()


if __name__ == "__main__":
    unittest.main()
