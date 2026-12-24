"""Independent acceptance check. Only the target module enters the sandbox with this test."""

import unittest

from hybridteam_workspace.metrics import receipt_metrics


def timed(verdict, end, generation=4):
    return {
        "metadata": {"generation": 4},
        "status": {
            "startedAt": "2026-12-24T01:00:00Z",
            "finishedAt": end,
            "observedGeneration": generation,
            "evaluation": {"verdict": verdict},
            "run": {"durationMs": 8888},
        },
    }


class Duration(unittest.TestCase):
    def test_elapsed(self):
        data = [
            timed("accepted", "2026-12-24T01:00:01.2518Z"),
            timed("accepted", "2026-12-24T01:00:00.0009Z"),
            timed("accepted", "2026-12-24T01:00:00.751Z"),
            timed("needs-work", "2026-12-24T02:00:00+01:00"),
            timed("accepted", "2026-12-24T01:00:03.090Z", 3),
            timed("needs-work", "2026-12-24T00:59:00Z"),
            timed("needs-work", None),
        ]
        name = "hybridteam_delivery_duration_seconds"
        lines = receipt_metrics(iter(data)).splitlines()
        self.assertEqual(sum(x.startswith("# HELP " + name + " ") for x in lines), 1)
        self.assertEqual(lines.count("# TYPE " + name + " gauge"), 1)
        self.assertCountEqual(
            [x for x in lines if x.startswith(name)],
            [
                name + '{verdict="accepted"} 2.002',
                name + '{verdict="needs-work"} 0.000',
                name + '{verdict="unreported"} 3.090',
            ],
        )
        self.assertIn("hybridteam_recorded_run_duration_seconds 5.092", lines)
        self.assertNotIn(name, receipt_metrics(data[-2:]))
        self.assertNotIn(name, receipt_metrics([]))
