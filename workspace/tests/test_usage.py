"""Offline checks for the Studio usage API and its Prometheus counterpart."""

import json
import os
import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace.app import create_app
from hybridteam_workspace.metrics import receipt_metrics, usage_receipts

SAMPLE = Path(__file__).resolve().parents[2] / "docs/examples/usage-reader-receipt.json"


class UsageAPITest(unittest.TestCase):
    def setUp(self):
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        sources = directory / "sources.json"
        sources.write_text('{"sites":[]}')
        self.enterContext(patch.dict(os.environ, {
            "HT_CLUSTER": "fixture", "HT_NAMESPACE": "project", "HT_ORIGIN": "http://testserver",
            "HT_RANCHER_API": "https://rancher.example.test", "HT_DATA": str(directory),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(), "HT_SOURCES": str(sources),
            "HT_STATIC": str(directory),
        }))
        self.rancher = self.enterContext(patch("hybridteam_workspace.app.Rancher")).return_value
        self.rancher.login.return_value = "caller-token"
        self.rancher.who.return_value = "fixture-reader"
        self.rancher.permitted.return_value = True
        self.enterContext(patch("hybridteam_workspace.app.Scheduler.serve"))
        self.client = self.enterContext(TestClient(create_app()))

    def login(self):
        response = self.client.post(
            "/api/login", json={"username": "fixture", "password": "fixture"},
            headers={"Origin": "http://testserver", "X-HybridTeam-Workspace": "1"},
        )
        self.assertEqual(response.status_code, 200)

    def test_no_session_or_catalog_only_access_cannot_list_receipts(self):
        self.assertEqual(self.client.get("/api/usage").status_code, 401)
        self.rancher.permitted.side_effect = lambda token, verb, kind: kind == "catalogentries"
        self.rancher.require.side_effect = HTTPException(403, "Task access required.")
        self.login()
        self.assertEqual(self.client.get("/api/usage").status_code, 403)
        self.rancher.require.assert_called_once_with("caller-token", "list", "engineeringtasks")
        self.rancher.items.assert_not_called()

    def test_empty_snapshot_and_revoked_list_permission(self):
        self.login()
        self.rancher.items.return_value = []
        response = self.client.get("/api/usage?namespace=other")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.json(), {"receipts": []})
        self.rancher.require.assert_called_once_with("caller-token", "list", "engineeringtasks")
        self.rancher.items.assert_called_once_with("caller-token", "engineeringtasks")
        self.rancher.items.side_effect = HTTPException(403, "Revoked.")
        self.assertEqual(self.client.get("/api/usage").status_code, 403)

    def test_only_recorded_elicitation_turns_survive_before_and_after_dispatch(self):
        self.login()
        question = {"result": "question", "model": "private", "referenceDigest": "private",
                    "usage": {"inputTokens": 40, "cachedInputTokens": 30, "outputTokens": 0}}
        draft = {"result": "draft", "inputDigest": "private", "usage": {"inputTokens": 0, "cachedInputTokens": 0}}
        status = {"phase": "AwaitingConfirmation", "dialogue": [{"text": "private"}],
                  "elicitationTurns": [question, draft], "elicitor": draft}
        self.rancher.items.return_value = [{"metadata": {"name": "task-1"}, "status": status}]
        expected = [
            {"task": "task-1", "turn": 1, "result": "question", "inputTokens": 40,
             "cachedInputTokens": 30, "outputTokens": 0},
            {"task": "task-1", "turn": 2, "result": "draft", "inputTokens": 0,
             "cachedInputTokens": 0, "outputTokens": None},
        ]
        self.assertEqual(self.client.get("/api/usage").json(), {"receipts": [], "elicitation": expected})
        self.assertEqual(self.client.get("/api/metrics").text, receipt_metrics([]))
        status.update(phase="Succeeded", run={"usage": {"inputTokens": 2, "outputTokens": 3}})
        snapshot = self.client.get("/api/usage").json()
        self.assertEqual(snapshot["elicitation"], expected)
        self.assertEqual(snapshot["receipts"][0]["inputTokens"], 2)
        self.assertNotIn("private", json.dumps(snapshot))

    def test_legacy_or_malformed_turns_never_supply_inferred_tokens(self):
        self.login()
        status = {"elicitor": {"usage": {"inputTokens": 99}}, "elicitationTurns": "private"}
        self.rancher.items.return_value = [{"metadata": {"name": "private note"}, "status": status}]
        self.assertEqual(self.client.get("/api/usage").json(), {"receipts": []})
        status["elicitationTurns"] = [
            {"result": "question"}, None, {"result": "private", "usage": {"inputTokens": False, "outputTokens": -1}},
            {"usage": {"cachedInputTokens": 9, "inputTokens": 8, "outputTokens": "7"}}
        ]
        self.assertEqual(self.client.get("/api/usage").json(), {"receipts": [], "elicitation": [
            {"task": "unknown", "turn": 1, "result": "question", "inputTokens": None, "outputTokens": None},
            {"task": "unknown", "turn": 3, "result": None, "inputTokens": None, "outputTokens": None},
            {"task": "unknown", "turn": 4, "result": None, "inputTokens": 8, "outputTokens": None},
        ]})

    def test_example_receipt_and_private_fields(self):
        self.login()
        sample = json.loads(SAMPLE.read_text())
        sample["status"]["run"].update(actor="private", sessionId="private", modelEndpoint="https://private")
        earlier = "2026-12-01T12:00:00+03:00"
        later = "2026-12-01T10:00:00Z"
        run = {"modelProvider": "Ollama", "model": "vendor/model:tag", "agent": "private-runtime",
               "usage": {"inputTokens": 0, "totalTokens": 42}, "result": "private", "prompt": "private",
               "toolCalls": [{"name": "read_ci_report", "arguments": {"private": "value"}},
                             {"name": "read_ci_report", "id": "private"}]}
        self.rancher.items.return_value = [
            sample,
            {"metadata": {"name": "early"}, "status": {"run": {"state": "done"}, "finishedAt": earlier}},
            {"metadata": {"name": "late", "generation": 2}, "spec": {"requestedBy": "private", "request": "private"},
             "status": {"phase": "Failed", "plan": {"agent": "ci-reader"}, "run": run, "finishedAt": later,
                        "startedAt": "2026-12-01T06:59:58.765-03:00", "observedGeneration": 2,
                        "evaluation": {"verdict": "needs-work", "by": "private", "comment": "private"}}},
        ]
        response = self.client.get("/api/usage")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"receipts": [
            {"task": "late", "agent": "ci-reader", "phase": "Failed", "provider": "Ollama",
             "model": "vendor/model:tag", "inputTokens": 0, "outputTokens": None,
             "tools": [{"name": "read_ci_report", "count": 2}], "finishedAt": later,
             "durationMs": 1235, "evaluation": "needs-work"},
            {"task": "early", "agent": "unknown", "phase": "unknown", "provider": "unknown",
             "model": "unknown", "inputTokens": None, "outputTokens": None, "tools": [], "finishedAt": earlier,
             "durationMs": None, "evaluation": None},
            {"task": "unknown", "agent": "engineering-executor", "phase": "Succeeded", "provider": "Ollama",
             "model": "qwen2.5-coder:7b", "inputTokens": 512, "outputTokens": 109, "cachedInputTokens": 0, "tools": [], "finishedAt": None,
             "durationMs": None, "evaluation": None},
        ]})

    def test_partial_and_unreported_runs_match_prometheus_totals(self):
        self.login()

        def task(usage, calls, start, verdict, observed=2):
            run = {"usage": usage, "model": "fixture", "modelProvider": "Ollama", "toolCalls": calls}
            return {"metadata": {"generation": 2}, "status": {
                "run": run, "startedAt": start, "finishedAt": "2026-12-01T10:00:00Z",
                "observedGeneration": observed, "evaluation": {"verdict": verdict},
            }}

        self.rancher.items.return_value = [
            task({"inputTokens": 8, "outputTokens": 0, "totalTokens": 8}, [{"name": "read"}, {"name": "read"}],
                 "2026-12-01T10:00:00Z", "accepted"),
            task({"inputTokens": 5, "outputTokens": True}, [{"name": "read"}],
                 "2026-12-01T09:59:58.999Z", "needs-work"),
            task({"inputTokens": -1, "outputTokens": 3}, [None, {}, {"name": "inspect"}],
                 None, "accepted", observed=1),
            task({"inputTokens": "9", "outputTokens": 0.5}, [], "2026-12-01T09:59:59.750Z", None),
        ]
        rows = self.client.get("/api/usage").json()["receipts"]
        metrics = self.client.get("/api/metrics")
        self.assertTrue(metrics.headers["content-type"].startswith("text/plain; version=0.0.4"))
        coverage, tools, totals, by_verdict = Counter(), Counter(), Counter(), Counter()
        for row in rows:
            reported = {d: row[d + "Tokens"] for d in ("input", "output") if row[d + "Tokens"] is not None}
            coverage[("unreported", "partial", "complete")[len(reported)]] += 1
            totals.update(reported)
            for direction, count in reported.items():
                by_verdict[row["evaluation"] or "unreported", direction] += count
            for call in row["tools"]:
                tools[call["name"]] += call["count"]
        self.assertEqual(coverage, {"complete": 1, "partial": 2, "unreported": 1})
        self.assertEqual(totals, {"input": 13, "output": 3})
        self.assertEqual(tools, {"read": 3, "unknown": 1, "inspect": 1})
        durations = [row["durationMs"] for row in rows if row["durationMs"] is not None]
        evaluations = Counter(row["evaluation"] or "unreported" for row in rows)
        self.assertCountEqual(durations, [0, 1001, 250])
        self.assertEqual(evaluations, {"accepted": 1, "needs-work": 1, "unreported": 2})
        lines = [f'hybridteam_run_receipts{{usage="{key}"}} {n}' for key, n in coverage.items()]
        lines.append(f'hybridteam_recorded_run_duration_seconds {sum(durations) / 1000:.3f}')
        lines.append(f'hybridteam_run_duration_receipts{{duration="known"}} {len(durations)}')
        lines.append(f'hybridteam_run_duration_receipts{{duration="unknown"}} {len(rows) - len(durations)}')
        lines.extend(f'hybridteam_delivery_evaluations{{verdict="{key}"}} {n}' for key, n in evaluations.items())
        lines.extend(f'hybridteam_delivery_tokens{{verdict="{v}",direction="{d}"}} {n}'
                     for (v, d), n in by_verdict.items())
        lines.extend(f'hybridteam_observed_tool_calls{{tool="{key}"}} {n}' for key, n in tools.items())
        lines.extend(f'hybridteam_recorded_model_tokens{{provider="Ollama",model="fixture",direction="{d}"}} {n}'
                     for d, n in totals.items())
        self.assertCountEqual(lines, [line for line in metrics.text.splitlines() if not line.startswith("#")])

    def test_prometheus_groups_invalid_model_labels_like_studio(self):
        self.login()
        self.rancher.items.return_value = [
            {"status": {"run": {"modelProvider": provider, "model": model,
                                "usage": {"inputTokens": count, "cachedInputTokens": count, "outputTokens": 0}}}}
            for provider, model, count in [
                ("https://private.invalid/v1", "private project", 4),
                ("private note", "https://private.invalid/model", 3),
                ("Ollama", "private deployment", 1),
                ("Ollama", "vendor/model:7b", 2),
            ]
        ]
        rows = self.client.get("/api/usage").json()["receipts"]
        self.assertEqual([(r["provider"], r["model"]) for r in rows],
                         [("unknown", "unknown"), ("unknown", "unknown"),
                          ("Ollama", "unknown"), ("Ollama", "vendor/model:7b")])
        metrics = self.client.get("/api/metrics").text
        self.assertNotIn("private", metrics)
        for provider, model, total in [
            ("unknown", "unknown", 7), ("Ollama", "unknown", 1), ("Ollama", "vendor/model:7b", 2)
        ]:
            labels = f'provider="{provider}",model="{model}"'
            self.assertIn(f'hybridteam_recorded_model_tokens{{{labels},direction="input"}} {total}\n', metrics)
            self.assertIn(f'hybridteam_recorded_model_tokens{{{labels},direction="output"}} 0\n', metrics)
            self.assertIn(f'hybridteam_recorded_cached_input_tokens{{{labels}}} {total}\n', metrics)

    def test_malformed_receipts_do_not_supply_labels_or_counts(self):
        tasks = [None, [], {"status": "bad"}, {"status": {"plan": {"tools": ["planned-only"]}}},
                 {"status": {"run": {}}}, {"status": {"run": ["private"]}},
                 {"metadata": [], "status": {"plan": "bad", "phase": {}, "finishedAt": "not a date",
                  "run": {"modelProvider": "https://private", "model": ["private"], "usage": [], "toolCalls": 7}}}]
        self.assertEqual(usage_receipts(tasks), [
            {"task": "unknown", "phase": "unknown", "agent": "unknown", "provider": "unknown",
             "model": "unknown", "inputTokens": None, "outputTokens": None, "tools": [], "finishedAt": None,
             "durationMs": None, "evaluation": None},
        ])
        self.assertIn('hybridteam_run_receipts{usage="unreported"} 1\n', receipt_metrics(tasks))
