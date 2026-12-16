import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace.app import create_app
from hybridteam_workspace.metrics import receipt_metrics, token_samples, usage_receipts


class ReceiptMetricsTest(unittest.TestCase):
    def test_elapsed_time_uses_only_ordered_zoned_status_timestamps(self):
        end = "2026-03-01T00:00:00Z"
        for start, finish, expected in (
            ("2026-02-28T23:59:59.999Z", end, 1),
            ("2026-02-28T23:59:59.999999Z", end, 0),
            ("2026-03-01T02:00:00+02:00", end, 0),
            ("2024-02-28T23:59:59Z", "2024-03-01T00:00:00.234999Z", 86401234),
            ("2026-02-28T23:59:59-01:00", end, None),
            ("2026-02-29T23:59:59Z", end, None),
            ("2026-02-28T23:59:59", end, None),
            (end, "2026-03-01T00:00:01", None),
            (end, "2026-03-01T00:00:02+00:75", None),
            (end, "invalid", None), ([], end, None), (None, end, None), (end, None, None),
        ):
            with self.subTest(start=start, finish=finish):
                task = {"status": {"startedAt": start, "finishedAt": finish,
                                   "run": {"durationMs": 42, "startedAt": end, "finishedAt": end}}}
                row, = usage_receipts([task])
                self.assertEqual(row["durationMs"], expected)
                if expected is not None:
                    self.assertIs(type(row["durationMs"]), int)

    def test_only_current_delivery_verdict_is_reported(self):
        for generation, observed, evaluation in (
            (3, 2, {"verdict": "accepted"}), (1, 2, {"verdict": "needs-work"}),
            (None, None, {"verdict": "accepted"}), (0, 0, {"verdict": "accepted"}),
            (True, 1, {"verdict": "accepted"}), (1, True, {"verdict": "accepted"}),
            ("2", "2", {"verdict": "accepted"}), (2, 2, {"verdict": "approved"}),
            (2, 2, {"verdict": []}), (2, 2, []), (2, 2, None),
        ):
            with self.subTest(generation=generation, observed=observed, evaluation=evaluation):
                task = {"metadata": {"name": "private-task", "generation": generation},
                        "spec": {"evaluation": {"verdict": "accepted"}},
                        "status": {"phase": "Succeeded", "observedGeneration": observed,
                                   "evaluation": evaluation, "run": {"result": "private-output"}}}
                self.assertIsNone(usage_receipts([task])[0]["evaluation"])
                text = receipt_metrics([task])
                self.assertIn('hybridteam_delivery_evaluations{verdict="unreported"} 1\n', text)
                self.assertNotIn("private", text)

    def test_no_duration_sample_until_at_least_one_known_run_including_zero(self):
        timestamp = "2026-03-01T00:00:00Z"
        legacy = {"status": {"run": {"state": "done"}}}
        for tasks in ([], [legacy]):
            text = receipt_metrics(tasks)
            self.assertNotIn("\nhybridteam_recorded_run_duration_seconds ", text)
            self.assertIn('hybridteam_run_duration_receipts{duration="known"} 0\n', text)
            self.assertIn(f'hybridteam_run_duration_receipts{{duration="unknown"}} {len(tasks)}\n', text)
            for family in ("recorded_run_duration_seconds", "run_duration_receipts", "delivery_evaluations"):
                self.assertIn(f"# TYPE hybridteam_{family} gauge\n", text)
        zero = {"status": {"run": {"state": "done"}, "startedAt": timestamp, "finishedAt": timestamp}}
        text = receipt_metrics([legacy, zero, {"status": {"startedAt": timestamp, "finishedAt": timestamp}}])
        self.assertIn("hybridteam_recorded_run_duration_seconds 0.000\n", text)
        self.assertIn('hybridteam_run_duration_receipts{duration="known"} 1\n', text)
        self.assertIn('hybridteam_run_duration_receipts{duration="unknown"} 1\n', text)

    def test_reports_zero_and_excludes_overlapping_totals_and_invalid_counts(self):
        self.assertEqual(
            token_samples({"usage": {"inputTokens": 7, "outputTokens": 0, "totalTokens": 7}}),
            [("input", 7), ("output", 0)],
        )
        for value in (None, True, False, 1.25, "8", -1):
            with self.subTest(value=value):
                self.assertEqual(
                    token_samples({"usage": {"inputTokens": value, "outputTokens": 0}}), [("output", 0)]
                )
        for missing in ({}, {"usage": None}, {"usage": []}):
            self.assertEqual(token_samples(missing), [])

    def test_snapshot_uses_retained_receipts_and_observed_calls_only(self):
        run = {
            "modelProvider": "Ollama",
            "model": "team-model",
            "usage": {"inputTokens": 4, "outputTokens": 0},
            "toolCalls": [{"name": 'read"report'}, {"name": 'read"report'}],
            "result": "private artifact",
        }
        tasks = [
            {"status": {"phase": "Failed", "run": run}},
            {"status": {"run": {**run, "usage": {"inputTokens": 2}, "toolCalls": []}}},
            {"status": {"run": {"state": "FAILED"}}},
            {"status": {"plan": {"tools": ["planned-only"]}}},
            {},
        ]
        snapshot = receipt_metrics(tasks)
        for level in ("complete", "partial", "unreported"):
            self.assertIn(f'hybridteam_run_receipts{{usage="{level}"}} 1\n', snapshot)
        self.assertIn('model="team-model",direction="input"} 6\n', snapshot)
        self.assertIn('model="team-model",direction="output"} 0\n', snapshot)
        self.assertIn('hybridteam_observed_tool_calls{tool="read\\"report"} 2\n', snapshot)
        self.assertNotIn("planned-only", snapshot)
        self.assertNotIn("private artifact", snapshot)
        self.assertTrue(snapshot.endswith("\n"))
        self.assertNotIn('direction="input"', receipt_metrics([]))

    def test_catalog_only_user_cannot_read_project_metrics(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        sources = directory / "sources.json"
        sources.write_text('{"sites":[]}')
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "HT_CLUSTER": "demo",
                    "HT_NAMESPACE": "engineering",
                    "HT_ORIGIN": "http://testserver",
                    "HT_RANCHER_API": "https://rancher.example.test",
                    "HT_DATA": str(directory),
                    "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
                    "HT_SOURCES": str(sources),
                    "HT_STATIC": str(directory),
                },
            )
        )
        rancher = self.enterContext(patch("hybridteam_workspace.app.Rancher")).return_value
        rancher.login.return_value = "test-token"
        rancher.who.return_value = "catalog-reader"
        rancher.permitted.side_effect = lambda token, verb, kind: kind == "catalogentries"
        rancher.require.side_effect = HTTPException(403, "Reading project tasks is required.")
        self.enterContext(patch("hybridteam_workspace.app.Scheduler.serve"))
        client = self.enterContext(TestClient(create_app()))
        self.assertEqual(client.get("/api/metrics").status_code, 401)
        login = client.post(
            "/api/login",
            json={"username": "fixture", "password": "fixture"},
            headers={"Origin": "http://testserver", "X-HybridTeam-Workspace": "1"},
        )
        self.assertEqual(login.status_code, 200)
        self.assertEqual(client.get("/api/metrics").status_code, 403)
        rancher.require.assert_called_once_with("test-token", "list", "engineeringtasks")
        rancher.items.assert_not_called()
