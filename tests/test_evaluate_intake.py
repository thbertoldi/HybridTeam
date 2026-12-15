"""Verify the offline experiment independently of the matcher's current error rate."""

import hashlib
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tools/evaluate_intake.py"
EXAMPLES = ROOT / "docs/examples/intake-cases.yaml"


def replay(seed, *args):
    env = {"PATH": os.environ["PATH"], "PYTHONHASHSEED": str(seed), "PROJECT_NAMESPACE": "unrelated",
           "ELICITATION_MODEL": "unrelated", "ORGANIZATIONAL_MEMORY": "true"}
    return subprocess.check_output([sys.executable, "-B", str(TOOL), *args], cwd=ROOT, env=env)


class IntakeEvaluationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.original = EXAMPLES.read_bytes()
        cls.cases = {case["metadata"]["name"]: case for case in yaml.safe_load_all(cls.original)}
        cls.output = replay(1)
        cls.report = json.loads(cls.output)
        cls.tasks = {row["id"]: row for row in cls.report["tasks"]}

    def test_reproducible_and_unsigned_with_no_human_results(self):
        self.assertEqual(self.output, replay(42))
        self.assertEqual(json.loads(replay(7, "--summary")), {
            key: value for key, value in self.report.items() if key not in ("tasks", "controls")})
        self.assertEqual(EXAMPLES.read_bytes(), self.original)
        self.assertTrue(all("status" not in case for case in self.cases.values()))
        revisions = self.report["revisions"]
        self.assertEqual(revisions["files"][EXAMPLES.name], hashlib.sha256(self.original).hexdigest())
        self.assertIsNone(revisions["model"])
        for field in ("humanChoice", "humanConsultation", "humanRelevance", "deliveryQuality", "deliveryAcceptance", "rework", "harm",
                      "timePerAcceptedDelivery", "costPerAcceptedDelivery"):
            self.assertIsNone(self.report["unobserved"][field])

    def test_same_inputs_and_draft_with_no_implicit_attribution(self):
        rows = self.report["tasks"] + self.report["controls"]
        self.assertEqual(self.report["summary"]["intakes"], len(rows) * 3)
        for row in rows:
            with self.subTest(task=row["id"]):
                arms = row["arms"]
                self.assertEqual(set(arms), {"off", "consult", "suggest"})
                self.assertEqual(len({tuple(a["inputDigests"]) for a in arms.values()}), 1)
                self.assertEqual(len(arms["off"]["inputDigests"]), 1)
                self.assertEqual(len({a["draftDigest"] for a in arms.values()}), 1)
                self.assertFalse(arms["off"]["consultable"])
                self.assertIsNone(arms["off"]["offer"])
                self.assertIsNone(arms["consult"]["offer"])
                for arm in arms.values():
                    self.assertIsNone(arm["plans"]["ignore"]["receipt"])
                    self.assertFalse(arm["plans"]["ignore"]["briefChanges"])
                    for plan in arm["plans"].values():
                        self.assertFalse(plan["planChanges"])
                        self.assertIsNone(plan["executorCase"])

    def test_real_example_settings_and_explicit_plan_branches(self):
        for row in self.tasks.values():
            arms = row["arms"]
            pool = arms["consult"]["consultable"]
            self.assertEqual({case["name"] for case in pool}, set(self.cases))
            offer = arms["suggest"]["offer"]
            if row["kind"] == "example":
                self.assertEqual(offer["case"]["name"], row["target"])
            if not offer:
                self.assertEqual(set(arms["suggest"]["plans"]), {"ignore"})
                continue
            self.assertIn(offer["case"], pool)
            settings = self.cases[offer["case"]["name"]]["spec"]["settings"]
            for key in ("question", "reason", "acceptance"):
                self.assertEqual(offer[key], settings["intake" + key.title()])
            plans = arms["suggest"]["plans"]
            self.assertEqual(plans["copy"]["acceptance"], plans["accepted"]["acceptance"])
            self.assertIsNone(plans["copy"]["receipt"])
            self.assertFalse(plans["dismissed"]["receipt"]["used"])
            self.assertFalse(plans["dismissed"]["briefChanges"])
            self.assertNotIn(offer["acceptance"], plans["unrelatedEdit"]["acceptance"])
            self.assertFalse(plans["unrelatedEdit"]["receipt"]["used"])
            for action in ("accepted", "edited"):
                self.assertEqual(plans[action]["briefChanges"], ["acceptance"])
                self.assertEqual(plans[action]["receipt"], {
                    "decision": action, "suggestionId": offer["id"], "used": True})

    def test_score_counts_only_relevance_rows_and_keeps_failures_inspectable(self):
        cases = self.tasks
        positives = {name for name, task in cases.items() if task["target"]}
        offers = {name for name, task in cases.items() if task["arms"]["suggest"]["offer"]}
        hits = {name for name in positives & offers
                if cases[name]["target"] == cases[name]["arms"]["suggest"]["offer"]["case"]["name"]}
        summary = self.report["summary"]
        scores = summary["relevance"]
        self.assertEqual(scores["tasks"], len(cases))
        self.assertEqual(scores["hits"], len(hits))
        self.assertEqual(set(scores["misses"]), positives - hits)
        self.assertEqual(set(scores["falsePositives"]), offers - hits)
        self.assertEqual(scores["correctAbstentions"], len(set(cases) - offers - positives))
        self.assertAlmostEqual(scores["precision"], len(hits) / len(offers), places=4)
        self.assertAlmostEqual(scores["recall"], len(hits) / len(positives), places=4)
        self.assertEqual(summary["challenge"]["tasks"], sum(r["kind"] != "example" for r in cases.values()))
        self.assertEqual(set(summary["byFamily"]), {"count", "guide"})
        choices = summary["arms"]["suggest"]["syntheticChoices"]
        self.assertEqual(choices["accepted"]["attributed"], len(offers))
        self.assertEqual(choices["copy"]["attributed"], 0)
        self.assertEqual(choices["copy"]["briefChanges"], len(offers))
        unrelated = [cases[k]["arms"]["suggest"]["plans"]["unrelatedEdit"] for k in offers]
        self.assertEqual(choices["unrelatedEdit"]["attributed"],
                         sum(bool((p["receipt"] or {}).get("used")) for p in unrelated))
        self.assertTrue(all(any(r["kind"] == "paraphrase" and r["family"] == family for r in cases.values())
                            for family in summary["byFamily"]))

    def test_eligibility_changes_before_and_after_offer(self):
        self.assertEqual(self.report["summary"]["controlOfferMismatches"], [])
        controls = self.report["controls"]
        self.assertTrue({"unsigned", "duplicate", "foreign", "unavailable", "stale", "rejected"}
                        <= {r.get("before") for r in controls})
        self.assertTrue({"rejected", "reapproved", "foreign"} <= {r.get("after") for r in controls})
        for row in controls:
            with self.subTest(probe=row["id"]):
                arms = row["arms"]
                source = self.tasks[row["task"]]
                self.assertEqual(arms["off"]["inputDigests"], source["arms"]["off"]["inputDigests"])
                if "before" in row:
                    self.assertIsNone(arms["suggest"]["offer"])
                    self.assertEqual(bool(arms["consult"]["consultable"]), row["before"] == "duplicate")
                else:
                    self.assertEqual(arms["suggest"]["offer"], source["arms"]["suggest"]["offer"])
                    for action in ("accepted", "edited"):
                        plan = arms["suggest"]["plans"][action]
                        self.assertFalse(plan["receipt"]["used"])
                        self.assertEqual(plan["briefChanges"], ["acceptance"])

    def test_frozen_labels_and_replayed_suggestions_on_both_suites(self):
        extra = json.loads(replay(13, "--suite", "extra"))
        self.assertTrue(set(self.tasks).isdisjoint(row["id"] for row in extra["tasks"]))
        for report, expected, before_counts in (
            (self.report, "original", (17, 4, 4, 4)), (extra, "extra", (14, 2, 8, 4)),
        ):
            with self.subTest(suite=expected):
                summary = report["summary"]
                self.assertEqual(summary["suite"], expected)
                comparison, current = summary["comparison"], summary["relevance"]
                self.assertTrue(comparison["comparable"])
                before = comparison["before"]
                self.assertEqual((before["tasks"], before["hits"], len(before["falsePositives"]),
                                  len(before["misses"])), before_counts)
                self.assertGreaterEqual(current["hits"], before["hits"])
                self.assertLess(len(current["falsePositives"]), len(before["falsePositives"]))
                self.assertTrue(all(change["after"] == change["target"] for change in comparison["changes"]))
        self.assertEqual(self.report["summary"]["relevance"]["falsePositives"], [])
        for row in extra["tasks"]:
            if row["id"] in ("wrong-field", "wrong-object", "negated-event", "lower-bound", "allowed-alias"):
                self.assertIsNone(row["offered"], row["request"])


if __name__ == "__main__":
    unittest.main()
