"""Describe multiple proposed outputs without changing how a task is executed."""

import unittest
from copy import deepcopy
from unittest.mock import patch

import test_engineering
from run_substrate import prompt_for
from task_contract import delivery_contract

MIXED = "Review the API contract and write a migration guide."
CAPABILITIES = ["code.review", "docs.write"]


class TaskBreakdownTest(unittest.TestCase):
    def contract(self, outcome, capabilities=CAPABILITIES, **fields):
        brief = {"outcome": outcome, "context": "v2 uses cursors.", "constraints": "Use supplied text.",
                 "acceptance": "Check compatibility.\nShow an example.", **fields}
        return delivery_contract(brief, {"source": "brief", "materials": MIXED}, capabilities)

    def test_review_and_guide_are_distinct_descriptions_in_one_contract(self):
        for outcome in (MIXED, "Revise o contrato da API e escreva um guia de migração."):
            with self.subTest(outcome=outcome):
                contract = self.contract(outcome)
                self.assertEqual(contract["family"], "api-review")
                self.assertEqual(contract["workItems"], [
                    {"id": "part-code-review", "capability": "code.review",
                     "deliverable": "API review", "state": "proposed"},
                    {"id": "part-docs-write", "capability": "docs.write",
                     "deliverable": "Migration guide", "state": "proposed"},
                ])
                self.assertEqual(contract["criterionIds"], {"C1": "Check compatibility.", "C2": "Show an example."})
                self.assertTrue(set(contract["criterionIds"]).isdisjoint(i["id"] for i in contract["workItems"]))

    def test_preserve_request_order_without_numbering_criteria_or_duplicate_work(self):
        outcome = "Escreva um guia de migração. Revise a API. Revise a API e proponha testes."
        caps = ["tests.design", "code.review", "docs.write", "code.review", "evidence.prepare"]
        items = self.contract(outcome, caps, acceptance="One criterion only.")["workItems"]
        self.assertEqual([i["id"] for i in items], ["part-docs-write", "part-code-review", "part-tests-design"])
        self.assertEqual(items, self.contract(outcome, set(caps))["workItems"])
        self.assertTrue(all(i["state"] == "proposed" for i in items))

    def test_single_fit_and_support_capabilities_keep_the_original_contract(self):
        baseline = self.contract(MIXED, ["code.review"])
        self.assertNotIn("workItems", baseline)
        extra = ["engineering.deliver", "evidence.prepare", "agent.execute", "text.generate", "unknown.capability"]
        self.assertEqual(baseline, self.contract(MIXED, ["code.review", *extra]))
        self.assertNotIn("workItems", self.contract(MIXED, extra))

    def test_ambiguous_fit_does_not_turn_mentions_into_an_explicit_request(self):
        for outcome in ("Review the API contract for the migration guide.",
                        "Review the API and do not write a migration guide.",
                        "Revise a API sem escrever um guia de migração.",
                        "Review the API and, if needed, write a migration guide.",
                        "Revise a API e, se necessário, escreva um guia de migração.",
                        "Explain how to review an API and write a migration guide.",
                        "API. Migration. Guide."):
            with self.subTest(outcome=outcome):
                contract = self.contract(outcome, acceptance=MIXED, context=MIXED)
                items = contract["workItems"]
                self.assertTrue(all(i["state"] == "needs-confirmation" for i in items))
                self.assertNotIn("Migration guide", [i["deliverable"] for i in items])
                self.assertEqual(contract["gaps"], [])

    def test_partial_match_preserves_unresolved_capability_without_granting_it_work(self):
        caps = ["design.compare", "code.revise", "tests.design", "engineering.deliver"]
        parts = self.contract("Compare architectures and propose a patch.", caps)["workItems"]
        self.assertEqual([(i["capability"], i["state"]) for i in parts], [
            ("design.compare", "proposed"), ("code.revise", "proposed"), ("tests.design", "needs-confirmation")
        ])

    def test_a_requested_run_stays_blocked(self):
        contract = self.contract(MIXED, acceptance="Run the tests.")
        self.assertEqual(contract["family"], "test-execution")
        self.assertEqual(contract["allowedOperations"], [])
        self.assertTrue(contract["gaps"])
        self.assertEqual([i["capability"] for i in contract["workItems"]], CAPABILITIES)

    def test_edits_and_verification_share_one_result(self):
        caps = ["code.revise", "tests.design", "evidence.prepare"]
        for outcome in ("Propose a patch and write regression tests.",
                        "Proponha uma correção e escreva testes de regressão.",
                        "Write a fix and propose tests as a single change.",
                        "Proponha uma correção e escreva testes em uma única entrega."):
            with self.subTest(outcome=outcome):
                contract = self.contract(outcome, caps, acceptance="Keep zero.\nReject negative input.")
                self.assertNotIn("workItems", contract)
                self.assertEqual(contract["criterionIds"], {"C1": "Keep zero.", "C2": "Reject negative input."})
                self.assertFalse(contract["gaps"])
        blocked = self.contract("Propose a patch and write regression tests.", caps, acceptance="Run the tests.")
        self.assertFalse(blocked["allowedOperations"])
        self.assertTrue(blocked["gaps"])
        self.assertNotIn("workItems", blocked)

    def test_requested_test_plan_can_be_reviewed_separately_from_a_change(self):
        for outcome in ("Propose a patch and write a separate test plan.",
                        "Proponha uma correção e escreva um plano de testes."):
            parts = self.contract(outcome, ["code.revise", "tests.design"])["workItems"]
            self.assertEqual([p["deliverable"] for p in parts], ["Proposed code change", "Test plan"])
            self.assertTrue(all(p["state"] == "proposed" for p in parts))

    def test_two_documents_may_share_one_capability_but_repeated_mentions_are_not_work(self):
        for outcome in ("Write a README and write a migration guide. Write the README.",
                        "Write a README and a migration guide.",
                        "Escreva um README e um guia de migração.",
                        "Escreva um README e escreva um guia de migração. Escreva o README."):
            parts = self.contract(outcome, ["docs.write"])["workItems"]
            self.assertEqual([p["deliverable"] for p in parts], ["README", "Migration guide"])
            self.assertEqual(len({p["id"] for p in parts}), 2)
            self.assertTrue(all(p["capability"] == "docs.write" for p in parts))
            self.assertTrue(all(p["state"] == "proposed" for p in parts))

    def test_grouping_applies_to_the_change_and_its_checks_only(self):
        for outcome in ("Write a fix and tests as one change. Write a migration guide.",
                        "Escreva uma correção e testes como uma única entrega. Escreva um guia de migração."):
            parts = self.contract(outcome, ["code.revise", "tests.design", "docs.write"])["workItems"]
            self.assertEqual([p["deliverable"] for p in parts], ["Proposed code change", "Migration guide"])
        negative = MIXED + " Do not treat these as one deliverable."
        self.assertEqual(self.contract(negative)["workItems"], self.contract(MIXED)["workItems"])


class PlannedBreakdownTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_engineering.EngineeringTest.setUpClass()

    def test_description_changes_the_plan_fingerprint_but_not_the_executor_or_prompt(self):
        fixture = test_engineering.EngineeringTest()
        fixture.setUp()
        fixture.task["brief"]["outcome"] = MIXED
        fixture.fit["capabilities"] = CAPABILITIES
        before = deepcopy((fixture.task, fixture.fit))
        with patch("task_contract.proposed_parts", return_value=[]):
            original = fixture.plan()
        plan = fixture.plan()
        self.assertTrue(plan["ready"], plan["gaps"])
        self.assertEqual(before, (fixture.task, fixture.fit))
        self.assertEqual(prompt_for(fixture.task, plan, ""), prompt_for(fixture.task, original, ""))
        self.assertNotEqual(plan.pop("fingerprint"), original.pop("fingerprint"))
        self.assertEqual(len(plan["deliveryContract"].pop("workItems")), 2)
        self.assertEqual(plan, original)


if __name__ == "__main__":
    unittest.main()
