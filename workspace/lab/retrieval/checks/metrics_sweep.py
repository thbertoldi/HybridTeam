"""Secondary check. The replay tool supplies BASELINE, NAME and METRIC in the isolated runner."""

import types
import unittest

from check import BASELINE, METRIC, NAME
from hybridteam_workspace.metrics import receipt_metrics, usage_receipts


class Compatibility(unittest.TestCase):
    def test_cross_product(self):
        old = types.ModuleType("old")
        # Only the pinned, trusted module, inside the same networkless sandbox.
        exec(compile(BASELINE, "<base>", "exec"), old.__dict__)  # noqa: S102
        rows = []
        expected = {}
        for verdict in ("accepted", "needs-work", None, "ignored"):
            for generation in (5, 4, True):
                for duration in (-1, 0, 1, 3004):
                    for cached in (None, -1, 0, 1, 13, 14, True, 0.0):
                        end = {
                            -1: "2026-01-01T09:59:59Z",
                            0: "2026-01-01T12:00:00+02:00",
                            1: "2026-01-01T10:00:00.0019Z",
                            3004: "2026-01-01T10:00:03.004Z",
                        }[duration]
                        rows.append(
                            {
                                "metadata": {"name": "example", "generation": 5},
                                "status": {
                                    "observedGeneration": generation,
                                    "evaluation": {"verdict": verdict},
                                    "startedAt": "2026-01-01T10:00:00Z",
                                    "finishedAt": end,
                                    "run": {
                                        "model": "one",
                                        "usage": {
                                            "inputTokens": 13,
                                            "cachedInputTokens": cached,
                                        },
                                        "toolCalls": [{"name": "read_ci_report"}],
                                    },
                                },
                            }
                        )
                        key = (
                            verdict
                            if generation == 5 and verdict in ("accepted", "needs-work")
                            else "unreported"
                        )
                        value = duration if NAME == "duration" else cached
                        if (
                            type(value) is int
                            and value >= 0
                            and (NAME == "duration" or value <= 13)
                        ):
                            expected[key] = expected.get(key, 0) + value
        self.assertEqual(len(rows), 384)
        self.assertEqual(old.usage_receipts(rows), usage_receipts(rows))
        lines = receipt_metrics(iter(rows)).splitlines(keepends=True)
        legacy = "".join(x for x in lines if METRIC not in x)
        self.assertEqual(legacy, old.receipt_metrics(rows))
        samples = []
        for key, value in expected.items():
            amount = (
                f"{value // 1000}.{value % 1000:03d}"
                if NAME == "duration"
                else str(value)
            )
            samples.append(METRIC + '{verdict="' + key + '"} ' + amount + "\n")
        self.assertCountEqual([x for x in lines if x.startswith(METRIC)], samples)
