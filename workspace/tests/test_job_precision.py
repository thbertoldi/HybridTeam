"""Aggregation preserves short intervals across jobs and receipts."""

import unittest

from hybridteam_workspace.metrics import receipt_metrics, usage_receipts


class JobPrecision(unittest.TestCase):
    def test_fractional_milliseconds_are_summed_before_display_rounding(self):
        interval = {"started": "2026-04-01T10:00:00Z", "finished": "2026-04-01T10:00:00.000750Z"}

        def task(count):
            return {"status": {"phase": "Succeeded", "run": {"kubernetes": {"jobs": [interval] * count}}}}

        record = usage_receipts([task(2)])[0]["kubernetes"]
        self.assertEqual(record, {"jobs": 2, "timedJobs": 2, "jobMs": 1, "cleanedJobs": 0})
        for tasks in ([task(1), task(1)], [task(2)]):
            metrics = receipt_metrics(tasks)
            seconds = [s for s in metrics.splitlines() if s.startswith("hybridteam_kubernetes_job_seconds ")]
            self.assertEqual(len(seconds), 1)
            self.assertEqual(float(seconds[0].split()[1]), .0015)
