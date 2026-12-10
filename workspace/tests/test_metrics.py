import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace.app import create_app
from hybridteam_workspace.metrics import receipt_metrics, token_samples


class ReceiptMetricsTest(unittest.TestCase):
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
