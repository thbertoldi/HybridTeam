"""Synthetic screening data is constructed in memory, never as a recorded assessment."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "tools"), str(ROOT / "charts/hybridteam-catalog/files")]
import profile_trial as trial
from adaptation import engineering_plan
from delivery_cost import COST_STAGES, HUMAN_STAGES


class TrialTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.entries = trial.catalog()

    def setUp(self):
        self.study = yaml.safe_load(trial.DEFAULT.read_text())
        self.plan = trial.freeze(self.study, self.entries)
        self.first, self.second = self.plan["profiles"]
        self.rows = []
        for i, (agent, config) in enumerate(self.plan["profiles"].items()):
            for item in self.plan["validation"]:
                family = item["family"]
                for repeat in range(1, self.plan["repeats"] + 1):
                    key = f"{item['task']}/{repeat}"
                    uid = f"{agent}/{key}"
                    charge = {"observedMicros": 1000 * (1 + i), "source": uid}
                    attempt = {"id": uid, "agent": agent, "phase": "Succeeded",
                               "costs": {**dict.fromkeys(COST_STAGES, 0), "inference": charge},
                               "activeSeconds": {**dict.fromkeys(HUMAN_STAGES, 0), "review": 20}, "waitSeconds": 10}
                    self.rows.append({"task": item["task"], "repeat": repeat, "profile": agent, "configuration": config,
                                      "trial": self.plan["trial"], "verifier": self.study["families"][family]["verifier"],
                                      "critical": False, "checksPassed": True,
                                      "receipt": {"task": key, "family": family, "evaluation": "accepted",
                                                  "attempts": [attempt]}})

    def compare(self):
        return trial.compare(self.study, self.plan, self.rows)

    def test_holdout_sealed_and_both_fixed_profiles_plan(self):
        catalog = {key: {"spec": spec, "metadata": {"name": key, "generation": 1, "namespace": "test", "uid": key}}
                   for key, spec in self.entries.items()}
        self.assertEqual(len(self.plan["validation"]), 4)
        for task in self.study["tasks"]:
            if task["split"] == "test":
                self.assertNotIn(task["materials"], str(self.plan))
        for t in self.plan["validation"]:
            self.assertFalse(t.keys() & {"lineage", "condition", "verifier", "rubric"})
            for profile in self.plan["profiles"]:
                spec = {"brief": t["brief"], "requirements": {"source": "brief", "materials": t["materials"],
                        "preferredAgent": profile, "requiredSkills": self.plan["requiredSkills"]}}
                fit = {"capabilities": [self.study["families"][t["family"]]["capability"]]}
                plan = engineering_plan(spec, fit, catalog, None, "disabled")
                self.assertTrue(plan["ready"], plan)
                self.assertEqual(plan["deliveryContract"]["family"], t["family"])
                self.assertEqual(plan["agent"], profile)
                self.assertCountEqual([c["name"] for c in plan["components"] if c["category"] == "Skill"],
                                      self.plan["requiredSkills"])

    def test_leaks_and_unreviewable_inputs_stop_freeze(self):
        base = self.study["tasks"][0]
        for patch in ({"date": "2026-11-30"}, {"lineage": base["lineage"].upper()}, {"answer": "hidden"},
                      {k: base[k] for k in ("context", "outcome", "materials")}):
            study = deepcopy(self.study)
            study["tasks"][-1].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                trial.freeze(study, self.entries)

    def test_results_must_cover_every_slot_under_the_frozen_configuration(self):
        for patch in ({"task": "missing"}, {"repeat": True}, {"trial": "changed"}, {"configuration": "other"},
                      {"verifier": "new"}, {"checksPassed": 1}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                trial.compare(self.study, self.plan, [{**self.rows[0], **patch}, *self.rows[1:]])
        for rows in (self.rows[:-1], [*self.rows, self.rows[0]]):
            with self.assertRaises(ValueError):
                trial.compare(self.study, self.plan, rows)
        self.rows[-1]["receipt"]["attempts"][0]["costs"] = self.rows[0]["receipt"]["attempts"][0]["costs"]
        with self.assertRaisesRegex(ValueError, "observed charge"):
            self.compare()

    def test_cheaper_inference_can_lose_on_supervision(self):
        self.assertEqual(self.compare()["selected"], self.first)
        self.rows[0]["receipt"]["attempts"][0]["activeSeconds"]["review"] += 60
        self.assertEqual(self.compare()["selected"], self.second)

    def test_quality_pending_price_and_critical_failure(self):
        self.rows[0]["checksPassed"] = False
        self.assertEqual(self.compare()["selected"], self.second)
        for row in self.rows[:2]:
            row["receipt"]["evaluation"] = "needs-work"
        self.assertIn("api-review below quality floor", self.compare()["profiles"][self.first]["blocked"])
        self.rows[-1]["critical"] = True
        self.assertIsNone(self.compare()["selected"])
        self.rows[-1]["critical"] = False
        self.rows[-1]["receipt"]["evaluation"] = None
        self.assertIsNone(self.compare()["selected"])
        self.rows[-1]["receipt"]["evaluation"] = "accepted"
        del self.rows[-1]["receipt"]["attempts"][0]["costs"]["tools"]
        self.assertIsNone(self.compare()["selected"])
