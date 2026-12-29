"""A requested model is not evidence of the route taken by a provider."""

import unittest

from hybridteam_workspace.metrics import usage_receipts


class ModelSource(unittest.TestCase):
    def row(self, **run):
        task = {"status": {"run": {"modelProvider": "Codex", **run}}}
        return usage_receipts([task])[0]

    def test_operator_can_identify_a_requested_model(self):
        row = self.row(model="gpt-6.3-astra", modelSource="requested", usage={"inputTokens": 0})
        self.assertEqual(row.get("modelSource"), "requested")
        self.assertEqual(row["model"], "gpt-6.3-astra")
        self.assertEqual(row["inputTokens"], 0)

    def test_do_not_invent_routing_or_copy_free_text(self):
        for source in [None, "logged in", "reported", "REQUESTED", ["requested"]]:
            self.assertNotIn("modelSource", self.row(model="demo", modelSource=source))
        for model in [None, "unknown", "a secret", "https://invalid.example", ["demo"]]:
            self.assertNotIn("modelSource", self.row(model=model, modelSource="requested"))
        self.assertNotIn("modelSource", self.row(model="demo"))
