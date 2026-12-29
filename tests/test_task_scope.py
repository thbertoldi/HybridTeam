"""Try to change an engineering decision through an irrelevant Case or an arbitrary skill name."""

import unittest
from copy import deepcopy

import test_engineering
from run_substrate import prompt_for


class ScopeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_engineering.EngineeringTest.setUpClass()

    def setUp(self):
        self.project = test_engineering.EngineeringTest()
        self.project.setUp()
        self.project.task["requirements"]["preferredAgent"] = "engineering-executor"

    def add(self, name, instruction, terms=None, excluded="preview"):
        skill = deepcopy(self.project.entries["review-change"])
        skill["metadata"].update(name=name, uid=f"{name}-uid")
        settings = skill["spec"]["settings"]
        settings["instructions"] = instruction
        if terms:
            settings.update(scopeRequiredTerms=terms, scopeExcludedTerms=excluded)
        self.project.entries[name] = skill
        spec = self.project.entries["engineering-executor"]["spec"]
        spec["components"].append(name)
        spec["componentVersions"][name] = skill["spec"]["version"]

    def instructions(self):
        plan = self.project.plan()
        self.assertTrue(plan["ready"], plan["gaps"])
        _, skills = prompt_for(self.project.task, plan, "test")
        return [s["instructions"] for s in skills]

    def test_names_do_not_determine_which_specialist_the_executor_receives(self):
        for api, ui in (("aaa", "zzz"), ("zzz", "aaa")):
            with self.subTest(api=api):
                self.setUp()
                self.add(api, "Inspect payload compatibility.", "API contract, review")
                self.add(ui, "Inspect keyboard focus.", "CSS layout, review")
                self.assertEqual(self.instructions(), ["Inspect payload compatibility."])
                self.project.task["brief"]["outcome"] = "Review the CSS layout."
                self.assertEqual(self.instructions(), ["Inspect keyboard focus."])
                self.project.task["requirements"]["requiredSkills"] = [api]
                self.assertFalse(self.project.plan()["ready"])

    def test_ambiguity_needs_a_choice_and_the_answer_changes_the_prompt(self):
        self.add("other", "Inspect different behavior.")
        plan = self.project.plan()
        self.assertFalse(plan["ready"])
        self.assertIn("Which skill", " ".join(plan["gaps"]))
        self.project.task["requirements"]["requiredSkills"] = ["other"]
        self.assertEqual(self.instructions(), ["Inspect different behavior."])

    def test_reuse_can_change_or_confirm_the_catalog_choice(self):
        case = self.project.case()
        plan = self.project.plan()
        self.assertEqual(plan["adaptation"]["catalogComparison"], {
            "agent": "engineering-executor", "effect": "changed", "promptChanged": False,
            "added": ["z-review-interfaces"], "removed": ["review-change"]})
        self.project.task["requirements"]["requiredSkills"] = ["z-review-interfaces"]
        self.assertEqual(self.project.plan()["adaptation"]["catalogComparison"]["effect"], "unchanged")
        case["status"]["decision"] = "Rejected"
        self.assertIsNone(self.project.plan()["adaptation"]["case"])

    def test_case_can_change_the_actual_executor_prompt(self):
        self.project.task["requirements"].pop("preferredAgent")
        case = self.project.case()
        alternate = "engineering-executor-compatible"
        names = [alternate, "review-change"]
        case["spec"].update(components=names, componentVersions={
            name: self.project.entries[name]["spec"]["version"] for name in names})
        choice, initial = self.project.plan(), self.project.plan("disabled")
        delta = choice["adaptation"]["catalogComparison"]
        self.assertEqual(choice["agent"], alternate)
        self.assertEqual(delta["agent"], initial["agent"])
        self.assertTrue(delta["promptChanged"])
        self.assertNotEqual(prompt_for(self.project.task, choice, "trial")[0],
                            prompt_for(self.project.task, initial, "trial")[0])

    def test_matching_specialist_on_another_profile_beats_the_general_catalog(self):
        self.add("zzz", "Inspect API compatibility.", "API contract, review")
        self.project.task["requirements"].pop("preferredAgent")
        agent = self.project.entries["engineering-executor"]["spec"]
        other = self.project.entries["engineering-executor-compatible"]["spec"]
        agent["components"].remove("zzz")
        other["components"].append("zzz")
        other["componentVersions"]["zzz"] = agent["componentVersions"].pop("zzz")
        self.assertEqual(self.instructions(), ["Inspect API compatibility."])
        self.assertEqual(self.project.plan()["agent"], "engineering-executor-compatible")

    def test_equally_applicable_cases_do_not_resolve_conflicting_instructions_by_name(self):
        self.project.case()
        self.project.entries["z-review-interfaces"]["spec"]["settings"]["instructions"] = "Check only the payload."
        competing = self.project.copy_case("a-contract")
        competing["spec"]["components"] = ["engineering-executor", "review-change"]
        competing["spec"]["componentVersions"]["review-change"] = "1.0.0"
        self.assertFalse(self.project.plan("disabled")["ready"])
        for reverse in (False, True):
            if reverse:
                a, b = [self.project.entries[key]["spec"]["settings"] for key in ("z-review-interfaces", "review-change")]
                a["instructions"], b["instructions"] = b["instructions"], a["instructions"]
            plan = self.project.plan()
            self.assertFalse(plan["ready"])
            self.assertIn("Which skill", " ".join(plan["gaps"]))
            self.assertFalse(plan["deliveryContract"]["allowedOperations"])
        self.project.task["requirements"]["requiredSkills"] = ["review-change"]
        self.assertEqual(self.instructions(), ["Check only the payload."])

    def test_large_cover_requires_a_narrower_request_before_binding(self):
        profile = self.project.entries["engineering-executor"]["spec"]
        caps = [f"review.section{i}" for i in range(6)]
        profile["capabilities"].extend(caps)
        self.project.fit["capabilities"] = caps
        for i in range(36):
            key = f"section-{i}"
            self.add(key, f"Review section {i}.")
            self.project.entries[key]["spec"]["capabilities"] = [caps[i % 6]]
        plan = self.project.plan()
        self.assertFalse(plan["ready"])
        self.assertIn("too many skill combinations", " ".join(plan["gaps"]))
        self.project.task["requirements"]["requiredSkills"] = [f"section-{i}" for i in range(6)]
        self.assertTrue(self.project.plan()["ready"])

    def test_materials_can_veto_but_cannot_establish_relevance(self):
        case = self.project.case()
        self.project.task["requirements"]["materials"] = "Review the API contract. CSS layout."
        self.assertIsNone(self.project.plan()["adaptation"]["case"])
        self.project.task["requirements"]["materials"] = "Review the API contract."
        self.project.task["brief"]["outcome"] = "Review page sizes."
        self.assertIsNone(self.project.plan()["adaptation"]["case"])
        self.project.task["brief"]["outcome"] = "Review the API contract."
        case["spec"]["settings"]["scopeRequiredTerms"] = "API.*"
        self.assertIsNone(self.project.plan()["adaptation"]["case"])

    def test_prompt_changes_for_a_real_scope_choice_with_ambiguous_baseline(self):
        self.project.case()
        self.project.entries["z-review-interfaces"]["spec"]["settings"]["instructions"] = "Check the response body."
        plan = self.project.plan()
        self.assertEqual(plan["adaptation"]["catalogComparison"]["effect"], "unavailable")
        self.assertEqual(self.instructions(), ["Check the response body."])
        self.assertFalse(self.project.plan("disabled")["ready"])
