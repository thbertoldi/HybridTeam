"""Retain Job timing and token measurements independently of the task outcome."""

import re
import unittest

from hybridteam_workspace import metrics


class KubernetesCrossPhaseTests(unittest.TestCase):
    def test_failed_delivery_still_counts_measured_job_time(self):
        job = {"started": "2026-01-01T00:00:00Z", "finished": "2026-01-01T00:00:01.250Z"}
        task = {"status": {"phase": "Failed", "run": {"kubernetes": {"jobs": [job]}}}}
        rows = re.findall(
            r"(?m)^hybridteam_kubernetes_(job_seconds|jobs_timed)[ \t]+(\S+)",
            metrics.receipt_metrics([task]),
        )
        self.assertCountEqual(
            [(name, float(value)) for name, value in rows],
            [("job_seconds", 1.25), ("jobs_timed", 1)],
        )

    def test_mixed_deliveries_keep_their_own_model_usage_status(self):
        cases = [
            ("zero", "Succeeded", True, {"inputTokens": 0, "outputTokens": 0}),
            ("one-direction", "Succeeded", True, {"outputTokens": 2}),
            ("missing", "Failed", True, {}),
            ("interrupted", "Failed", False, {}),
        ]
        tasks = []
        for name, phase, attempted, usage in cases:
            run = {"kubernetes": {"jobs": [{}], "modelAttempted": attempted}, "usage": usage}
            tasks.append({"metadata": {"name": name}, "status": {"phase": phase, "run": run}})
        rows = metrics.usage_receipts(tasks)
        self.assertCountEqual(
            [(row["task"], row.get("kubernetes", {}).get("usageStatus")) for row in rows],
            [
                ("zero", "complete"),
                ("one-direction", "partial"),
                ("missing", "unreported"),
                ("interrupted", "not-attempted"),
            ],
        )
