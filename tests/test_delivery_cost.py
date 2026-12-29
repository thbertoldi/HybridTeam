"""Reconcile synthetic charges and one saved HybridTeam receipt without dispatch."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path

from tools.delivery_cost import COST_STAGES, HUMAN_STAGES, from_task, summarize

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "docs/examples/usage-reader-receipt.json"
RATES = {"inputTokens": 1_000_000, "cachedInputTokens": 500_000, "outputTokens": 3_000_000}


def attempt(key, phase="Succeeded", wait=0, **activity):
    return {
        "id": key,
        "phase": phase,
        "costs": dict.fromkeys(COST_STAGES, 0),
        "activeSeconds": {**dict.fromkeys(HUMAN_STAGES, 0), **activity},
        "waitSeconds": wait,
    }


def task(name, family, verdict, *attempts):
    return {"task": name, "family": family, "evaluation": verdict, "attempts": list(attempts)}


def example():
    failed = attempt("a", "Failed", 90, specification=30, clarification=10, intervention=20)
    failed["costs"] = {
        "selection": {"estimatedMicros": 20_000, "source": "planner-v1"},
        "inference": {"observedMicros": 300_000, "source": "invoice-1/1"},
        "tools": {"observedMicros": 30_000, "source": "invoice-2/1"},
        "verification": {"estimatedMicros": 20_000, "source": "verifier-v2"},
        "operations": {"estimatedMicros": 10_000, "source": "worker-v1"},
        "lab": {"estimatedMicros": 20_000, "source": "lab-share-v1"},
    }
    retry = attempt("b", wait=210, review=60, correction=40, curation=20)
    retry["usage"] = {"inputTokens": 200_000, "cachedInputTokens": 100_000, "outputTokens": 50_000}
    retry["costs"]["inference"] = {"perMillionMicros": RATES.copy(), "source": "prices-v1"}
    pending = attempt("c", wait=60, specification=60)
    pending["costs"]["inference"] = {"observedMicros": 500_000, "source": "invoice-1/2"}
    return {
        "currency": "USD",
        "humanMicrosPerHour": 36_000_000,
        "tasks": [
            task("api", "api-review", "accepted", failed, retry),
            task("guide", "migration-guide", None, pending),
        ],
    }


class DeliveryCost(unittest.TestCase):
    def test_all_attempts_and_all_tasks_contribute_to_one_acceptance(self):
        batch = example()
        report = summarize(batch)
        self.assertEqual(batch, example())
        first, second = report["tasks"]
        self.assertEqual([a["totalMicros"] for a in first["attempts"]], [1_000_000, 1_500_000])
        self.assertEqual(first["attempts"][1]["costs"]["inference"]["estimatedMicros"], 300_000)
        self.assertEqual(first["summary"]["totalMicros"], 2_500_000)
        self.assertEqual(second["summary"]["totalMicros"], 1_100_000)
        self.assertEqual(report["byFamily"]["api-review"], first["summary"])
        summary = report["summary"]
        expected = {
            "tasks": 2,
            "attempts": 3,
            "failedAttempts": 1,
            "accepted": 1,
            "pending": 1,
            "observedMicros": 830_000,
            "estimatedMicros": 2_770_000,
            "totalMicros": 3_600_000,
            "costPerAcceptedMicros": 3_600_000,
            "activeSeconds": 240,
            "waitSeconds": 360,
            "acceptedPerHumanHour": 15,
            "unpricedAttempts": 0,
        }
        self.assertEqual({k: summary[k] for k in expected}, expected)
        self.assertEqual(summary["totalMicros"], sum(t["summary"]["totalMicros"] for t in report["tasks"]))

    def test_unpriced_attempt_keeps_usage_and_known_charges(self):
        batch = example()
        other = attempt("d")
        other["usage"] = {"inputTokens": 300}
        del other["costs"]["inference"]
        batch["tasks"].append(task("tests", "test-proposal", "needs-work", other))
        report = summarize(batch)
        receipt = report["tasks"][-1]["attempts"][0]
        self.assertEqual(receipt["usage"]["inputTokens"], 300)
        self.assertEqual(receipt["missingCosts"], ["inference"])
        self.assertIsNone(receipt["observedMicros"])
        for field in ("totalMicros", "costPerAcceptedMicros"):
            self.assertIsNone(report["summary"][field])
        self.assertEqual(report["summary"]["observedMicros"], 830_000)
        self.assertEqual(report["summary"]["estimatedMicros"], 2_770_000)
        self.assertEqual(report["summary"]["unpricedAttempts"], 1)
        self.assertEqual(report["summary"]["needsWork"], 1)

    def test_no_acceptance_keeps_spend_and_separates_failure_from_pending(self):
        batch = example()
        batch["tasks"][0]["attempts"].pop()
        batch["tasks"][0]["evaluation"] = None
        summary = summarize(batch)["summary"]
        self.assertEqual(summary["pending"], 1)
        self.assertEqual(summary["noDelivery"], 1)
        self.assertEqual(summary["accepted"], 0)
        self.assertEqual(summary["acceptedPerHumanHour"], 0)
        self.assertEqual(summary["totalMicros"], 2_100_000)
        self.assertIsNone(summary["costPerAcceptedMicros"])

    def test_explicit_zero_and_no_active_time(self):
        row = attempt("a")
        row["costs"]["inference"] = {"observedMicros": 0, "source": "zero-bill"}
        summary = summarize(
            {"currency": "BRL", "tasks": [task("decision", "architecture-decision", "accepted", row)]}
        )["summary"]
        self.assertEqual(summary["observedMicros"], 0)
        self.assertIsNone(summary["estimatedMicros"])
        self.assertEqual(summary["costPerAcceptedMicros"], 0)
        self.assertIsNone(summary["acceptedPerHumanHour"])

    def test_unpriced_labor_and_unmeasured_wait_do_not_hide_active_work(self):
        batch = example()
        del batch["humanMicrosPerHour"]
        del batch["tasks"][0]["attempts"][0]["waitSeconds"]
        report = summarize(batch)
        summary = report["summary"]
        self.assertEqual(summary["activeSeconds"], 240)
        self.assertEqual(summary["acceptedPerHumanHour"], 15)
        self.assertIsNone(summary["waitSeconds"])
        self.assertEqual(summary["knownWaitSeconds"], 270)
        self.assertEqual(summary["estimatedMicros"], 370_000)
        self.assertIsNone(summary["totalMicros"])
        self.assertEqual(report["tasks"][0]["attempts"][0]["missingCosts"], ["human"])

    def test_missing_attention_does_not_become_free_labor(self):
        batch = example()
        del batch["tasks"][0]["attempts"][1]["activeSeconds"]["correction"]
        summary = summarize(batch)["summary"]
        self.assertIsNone(summary["totalMicros"])
        self.assertIsNone(summary["activeSeconds"])
        self.assertIsNone(summary["acceptedPerHumanHour"])
        self.assertEqual(summary["knownActiveSeconds"], 200)

    def test_missing_cache_requires_a_flat_rate_and_missing_usage_cannot_be_priced(self):
        batch = example()
        retry = batch["tasks"][0]["attempts"][1]
        del retry["usage"]["cachedInputTokens"]
        self.assertIsNone(summarize(batch)["summary"]["totalMicros"])
        retry["costs"]["inference"]["perMillionMicros"]["cachedInputTokens"] = 1_000_000
        self.assertEqual(summarize(batch)["summary"]["totalMicros"], 3_650_000)
        del retry["usage"]["outputTokens"]
        self.assertIsNone(summarize(batch)["summary"]["totalMicros"])

    def test_money_uses_exact_integer_arithmetic_and_rounds_each_charge_once(self):
        batch = example()
        row = batch["tasks"][0]["attempts"][1]
        row["usage"] = {"inputTokens": 1, "cachedInputTokens": 0, "outputTokens": 1}
        row["costs"]["inference"]["perMillionMicros"] = {"inputTokens": 250_000, "outputTokens": 250_000}
        row["costs"]["selection"] = {"observedMicros": 2**54 + 1, "source": "large"}
        self.assertEqual(summarize(batch)["summary"]["totalMicros"], 2**54 + 3_300_002)

    def test_replays_invalid_phases_and_malformed_charges_are_rejected(self):
        for mutate in (
            lambda b: b["tasks"].append(deepcopy(b["tasks"][0])),
            lambda b: b["tasks"][1]["attempts"][0].update(id="b"),
            lambda b: b["tasks"][1]["attempts"][0]["costs"]["inference"].update(source="invoice-1/1"),
            lambda b: b["tasks"][1]["attempts"][0]["costs"]["inference"].update(estimatedMicros=55),
            lambda b: b["tasks"][1]["attempts"][0]["costs"].update(typo=0),
            lambda b: b["tasks"][1]["attempts"][0]["costs"].update(lab=False),
            lambda b: b["tasks"][1]["attempts"][0]["activeSeconds"].update(review=-1),
            lambda b: b["tasks"][1]["attempts"][0].update(waitSeconds=0.5),
            lambda b: b["tasks"][0]["attempts"][1]["usage"].update(cachedInputTokens=200_001),
            lambda b: b["tasks"][0]["attempts"][1].update(phase="Failed"),
            lambda b: b["tasks"][0].update(evaluation=True),
            lambda b: b["tasks"][0].update(attempts=[]),
            lambda b: b.update(currency="usd"),
            lambda b: b.update(humanMicrosPerHour=True),
        ):
            with self.subTest(line=mutate.__code__.co_firstlineno):
                batch = example()
                mutate(batch)
                with self.assertRaises(ValueError):
                    summarize(batch)


class Import(unittest.TestCase):
    def setUp(self):
        self.record = json.loads(EXAMPLE.read_text())
        self.record["metadata"] = {"name": "reader", "generation": 3}
        self.record["status"].update(
            executionId="run-1",
            observedGeneration=2,
            evaluation={"verdict": "accepted"},
            startedAt="2026-12-01T00:00:00Z",
            finishedAt="2026-12-01T00:10:00Z",
        )

    def test_retained_receipt_without_private_body_stale_verdict_or_invented_price(self):
        entry = from_task(self.record, "code")
        self.assertIsNone(entry["evaluation"])
        self.assertNotIn("token_samples", json.dumps(entry))
        report = summarize({"currency": "USD", "tasks": [entry]})
        self.assertEqual(report["summary"]["pending"], 1)
        self.assertEqual(
            report["summary"]["usage"], {"inputTokens": 512, "cachedInputTokens": 0, "outputTokens": 109}
        )
        self.assertEqual(report["summary"]["toolCalls"], 0)
        self.assertEqual(entry["attempts"][0]["durationMs"], 600_000)
        for key in ("observedMicros", "estimatedMicros", "totalMicros", "waitSeconds", "activeSeconds"):
            self.assertIsNone(report["summary"][key])
        self.record["status"]["observedGeneration"] = 3
        self.assertEqual(from_task(self.record, "code")["evaluation"], "accepted")

    def test_failed_dispatch_without_worker_receipt_preserves_the_gap(self):
        self.record["status"] = {"phase": "Failed", "executionId": "interrupted"}
        entry = from_task(self.record, "code")
        report = summarize({"currency": "USD", "tasks": [entry]})
        self.assertEqual(report["summary"]["failedAttempts"], 1)
        self.assertEqual(entry["attempts"][0]["id"], "interrupted")
        self.assertIsNone(report["summary"]["toolCalls"])
        self.assertIsNone(report["summary"]["totalMicros"])

    def test_conflicting_execution_and_missing_task_identity(self):
        self.record["status"]["run"]["executionId"] = "different"
        with self.assertRaises(ValueError):
            from_task(self.record, "code")
        with self.assertRaises(ValueError):
            from_task(json.loads(EXAMPLE.read_text()), "code")

    def test_cli_import_round_trip_and_duplicate_json_key(self):
        cmd = [sys.executable, "-B", str(ROOT / "tools/delivery_cost.py")]
        template = subprocess.check_output(
            [
                *cmd,
                str(EXAMPLE),
                "--from-task",
                "--currency",
                "USD",
                "--family",
                "code",
                "--task-id",
                "reader",
                "--attempt-id",
                "original",
            ]
        )
        output = subprocess.check_output(cmd, input=template)
        self.assertEqual(json.loads(output), summarize(json.loads(template)))
        fail = subprocess.run(cmd, input=b'{"tasks": [], "tasks": []}', capture_output=True, check=False)
        self.assertNotEqual(fail.returncode, 0)
        self.assertIn(b"Duplicate JSON", fail.stderr)
        self.assertEqual(fail.stdout, b"")
