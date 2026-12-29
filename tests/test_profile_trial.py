"""Synthetic screening data is constructed in memory, never as a recorded assessment."""

import hashlib
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest import mock

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import profile_trial as trial
from delivery_cost import COST_STAGES, HUMAN_STAGES


class SpecializationTest(unittest.TestCase):
    """Plan real catalog pairs without dispatch or owner judgments."""

    @classmethod
    def setUpClass(cls):
        cls.catalog = trial.catalog()

    def setUp(self):
        self.entries = deepcopy(self.catalog)
        self.study = yaml.safe_load(trial.DEFAULT.read_text())

    def test_pairs_use_runtime_prompts_and_only_validation_inputs(self):
        self.study["tasks"][0]["context"] += " Empty page → []."
        render = trial.prompt_for
        observed = []

        def capture(spec, plan, execution):
            self.assertEqual(plan["adaptation"]["memory"], "disabled")
            prompt, skills = render(spec, plan, execution)
            observed.append((spec, plan, prompt.encode()))
            return prompt, skills

        with mock.patch.object(trial, "prompt_for", capture), \
                mock.patch("socket.socket.connect", side_effect=AssertionError("Unexpected network access")):
            report = trial.specialization(self.study, self.entries)
        self.assertEqual(report["plannedPartition"], "validation")
        self.assertIsNone(report["selected"])
        self.assertFalse(report["testEvaluated"])
        expected = {(p, t["id"]) for p in self.study["profiles"] for t in self.study["tasks"]
                    if t["split"] == "validation"}
        self.assertCountEqual([(p["profile"], p["task"]) for p in report["pairs"]], expected)
        self.assertEqual(len(observed), 2 * len(expected))
        for pair in report["pairs"]:
            fixed, minimal = observed.pop(0), observed.pop(0)
            self.assertEqual(fixed[0]["brief"], minimal[0]["brief"])
            self.assertEqual(fixed[0]["requirements"]["materials"], minimal[0]["requirements"]["materials"])
            self.assertNotIn("requiredSkills", minimal[0]["requirements"])
            self.assertCountEqual(pair["fixed"]["skills"], self.study["skills"])
            self.assertEqual(len(pair["minimal"]["skills"]), 1)
            skill = self.entries[pair["minimal"]["skills"][0]]
            self.assertEqual(skill["capabilities"], pair["requiredCapabilities"])
            for arm, (_, plan, data) in (("fixed", fixed), ("minimal", minimal)):
                self.assertEqual(plan["agent"], pair["profile"])
                self.assertEqual(pair[arm]["promptBytes"], len(data))
                self.assertEqual(pair[arm]["promptSHA256"], hashlib.sha256(data).hexdigest())
        for task in self.study["tasks"]:
            self.assertNotIn(task["materials"], str(report))

    def test_different_model_or_wrong_contract_blocks_pairing(self):
        self.entries["qwen-coder-compatible"]["settings"]["model"] = "different"
        with self.assertRaisesRegex(ValueError, "same model"):
            trial.specialization(self.study, self.entries)
        self.study["tasks"][0]["outcome"] = "Explain the behavior."
        with self.assertRaisesRegex(ValueError, "contract"):
            trial.specialization(self.study, self.catalog)

    def test_minimal_plan_cannot_introduce_an_unfrozen_skill(self):
        self.entries["review-change"]["capabilities"].append("code.revise")
        self.entries["revise-code"]["capabilities"] = ["code.review"]
        with self.assertRaisesRegex(ValueError, "outside the frozen profile"):
            trial.specialization(self.study, self.entries)

    def test_unjudged_receipts_keep_test_closed_and_every_retry_must_match(self):
        self.study["repeats"] = 1
        plan = trial.freeze(self.study, self.entries)
        preview = trial.specialization(self.study, self.entries)
        rows = []
        for pair in preview["pairs"]:
            agent, task, family = (pair[k] for k in ("profile", "task", "family"))
            attempt = {"id": f"{agent}/{task}", "agent": agent, "phase": "Succeeded", **preview["bindings"][agent],
                       "activeSeconds": {"intervention": 0, "review": None}}
            rows.append({"profile": agent, "task": task, "repeat": 1, "trial": plan["trial"],
                         "configuration": plan["profiles"][agent], "verifier": self.study["families"][family]["verifier"],
                         "critical": False, "checksPassed": True,
                         "receipt": {"task": f"{task}/1", "family": family, "evaluation": None, "attempts": [attempt]}})
        attempts = rows[0]["receipt"]["attempts"]
        attempts.insert(0, {**attempts[0], "id": "retry-source", "phase": "Failed",
                            "activeSeconds": {"intervention": 12, "review": 0}})
        report = trial.specialization(self.study, self.entries, rows)
        self.assertEqual(report["pairs"], preview["pairs"])
        self.assertIsNone(report["selected"])
        stats = report["validation"]["profiles"][rows[0]["profile"]]["summary"]
        self.assertEqual(stats["pending"], len(plan["validation"]))
        self.assertEqual(stats["failedAttempts"], 1)
        self.assertEqual(stats["activeByStage"]["intervention"], 12)
        self.assertIsNone(stats["activeByStage"]["review"])
        family = report["validation"]["byFamily"][rows[0]["receipt"]["family"]]["profiles"][rows[0]["profile"]]
        self.assertIn("review", family["missingActiveStages"])
        self.assertNotIn("intervention", family["missingActiveStages"])
        for key in ("totalMicros", "costPerAcceptedMicros", "activeSeconds"):
            self.assertIsNone(stats[key])
        failed = attempts[0]
        for key in ("model", "provider"):
            for value in ("different", None):
                attempts[0] = {**failed, key: value}
                with self.subTest(key=key, value=value), self.assertRaisesRegex(ValueError, "model and provider"):
                    trial.specialization(self.study, self.entries, rows)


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
        self.assertEqual(len(self.plan["validation"]), 4)
        for task in self.study["tasks"]:
            if task["split"] == "test":
                self.assertNotIn(task["materials"], str(self.plan))
        for t in self.plan["validation"]:
            self.assertFalse(t.keys() & {"lineage", "condition", "verifier", "rubric"})
        plan = trial.engineering_plan
        seen = []

        def observe(spec, fit, catalog, binding, memory):
            self.assertIsNone(binding)
            self.assertEqual(memory, "disabled")
            result = plan(spec, fit, catalog, binding, memory)
            self.assertTrue(result["ready"], result)
            self.assertEqual(result["agent"], spec["requirements"]["preferredAgent"])
            self.assertCountEqual([c["name"] for c in result["components"] if c["category"] == "Skill"],
                                  self.plan["requiredSkills"])
            seen.append((result["agent"], result["deliveryContract"]["family"],
                         spec["brief"], spec["requirements"]["materials"]))
            return result

        with mock.patch.object(trial, "engineering_plan", observe), \
                mock.patch("socket.socket.connect", side_effect=AssertionError("Unexpected live binding check")):
            self.assertEqual(trial.freeze(self.study, self.entries), self.plan)
        self.assertCountEqual(seen, [(name, t["family"], t["brief"], t["materials"])
                                     for t in self.plan["validation"] for name in self.plan["profiles"]])

    def test_freeze_rejects_orphan_pool_and_unplanned_skill(self):
        entries = deepcopy(self.entries)
        entries["substrate-gvisor"]["settings"]["workerPool"] = "kagent/orphan"
        with self.assertRaisesRegex(ValueError, "compatible execution bindings"):
            trial.freeze(self.study, entries)
        # The planner can add the missing skill. That would give the trial a variable skill set.
        self.study["skills"].remove("review-change")
        with self.assertRaisesRegex(ValueError, "skill set differs"):
            trial.freeze(self.study, self.entries)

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

    def test_reference_order_is_frozen(self):
        self.study["profiles"].reverse()
        with self.assertRaisesRegex(ValueError, "changed after freezing"):
            self.compare()

    def test_cheaper_inference_can_lose_on_supervision(self):
        self.assertEqual(self.compare()["selected"], self.first)
        self.rows[0]["receipt"]["attempts"][0]["activeSeconds"]["review"] += 60
        self.assertEqual(self.compare()["selected"], self.second)

    def test_paired_family_reversals_survive_equal_acceptance_counts_and_shuffled_rows(self):
        self.rows[0]["receipt"]["evaluation"] = "needs-work"
        other = [r for r in self.rows if r["profile"] == self.second]
        other[1]["receipt"]["evaluation"] = "needs-work"
        other[1]["checksPassed"] = False
        other[2]["critical"] = True
        other[2]["receipt"]["attempts"][0]["activeSeconds"]["review"] += 60
        self.rows.reverse()
        result = self.compare()
        self.assertEqual(result["partition"], "validation")
        self.assertFalse(result["testEvaluated"])
        self.assertFalse(result["promotionEvaluated"])
        self.assertEqual(result["currency"], self.study["currency"])
        self.assertEqual(result["referenceProfile"], self.first)
        self.assertEqual(result["selected"], self.first)
        self.assertEqual(set(result["byFamily"]), set(self.study["families"]))
        view = result["byFamily"]["api-review"]
        self.assertEqual(view["minAcceptedPercent"], 65)
        base, candidate = (view["profiles"][p] for p in (self.first, self.second))
        self.assertEqual((base["accepted"], candidate["accepted"]), (2, 2))
        self.assertEqual((candidate["failedChecks"], candidate["critical"]), (1, 1))
        delta = view["differences"][self.second]
        self.assertEqual(delta["gainedAcceptance"], ["limit/1"])
        self.assertEqual(delta["lostAcceptance"], ["limit/2"])
        self.assertEqual(delta["newCheckFailures"], ["limit/2"])
        self.assertEqual(delta["newCriticalFailures"], ["limit/3"])
        self.assertEqual(delta["accepted"], 0)
        self.assertEqual(delta["activeSeconds"], 60)
        self.assertEqual(delta["totalMicros"], 1_003_000)
        self.assertEqual(delta["costPerAcceptedMicros"], 501_500)
        untouched = result["byFamily"]["migration-guide"]["differences"][self.second]
        self.assertEqual(untouched["activeSeconds"], 0)
        self.assertFalse(untouched["lostAcceptance"])
        for task in self.study["tasks"]:
            if task["split"] == "test":
                self.assertNotIn(task["materials"], str(result))

    def test_pending_no_delivery_and_unmeasured_retry_are_distinct(self):
        self.rows[0]["receipt"]["evaluation"] = None
        other = [r["receipt"] for r in self.rows if r["profile"] == self.second]
        other[1]["evaluation"] = None
        other[1]["attempts"][0]["phase"] = "TimedOut"
        view = self.compare()["byFamily"]["api-review"]
        delta = view["differences"][self.second]
        self.assertEqual(delta["pendingReview"], ["limit/1"])
        self.assertEqual(delta["lostAcceptance"], ["limit/2"])
        self.assertFalse(delta["gainedAcceptance"])
        self.assertIsNone(delta["accepted"])
        self.assertIsNone(delta["costPerAcceptedMicros"])
        self.assertEqual(delta["activeSeconds"], 0)
        self.assertEqual(delta["totalMicros"], 3000)
        self.assertEqual(view["profiles"][self.first]["pending"], 1)
        self.assertEqual(view["profiles"][self.second]["noDelivery"], 1)
        retry = deepcopy(other[2]["attempts"][0])
        retry.update(id="earlier-attempt", phase="Failed")
        retry["costs"]["inference"] = 0
        del retry["costs"]["tools"]
        del retry["activeSeconds"]["correction"]
        other[2]["attempts"].insert(0, retry)
        result = self.compare()
        self.assertIsNone(result["selected"])
        view = result["byFamily"]["api-review"]
        stats = view["profiles"][self.second]
        self.assertEqual((stats["tasks"], stats["attempts"], stats["failedAttempts"]), (3, 4, 2))
        self.assertEqual(stats["unpricedAttempts"], 1)
        self.assertEqual(stats["missingCostStages"], ["human", "tools"])
        self.assertEqual(stats["missingActiveStages"], ["correction"])
        self.assertEqual(stats["knownActiveSeconds"], 80)
        for field in ("activeSeconds", "totalMicros"):
            self.assertIsNone(stats[field])
            self.assertIsNone(view["differences"][self.second][field])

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
