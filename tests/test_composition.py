"""Test explanations against a fixed executor in the rendered catalog."""

import json
import unittest
from copy import deepcopy
from unittest.mock import patch

import test_engineering
from composition import explain
from planner import REQUIRED_SETTINGS, digest


class CompositionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_engineering.EngineeringTest.setUpClass()

    def setUp(self):
        self.fixture = test_engineering.EngineeringTest()
        self.fixture.setUp()
        self.entries = self.fixture.entries
        self.requirements = self.fixture.task["requirements"]
        self.requirements["preferredAgent"] = "engineering-executor"

    def explanation(self):
        plan = self.fixture.plan()
        self.assertTrue(plan["ready"], plan["gaps"])
        before = deepcopy((plan, self.requirements))
        report = explain(plan, self.requirements)
        self.assertEqual(plan["composition"], report)
        self.assertEqual((plan, self.requirements), before)
        self.assertEqual([row["name"] for row in report["removals"]], [c["name"] for c in plan["components"]])
        return report

    def test_each_removal_and_each_missing_parameter_blocks_the_fixed_profile(self):
        report = self.explanation()
        self.assertEqual(report["redundant"], [])
        expected = {"Model": "text.generate", "Harness": "agent.execute", "Runtime": "execution.isolate",
                    "Skill": "code.review"}
        self.assertEqual(len(report["removals"]), len(expected))
        for row in report["removals"]:
            spec = self.entries[row["name"]]["spec"]
            category = spec["category"]
            with self.subTest(category=category):
                self.assertTrue(row["necessary"])
                self.assertEqual(row["missingCapabilities"], [expected[category]])
                self.assertEqual(row["requiredSettings"], list(REQUIRED_SETTINGS[category]))
                with patch.dict(spec, enabled=False):
                    blocked = self.fixture.plan()
                    self.assertFalse(blocked["ready"])
                    self.assertNotIn("composition", blocked)
                for key in row["requiredSettings"]:
                    with self.subTest(key=key), patch.dict(spec["settings"], {key: ""}):
                        self.assertFalse(self.fixture.plan()["ready"])
        with patch.dict(self.entries["substrate-gvisor"]["spec"]["settings"], workerPool="kagent/other"):
            self.assertFalse(self.fixture.plan()["ready"])

    def test_owner_choice_is_required_even_when_the_task_capabilities_are_covered(self):
        self.requirements["requiredSkills"] = ["design-tests"]
        row = next(r for r in self.explanation()["removals"] if r["name"] == "design-tests")
        self.assertEqual(row["missingCapabilities"], [])
        self.assertTrue(row["necessary"])
        self.assertIn("owner", row["reasons"][0])
        self.entries["design-tests"]["spec"]["enabled"] = False
        self.assertFalse(self.fixture.plan()["ready"])

    def test_profile_evidence_pin_remains_required_with_overlapping_skills(self):
        profile = self.entries["engineering-executor"]["spec"]
        profile["settings"]["evidenceSkill"] = "design-tests"
        self.entries["design-tests"]["spec"]["capabilities"].append("evidence.prepare")
        row = next(r for r in self.explanation()["removals"] if r["name"] == "design-tests")
        self.assertEqual(row["missingCapabilities"], ["evidence.prepare"])
        self.entries["review-change"]["spec"]["capabilities"].append("evidence.prepare")
        row = next(r for r in self.explanation()["removals"] if r["name"] == "design-tests")
        self.assertEqual(row["missingCapabilities"], [])
        self.assertTrue(row["necessary"])
        self.assertIn("profile", row["reasons"][0])
        self.entries["design-tests"]["spec"]["enabled"] = False
        self.assertFalse(self.fixture.plan()["ready"])

    def test_duplicate_skills_are_individually_removable_but_cannot_replace_the_model(self):
        plan = self.fixture.plan()
        # Deliberately introduce overlap that the normal minimum cover avoids.
        skill = next(c for c in plan["components"] if c["category"] == "Skill")
        plan["components"].append({**skill, "name": "duplicate", "capabilities": ["code.review", "text.generate"]})
        explanation = explain(plan, self.requirements)
        self.assertEqual(explanation["redundant"], [skill["name"], "duplicate"])
        model = next(r for r in explanation["removals"] if r["name"] == "qwen-artifact")
        self.assertEqual(model["missingCapabilities"], ["text.generate"])
        plan["components"].pop()
        self.assertFalse(explain(plan, self.requirements)["redundant"])

    def test_no_inferred_price_or_evaluation_and_no_setting_values(self):
        self.entries["review-change"]["spec"]["settings"]["instructions"] = "Only in the manifest."
        report = self.explanation()
        self.assertEqual(report["evaluation"], "candidate")
        self.assertIsNone(report["estimatedCost"])
        self.assertTrue(report["costReason"])
        self.assertNotIn("Only in the manifest.", json.dumps(report))
        plan = self.fixture.plan()
        original = plan.pop("fingerprint")
        payload = {"plan": plan, "brief": self.fixture.task["brief"], "requirements": self.requirements}
        self.assertEqual(original, digest(payload))
        plan["composition"]["evaluation"] = "changed"
        self.assertNotEqual(original, digest(payload))

    def test_rejects_unresolved_or_out_of_scope_plans(self):
        plan = self.fixture.plan()
        for overrides in ({"ready": False}, {"source": "project"}, {"source": "supplied"}):
            with self.subTest(overrides=overrides), self.assertRaises(ValueError):
                explain({**plan, **overrides}, self.requirements)
        for category in ("KnowledgeSource", "Tool", "Permission"):
            with self.subTest(category=category), self.assertRaises(ValueError):
                explain({**plan, "components": [*plan["components"], {"category": category, "name": "extra"}]},
                        self.requirements)


if __name__ == "__main__":
    unittest.main()
