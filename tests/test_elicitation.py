"""Regression checks for interpreting a read-only brief before dispatch."""

from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog/files"))
from elicitation import classify_brief, elicit


class BriefTests(unittest.TestCase):
    @patch("elicitation.model_turn", return_value=({"subject": "ci-report", "additionalActions": []}, {}))
    def test_read_only_constraint_and_requested_write(self, model):
        brief = {"outcome": "Summarize the CI result.", "context": "The project CI run.",
                 "constraints": "Do not change project resources.", "acceptance": "Name the observed check and outcome."}
        self.assertEqual(classify_brief("", "", brief)["classification"], "ci-report")
        self.assertNotIn("constraints", model.call_args.args[3])
        self.assertEqual(classify_brief("", "", {**brief, "outcome": "Summarize the CI result and open a Jira ticket."})
                         ["classification"], "unsupported")

    def test_unsupported_quote_does_not_fill_a_missing_requirement(self):
        entries = {name: {"spec": {"enabled": True, "version": "1", "settings": {}}}
                   for name in ("task-elicitor", "qwen-coder", "elicitation-harness", "clarify-task")}
        entries["qwen-coder"]["spec"]["settings"]["model"] = "demo-model"
        entries["task-elicitor"]["spec"]["componentVersions"] = {name: "1" for name in entries if name != "task-elicitor"}
        entries["clarify-task"]["spec"]["settings"]["instructions"] = "Ask for missing task details."
        reply = {"brief": {"context": {"summary": "Run 4821", "quote": "ci-run-4821"}},
                 "classification": "ci-report", "question": "Which report should I read?"}
        with patch("elicitation.model_turn", return_value=(reply, {"model": "demo-model"})) as model:
            result = elicit({"request": "Help with today's build."}, {}, entries, "", "demo-model")
        self.assertNotIn("context", result["brief"])
        self.assertEqual(result["phase"], "Clarifying")
        self.assertIn("Ask for missing task details.", model.call_args.args[2])


if __name__ == "__main__":
    unittest.main()
