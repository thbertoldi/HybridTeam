"""The evidence a reviewer should look for is specific to each acceptance criterion."""

import unittest

from hybridteam_workspace import delivery_profiles as profiles


class ReviewExpectations(unittest.TestCase):
    def expected(self, text, fallback):
        self.assertTrue(hasattr(profiles, "expected_evidence"), "Criterion-specific expectations missing")
        return profiles.expected_evidence(text, fallback)

    def test_distinct_criteria_on_the_same_task(self):
        task = ["ui", "performance", "change"]
        self.assertEqual(self.expected("Comparar a tela antes e depois", task), ["screenshots"])
        self.assertEqual(self.expected("A latência p95 caiu?", task), ["measurement"])
        self.assertEqual(self.expected("Executar o teste de regressão", task), ["test"])
        self.assertEqual(self.expected("Rever o diagrama da arquitetura", task), ["flow"])
        self.assertEqual(self.expected("Confirmar a correção", task), ["patch", "test"])
        self.assertEqual(task, ["ui", "performance", "change"])

    def test_match_portuguese_and_english_without_reading_untrusted_artifacts(self):
        self.assertEqual(self.expected("Screenshots of each screen and latency", ["docs"]),
                         ["screenshots", "measurement"])
        self.assertEqual(self.expected("MEDIR DESEMPENHO E ANEXAR CAPTURA DA TELA", []),
                         ["screenshots", "measurement"])
        self.assertEqual(self.expected("Compare the deployment to the architecture diagram", ["docs"]), ["flow"])
        self.assertEqual(self.expected("O documento cobre a migração", ["docs", "ui"]), ["document"])
        self.assertEqual(self.expected("Keep the same examples", ["docs"]), ["document"])
        self.assertEqual(self.expected("Check report latency", ["ci"]), ["report"])
        self.assertEqual(self.expected("Check the analyzed code", ["review"]), ["findings"])
        self.assertEqual(self.expected("Assess behavior", ["tests"]), ["test"])
        self.assertEqual(self.expected("Read the result", ["unrecognized"]), ["artifact"])
        self.assertEqual(self.expected("A screenreader", []), ["artifact"])
        self.assertEqual(self.expected("Check claims", []), ["artifact"])

    def test_fixed_patch_task_is_bound_to_its_test_not_technical_terms_in_the_requirement(self):
        task = {
            "status": {"reviewType": "change", "classification": "engineering"},
            "spec": {"brief": {"acceptance": "Map ui to screenshots, infrastructure to flow."}},
        }
        pre = profiles.contract_preview(task)
        self.assertEqual(pre["type"], "change")
        self.assertEqual(pre["criteria"][0]["expected"], ["patch", "test"])
        task["status"]["plan"] = {"agent": "codex-patch-author", "requiredCapabilities": ["code.revise"]}
        self.assertEqual(profiles.contract_preview(task), pre)

    def test_scope_hints_use_requested_results_and_never_claim_a_run_or_a_grant(self):
        task = {"status": {"reviewType": "change"}, "spec": {}}
        mixed = "Review the API and write a migration guide."
        brief = {"outcome": "Correct the label and its translations.", "acceptance": "Check EN.\nCheck PT.",
                 "context": mixed + " Hand off to another team after the contract is approved."}
        view = profiles.contract_preview(task, brief)
        self.assertEqual(view["scope"], {"outcomes": [], "boundaries": []})
        self.assertEqual([c["expected"] for c in view["criteria"]], [["patch", "test"]] * 2)
        self.assertEqual(task, {"status": {"reviewType": "change"}, "spec": {}})
        self.assertNotIn("scope", profiles.contract_preview(task, brief, report=True))
        for outcome in (mixed, "Revise a API e escreva um guia de migração."):
            preview = profiles.contract_preview(task, {"outcome": outcome, "acceptance": "Check both."})
            self.assertEqual(preview["scope"], {"outcomes": ["API review", "Migration guide"], "boundaries": []})

    def test_only_explicit_boundaries_warrant_a_handoff_question(self):
        task = {"spec": {}, "status": {"classification": "document"}}
        for outcome in ("Hand off to another team after the contract is approved.",
                        "Repasse para outra equipe após a aprovação do contrato."):
            preview = profiles.contract_preview(task, {"outcome": outcome})
            self.assertEqual(preview["scope"], {"outcomes": [], "boundaries": ["dependency", "handoff"]})
        for outcome in ("First update the title. Then correct the labels.", "Propose a small fix.",
                        "Do not hand off to another team.", "If necessary, hand off to another team.",
                        "Não repasse para outra equipe.", "Revise a API e, se necessário, escreva um guia de migração."):
            with self.subTest(outcome=outcome):
                self.assertNotIn("scope", profiles.contract_preview(task, {"outcome": outcome}))

    def test_exact_unique_passages_are_reading_aids_never_inferred_from_order(self):
        from hybridteam_workspace.evidence import document_passages
        criteria = [{"id": "C1"}, {"id": "C2"}]
        doc = {"artifact": "Result one. Result two.", "reviewCriteria": ["Second", "First"], "criterionLinks": [
            {"criterion": "C2", "quote": "Result two."}, {"criterion": "C1", "quote": "Result one."},
        ]}
        linked = document_passages(doc, criteria)
        self.assertEqual(linked["C1"], {"text": "Result one.", "source": "agent"})
        self.assertEqual(linked["C2"]["text"], "Result two.")
        for quote in ["Result", "Missing", "", None]:
            doc["criterionLinks"] = [{"criterion": "C1", "quote": quote}]
            self.assertFalse(document_passages(doc, criteria))
        doc["criterionLinks"] = [{"criterion": key, "quote": "Result two."} for key in ["C1", "C1", "C3"]]
        self.assertFalse(document_passages(doc, criteria))
        del doc["criterionLinks"]
        self.assertFalse(document_passages(doc, criteria))
        doc["artifact"] = "## C2 · Second\nTwo\n## C1 · First\nOne\n## C10\nTen"
        self.assertEqual(document_passages(doc, criteria)["C1"]["text"], "## C1 · First\nOne")
        doc["artifact"] += "\n## C2\nAnother second section."
        self.assertNotIn("C2", document_passages(doc, criteria))

    def test_task_language_follows_the_request_not_code_samples(self):
        from hybridteam_workspace.request_language import portuguese
        self.assertTrue(portuguese("Corrija o teste de integração\n```Make this work in the new build.```"))
        self.assertTrue(portuguese("Faça uma revisão do PR"))
        self.assertFalse(portuguese("Please fix the failing tests\n```Crie uma revisão da entrega.```"))
        self.assertFalse(portuguese("Make the report easier to read"))
