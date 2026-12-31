"""Distinguish an attempted model call from the token readings on retained receipts."""

import unittest
from copy import deepcopy

from hybridteam_workspace import metrics


class KubernetesModelUsage(unittest.TestCase):
    def test_c1_failed_before_call_or_without_a_measurement(self):
        for attempted, expected in ((False, "not-attempted"), (True, "unreported")):
            job = {"name": "private-agent", "pod": "private-pod", "cleaned": True,
                   "started": "2026-12-01T08:00:00Z", "finished": "2026-12-01T08:00:01.250Z"}
            run = {"workerPool": "Kubernetes", "kubernetes": {
                "jobs": [job, {"uid": "private-job"}], "modelAttempted": attempted,
                "namespace": "private-namespace", "target": "private-target",
            }}
            task = {"metadata": {"name": "trial"}, "status": {"phase": "Failed", "run": run}}
            before = deepcopy(task)
            row, = metrics.usage_receipts([task])
            summary = row.get("kubernetes", {})
            self.assertIs(summary.get("modelAttempted"), attempted)
            self.assertEqual(summary, {"jobs": 2, "timedJobs": 1, "jobMs": 1250, "cleanedJobs": 1,
                                       "modelAttempted": attempted, "usageStatus": expected})
            self.assertEqual((row["inputTokens"], row["outputTokens"]), (None, None))
            self.assertNotIn("private-", str(row))
            self.assertNotIn("cost", row)
            self.assertEqual(task, before)

    def test_c1_empty_usage_never_implies_zero_or_a_successful_call(self):
        for usage in ({}, None, {"cachedInputTokens": 5}, {"inputTokens": True, "outputTokens": -1}):
            run = {"usage": usage, "kubernetes": {"jobs": [{}], "modelAttempted": True}}
            row, = metrics.usage_receipts([{"status": {"phase": "Succeeded", "run": run}}])
            self.assertEqual(row.get("kubernetes", {}).get("usageStatus"), "unreported")
            self.assertEqual((row["inputTokens"], row["outputTokens"]), (None, None))
            self.assertNotIn("cachedInputTokens", row)

    def test_c2_measurements_use_valid_directions_even_on_a_failed_run(self):
        readings = [
            ({"inputTokens": 0}, "partial", 0, None, None),
            ({"outputTokens": 0}, "partial", None, 0, None),
            ({"inputTokens": 8, "cachedInputTokens": 7}, "partial", 8, None, 7),
            ({"inputTokens": False, "outputTokens": 4}, "partial", None, 4, None),
            ({"inputTokens": 7, "outputTokens": "0"}, "partial", 7, None, None),
            ({"inputTokens": 0, "outputTokens": 0, "cachedInputTokens": 0}, "complete", 0, 0, 0),
            ({"inputTokens": 9, "outputTokens": 2, "cachedInputTokens": 5}, "complete", 9, 2, 5),
        ]
        for usage, expected, incoming, outgoing, cached in readings:
            run = {"kubernetes": {"jobs": [{}], "modelAttempted": True}, "usage": usage}
            row, = metrics.usage_receipts([{"status": {"phase": "Failed", "run": run}}])
            summary = row.get("kubernetes", {})
            self.assertEqual(summary.get("usageStatus"), expected)
            self.assertIs(summary.get("modelAttempted"), True)
            self.assertEqual((row["inputTokens"], row["outputTokens"]), (incoming, outgoing))
            self.assertEqual(row.get("cachedInputTokens"), cached)

    def test_c3_contradictory_readings_have_no_status(self):
        for usage, counts in (({"outputTokens": 0}, (None, 0)), ({"inputTokens": 7, "outputTokens": 1}, (7, 1))):
            run = {"usage": usage, "kubernetes": {"jobs": [{}], "modelAttempted": False}}
            row, = metrics.usage_receipts([{"status": {"run": run}}])
            summary = row.get("kubernetes", {})
            self.assertIs(summary.get("modelAttempted"), False)
            self.assertNotIn("usageStatus", summary)
            self.assertEqual((row["inputTokens"], row["outputTokens"]), counts)

    def test_c3_legacy_or_non_boolean_signal_keeps_only_the_job_summary(self):
        for fields in ({}, {"modelAttempted": 0}, {"modelAttempted": 1},
                       {"modelAttempted": "false"}, {"modelAttempted": None}):
            run = {"usage": {"inputTokens": 0}, "kubernetes": {
                "jobs": [{"cleaned": True}], "usageStatus": "complete", **fields,
            }}
            row, = metrics.usage_receipts([{"status": {"run": run}}])
            self.assertEqual(row.get("kubernetes"), {"jobs": 1, "timedJobs": 0, "jobMs": None, "cleanedJobs": 1})
            self.assertNotIn("modelAttempted", row)
            self.assertNotIn("usageStatus", row)

    def test_c3_local_and_invalid_receipts_cannot_imply_a_cluster_call(self):
        for fields in ({}, {"kubernetes": {"modelAttempted": True, "jobs": []}},
                       {"kubernetes": {"modelAttempted": False, "jobs": [{}, None]}},
                       {"kubernetes": {"modelAttempted": True, "jobs": "invalid"}}):
            run = {"usage": {"outputTokens": 3}, **fields}
            row, = metrics.usage_receipts([{"status": {"run": run}}])
            self.assertEqual(row["outputTokens"], 3)
            self.assertNotIn("kubernetes", row)
            self.assertNotIn("usageStatus", row)
            self.assertNotIn("modelAttempted", row)
