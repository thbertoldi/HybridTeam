"""Regression check for a model reporting reuse of part of its input."""

import unittest

from hybridteam_workspace.metrics import receipt_metrics, usage_receipts


def sample(count, total=10):
    run = {"usage": {"inputTokens": total, "cachedInputTokens": count, "outputTokens": 1},
           "modelProvider": "OpenAI", "model": "sample"}
    return {"status": {"run": run}}


class CacheAccounting(unittest.TestCase):
    def test_cache_is_a_subset_and_never_an_extra_charge(self):
        tasks = [sample(2), sample(0), sample(10)]
        self.assertEqual([r.get("cachedInputTokens") for r in usage_receipts(tasks)], [2, 0, 10])
        metric = 'hybridteam_recorded_cached_input_tokens{provider="OpenAI",model="sample"}'
        snapshot = receipt_metrics(tasks)
        self.assertIn(f"{metric} 12\n", snapshot)
        self.assertIn('model="sample",direction="input"} 30\n', snapshot)
        self.assertIn('model="sample",direction="output"} 3\n', snapshot)
        self.assertIn('hybridteam_run_receipts{usage="complete"} 3\n', snapshot)
        self.assertIn(f"{metric} 0\n", receipt_metrics([sample(0)]))
        for count, total in ((11, 10), (-1, 10), (None, 10), (True, 10), ("1", 10), (0, True), (0, None)):
            invalid = [sample(count, total)]
            self.assertNotIn("cachedInputTokens", usage_receipts(invalid)[0])
            self.assertNotIn("hybridteam_recorded_cached_input_tokens", receipt_metrics(invalid))
        legacy = sample(0)
        del legacy["status"]["run"]["usage"]["cachedInputTokens"]
        self.assertNotIn("cachedInputTokens", usage_receipts([legacy])[0])
        self.assertNotIn("hybridteam_recorded_cached_input_tokens", receipt_metrics([legacy]))
