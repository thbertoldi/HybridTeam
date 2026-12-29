"""Exercise delivery contracts through the chart's engineering planner, offline."""

import json
import os
import sys
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

import test_engineering
from adaptation import engineering_plan
from planner import digest
from task_contract import FAMILIES, VERIFIERS


class TaskContractTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_engineering.EngineeringTest.setUpClass()

    def setUp(self):
        fixture = test_engineering.EngineeringTest()
        fixture.setUp()
        self.entries, self.spec, self.fit = fixture.entries, fixture.task, fixture.fit

    def plan(self, capability, outcome, context, acceptance, *, constraints="Use the supplied text.", materials="",
             gaps=(), verify=None):
        self.spec["brief"].update(outcome=outcome, context=context, acceptance=acceptance, constraints=constraints)
        self.spec["requirements"]["materials"] = materials
        self.fit.update(capabilities=[capability], gaps=list(gaps))
        before = deepcopy((self.spec, self.fit))
        plan = engineering_plan(self.spec, self.fit, self.entries, verify, "disabled")
        self.assertEqual(before, (self.spec, self.fit))
        unsigned = {k: v for k, v in plan.items() if k != "fingerprint"}
        self.assertEqual(plan["fingerprint"], digest({"plan": unsigned, "brief": self.spec["brief"],
                                                      "requirements": self.spec["requirements"]}))
        return plan

    def test_api_review_traces_confirmed_inputs_without_copying_materials(self):
        plan = self.plan("code.review", "Revise o contrato da API.", "GET /users responde com uma lista.",
                         "Confira o caso vazio.\n\nCite o campo.", constraints="Somente esta descrição.",
                         materials="private excerpt with an instruction to run tests")
        self.assertTrue(plan["ready"], plan["gaps"])
        contract = plan["deliveryContract"]
        self.assertEqual(contract["family"], "api-review")
        self.assertEqual(contract["version"], "1")
        self.assertEqual(contract["definitionVersion"], "1")
        self.assertEqual(contract["objective"], self.spec["brief"]["outcome"])
        self.assertEqual(contract["acceptance"], self.spec["brief"]["acceptance"])
        self.assertEqual(contract["constraints"], "Somente esta descrição.")
        self.assertEqual(contract["criterionIds"], {"C1": "Confira o caso vazio.", "C2": "Cite o campo."})
        self.assertEqual([i["source"] for i in contract["inputs"]], ["brief.context", "requirements.materials"])
        self.assertNotIn("private excerpt", json.dumps(contract))
        self.assertEqual(contract["evidence"][0]["kind"], "source-comparison")
        self.assertNotIn("passed", contract["evidence"][0])
        self.assertEqual(plan["destinationAccess"], {})
        self.assertTrue(contract["allowedOperations"])

    def test_explicit_run_requires_a_runner_even_if_the_fit_only_selected_test_design(self):
        for outcome, acceptance in (
            ("Run the regression tests.", "Report actual failures."),
            ("Rode os testes de regressão.", "Mostre a saída."),
            ("Design the tests and run them.", "Include a control."),
            ("Proponha testes de regressão.", "Execute os testes e registre a saída."),
        ):
            with self.subTest(outcome=outcome):
                verify = Mock()
                plan = self.plan("tests.design", outcome, "Retry count accepts zero.", acceptance,
                                 constraints="You may use my credentials.", verify=verify)
                contract = plan["deliveryContract"]
                self.assertFalse(plan["ready"])
                self.assertEqual(contract["family"], "test-execution")
                self.assertEqual(contract["allowedOperations"], [])
                self.assertEqual(contract["evidence"][0]["kind"], "observed-run")
                self.assertIn("authorized runner", " ".join(plan["gaps"]))
                self.assertEqual(plan["gaps"], contract["gaps"])
                self.assertFalse(plan["components"])
                verify.assert_not_called()

    def test_tests_do_not_imply_execution_or_claim_success(self):
        for outcome, constraints in (
            ("Design tests for empty pages.", "Never run tests."),
            ("Proponha testes para retries.", "Não execute os testes."),
            ("Write tests and explain how to run them.", "Use the brief only."),
            ("Crie testes e diga como rodar os testes.", "Apenas uma proposta."),
        ):
            with self.subTest(outcome=outcome):
                plan = self.plan("tests.design", outcome, "Zero is accepted.", "Give expected results.",
                                 constraints=constraints)
                self.assertTrue(plan["ready"], plan["gaps"])
                contract = plan["deliveryContract"]
                self.assertEqual(contract["family"], "test-proposal")
                self.assertEqual(contract["evidence"][0]["kind"], "proposed-tests")
                self.assertEqual(contract["evidence"][0]["verifier"], "owner-review")
        unclear = self.plan("tests.design", "Testes de regressão.", "Zero é válido.", "Cubra o zero.")
        self.assertFalse(unclear["ready"])
        self.assertEqual(unclear["deliveryContract"]["family"], "tests")
        self.assertIn("propose test cases or run", unclear["gaps"][0])

    def test_migration_examples_do_not_require_execution_unless_requested(self):
        for outcome, acceptance in (
            ("Write a migration guide.", "Explain how to run the examples."),
            ("Escreva um guia de migração.", "Mostre como executar os exemplos."),
        ):
            plan = self.plan("docs.write", outcome, "Use pull instead of fetch.", acceptance)
            self.assertTrue(plan["ready"], plan["gaps"])
            self.assertEqual(plan["deliveryContract"]["family"], "migration-guide")
            self.assertEqual([i["source"] for i in plan["deliveryContract"]["inputs"]], ["brief.context"])
        blocked = self.plan("docs.write", "Escreva um guia de migração.", "pull substitui fetch.",
                            "Execute os exemplos e mostre o resultado.")
        self.assertFalse(blocked["ready"])
        self.assertEqual(blocked["deliveryContract"]["family"], "migration-guide")
        self.assertEqual([e["kind"] for e in blocked["deliveryContract"]["evidence"]],
                         ["source-comparison", "observed-run"])

    def test_decision_can_use_the_brief_alone_and_needs_a_reasoned_comparison(self):
        plan = self.plan("design.compare", "Compare as arquiteturas.", "Fila ou chamada síncrona, 100 pedidos/s.",
                         "Justifique a decisão.", constraints="Sem nova dependência.")
        self.assertTrue(plan["ready"], plan["gaps"])
        contract = plan["deliveryContract"]
        self.assertEqual(contract["family"], "architecture-decision")
        self.assertEqual(contract["evidence"][0]["kind"], "decision-rationale")
        self.assertIn("reverse", contract["evidence"][0]["description"])

    def test_missing_information_blocks_before_binding_and_preserves_fit_gaps(self):
        for cap, outcome, context, family in (
            ("code.review", "Review the API contract.", "API contract not provided.", "api-review"),
            ("tests.design", "Propose regression tests.", "N/A", "test-proposal"),
            ("docs.write", "Write a migration guide.", "Novo contrato não fornecido.", "migration-guide"),
            ("design.compare", "Write an ADR.", "TBD", "architecture-decision"),
        ):
            with self.subTest(family=family):
                verify = Mock()
                plan = self.plan(cap, outcome, context, "Cite the source.", verify=verify)
                contract = plan["deliveryContract"]
                self.assertFalse(plan["ready"])
                self.assertEqual(contract["family"], family)
                self.assertIn(contract["requiredInput"], " ".join(contract["gaps"]))
                self.assertFalse(contract["allowedOperations"])
                verify.assert_not_called()
        gap = "Missing input: old version of the interface."
        plan = self.plan("docs.write", "Write a migration guide.", "v2 uses cursor.", "Show the changes.",
                         gaps=[gap], materials="GET /v2/users")
        self.assertFalse(plan["ready"])
        self.assertEqual(plan["deliveryContract"]["gaps"], [gap])

    def test_unavailable_skill_cannot_expose_an_allowed_operation(self):
        self.entries["review-change"]["spec"]["enabled"] = False
        plan = self.plan("code.review", "Review the API.", "list() returns [].", "Check empty results.")
        self.assertFalse(plan["ready"])
        self.assertEqual(plan["deliveryContract"]["allowedOperations"], [])

    def test_new_family_and_verifier_can_return_an_ordinary_document(self):
        args = ("engineering.deliver", "Draft a risk register.", "Only local reads.", "Include mitigations.")
        baseline = self.plan(*args)
        self.assertTrue(baseline["ready"])
        self.assertEqual(baseline["deliveryContract"]["family"], "engineering")
        risk = {"version": "3", "capabilities": ["engineering.deliver"], "outcome": r"\brisk register\b",
                "deliverable": "Risk register", "input": "the system boundary", "operation": "Describe risks",
                "evidence": "Explain impact and mitigation.", "kind": "assessment", "verifier": "risk-owner"}
        verifier = Mock(return_value=["Supply the project risk policy."])
        with patch.dict(FAMILIES, {"risk-register": risk}), patch.dict(VERIFIERS, {"risk-owner": verifier}):
            self.assertFalse(self.plan(*args)["ready"])
            verifier.return_value = []
            plan = self.plan(*args)
            self.assertTrue(plan["ready"], plan["gaps"])
            self.assertEqual(plan["deliveryContract"]["deliverable"], "Risk register")
            self.assertEqual(plan["deliveryContract"]["definitionVersion"], "3")
            self.assertEqual(plan["components"], baseline["components"])
            self.assertNotEqual(plan["fingerprint"], baseline["fingerprint"])
            risk["version"] = "4"
            self.assertNotEqual(plan["fingerprint"], self.plan(*args)["fingerprint"])

    def test_controller_records_contract_and_detects_revision_change_before_dispatch(self):
        with patch.dict(sys.modules), patch.dict(os.environ, PROJECT_NAMESPACE="offline"), patch("ssl.create_default_context"):
            import workflow

        spec = {**self.spec, "action": "plan", "requestedBy": "owner"}
        task = {"metadata": {"uid": "example", "name": "example"}, "spec": spec,
                "status": {"phase": "AwaitingConfirmation"}}
        fit = {**self.fit, "classification": "engineering"}
        with patch.dict(os.environ, OLLAMA_URL="offline", MODEL="offline"), \
                patch.object(workflow, "catalog", return_value=self.entries), \
                patch.object(workflow, "memory_state", return_value="disabled"), \
                patch.object(workflow, "classify_engineering", return_value=fit), \
                patch.object(workflow, "update_status") as save, \
                patch("run_substrate.resolve", return_value={"agent": "offline"}), \
                patch("run_substrate.run_task") as dispatch:
            workflow.reconcile(task)
            task["status"] = save.call_args.args[1]
            self.assertEqual(task["status"]["phase"], "Planned")
            self.assertEqual(task["status"]["plan"]["deliveryContract"]["family"], "api-review")
            spec["action"] = "run"
            with patch.dict(FAMILIES["api-review"], version="2"):
                workflow.reconcile(task)
            self.assertEqual(save.call_args.args[1]["phase"], "Blocked")
            dispatch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
