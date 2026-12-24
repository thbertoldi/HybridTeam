"""Independent checks for cache coverage and attribution by verdict."""

import unittest

from hybridteam_workspace.metrics import receipt_metrics


def cached(verdict, count, generation=2, n=10):
    return {
        "metadata": {"generation": 2},
        "status": {
            "evaluation": {"verdict": verdict},
            "observedGeneration": generation,
            "run": {"usage": {"inputTokens": n, "cachedInputTokens": count}},
        },
    }


class Cache(unittest.TestCase):
    def test_cache(self):
        data = [
            cached("accepted", 3),
            cached("accepted", 10),
            cached("needs-work", 0, n=0),
            cached("accepted", 2, generation=1),
            cached("other", 1),
        ]
        bad = [cached("accepted", value) for value in (True, -1, 11, "3", None, 2.5)]
        bad.extend([cached("needs-work", 1, n=True), cached("needs-work", 0, n=None)])
        name = "hybridteam_delivery_cached_input_tokens"
        lines = receipt_metrics(iter(data + bad)).splitlines()
        self.assertEqual(sum(x.startswith("# HELP " + name + " ") for x in lines), 1)
        self.assertEqual(lines.count("# TYPE " + name + " gauge"), 1)
        self.assertCountEqual(
            [x for x in lines if x.startswith(name)],
            [
                name + '{verdict="accepted"} 13',
                name + '{verdict="needs-work"} 0',
                name + '{verdict="unreported"} 3',
            ],
        )
        self.assertIn(
            'hybridteam_recorded_cached_input_tokens{provider="unknown",model="unknown"} 16',
            lines,
        )
        self.assertNotIn(name, receipt_metrics(bad))
        self.assertNotIn(name, receipt_metrics([]))
