"""The per-verdict breakdown must reconcile with the existing project totals."""

import unittest

from hybridteam_workspace.metrics import receipt_metrics


def delivery(verdict, usage, *, observed=3):
    return {
        "metadata": {"name": "private-task", "generation": 3},
        "status": {"observedGeneration": observed, "evaluation": {"by": "private-owner", "verdict": verdict},
                   "run": {"usage": usage, "model": "private-model"}},
    }


class VerdictTokens(unittest.TestCase):
    def test_current_owner_decisions_only(self):
        tasks = [
            delivery("accepted", {"inputTokens": 10, "outputTokens": 0, "cachedInputTokens": 2}),
            delivery("accepted", {"inputTokens": 3, "outputTokens": True}),
            delivery("needs-work", {"outputTokens": 9, "totalTokens": 99}),
            delivery("accepted", {"inputTokens": 7, "outputTokens": -2}, observed=2),
            delivery(None, {"inputTokens": 5, "outputTokens": 6}),
            delivery("other", {"outputTokens": 4}),
        ]
        metric = "hybridteam_delivery_tokens"
        text = receipt_metrics(tasks)
        self.assertIn(f"# HELP {metric} ", text)
        self.assertIn(f"# TYPE {metric} gauge\n", text)
        self.assertCountEqual([row for row in text.splitlines() if row.startswith(metric + "{")], [
            metric + '{verdict="accepted",direction="input"} 13',
            metric + '{verdict="accepted",direction="output"} 0',
            metric + '{verdict="needs-work",direction="output"} 9',
            metric + '{verdict="unreported",direction="input"} 12',
            metric + '{verdict="unreported",direction="output"} 10',
        ])
        self.assertIn('model="private-model",direction="input"} 25\n', text)
        self.assertIn('model="private-model",direction="output"} 19\n', text)
        self.assertNotIn(metric + "{", receipt_metrics([delivery("accepted", {})]))
