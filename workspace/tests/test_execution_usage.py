"""Show actual Kubernetes work without treating elapsed Job time as a price or exposing identifiers."""

import unittest
from copy import deepcopy

from hybridteam_workspace.metrics import usage_receipts


def sample(*jobs):
    return {
        "metadata": {"name": "receipt", "generation": 2},
        "status": {
            "phase": "Succeeded", "observedGeneration": 2,
            "startedAt": "2026-10-10T18:00:00Z", "finishedAt": "2026-10-10T18:00:10Z",
            "run": {
                "usage": {"inputTokens": 310, "outputTokens": 50},
                "kubernetes": {"namespace": "private", "target": "private", "jobs": list(jobs)},
            },
        },
    }


class KubernetesUsage(unittest.TestCase):
    def test_c1_show_work_in_overlapping_jobs_without_changing_total_duration(self):
        task = sample(
            {"version": "agent", "started": "2026-10-10T18:00:00Z", "finished": "2026-10-10T18:00:09Z",
             "cleaned": True, "name": "private-agent", "uid": "private-id"},
            {"version": "original", "started": "2026-10-10T15:00:01-03:00", "finished": "2026-10-10T18:00:02.50Z",
             "cleaned": False, "pod": "private-original"},
            {"version": "candidate", "started": "2026-10-10T18:00:05Z", "finished": "2026-10-10T18:00:06Z",
             "cleaned": True, "serviceAccount": "private-check"},
        )
        before = deepcopy(task)
        row, = usage_receipts([task])
        self.assertEqual(row.get("kubernetes"), {"jobs": 3, "timedJobs": 3, "jobMs": 11500, "cleanedJobs": 2})
        self.assertEqual((row["durationMs"], row["inputTokens"], row["outputTokens"]), (10000, 310, 50))
        self.assertNotIn("private", str(row))
        self.assertEqual(task, before)

    def test_c2_preserve_partial_measurements_true_zero_and_unknowns(self):
        instant = "2026-10-10T18:00:01Z"
        for jobs, count, ms in [
            ([{"started": instant, "finished": instant, "cleaned": 1}, {"started": instant}], 1, 0),
            ([{"started": instant, "finished": "2026-10-10T18:00:03Z"}, {"started": "bad"}], 1, 2000),
            ([{"started": instant, "finished": "2026-10-10T18:00:00Z"}, {"finished": instant},
              {"started": "2026-10-10T12:00:00", "finished": instant}], 0, None),
        ]:
            row, = usage_receipts([sample(*jobs)])
            self.assertEqual(row.get("kubernetes"),
                             {"jobs": len(jobs), "timedJobs": count, "jobMs": ms, "cleanedJobs": 0})
        for malformed in (None, {}, {"jobs": "bad"}, {"jobs": []}, {"jobs": [{}, None]}, {"jobs": [True]}):
            data = sample()
            data["status"]["run"]["kubernetes"] = malformed
            row, = usage_receipts([data])
            self.assertNotIn("kubernetes", row)
        local = sample()
        del local["status"]["run"]["kubernetes"]
        self.assertNotIn("kubernetes", usage_receipts([local])[0])
