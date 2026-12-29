"""Ask for visual evidence when a criterion explicitly names the required deliverable."""

import unittest

from hybridteam_workspace.delivery_profiles import contract_preview, expected_evidence


class VisualContract(unittest.TestCase):
    def test_flow_diagrams_are_not_plain_documents(self):
        for criterion in ("Diagrama de fluxo", "Entregar fluxograma", "Diagramas de fluxo",
                          "Show a flow diagram", "Show flowcharts", "Process flow chart"):
            with self.subTest(criterion=criterion):
                self.assertEqual(expected_evidence(criterion, ["docs"]), ["flow"])
        for criterion in ("workflow", "cash flow", "Fluxo de caixa", "Fluxogramador", "Diagramar a página"):
            self.assertEqual(expected_evidence(criterion, ["docs"]), ["document"])

    def test_before_after_is_distinct_from_a_flow_and_from_an_execution(self):
        criteria = [
            "Imagens de antes e depois", "Mostrar imagens antes e depois",
            "Compare before and after images", "Show before-and-after images",
        ]
        for criterion in criteria:
            with self.subTest(criterion=criterion):
                self.assertEqual(expected_evidence(criterion, ["docs"]), ["screenshots"])
        self.assertEqual(expected_evidence("before and after", ["docs"]), ["document"])
        self.assertEqual(expected_evidence("Imagem do produto", ["docs"]), ["document"])
        self.assertEqual(expected_evidence("Fluxograma e imagens antes e depois", ["docs"]), ["screenshots", "flow"])
        self.assertEqual(expected_evidence("Fluxograma do CI", ["ci"]), ["report"])
        task = {"status": {"classification": "document"}, "spec": {"brief": {
            "acceptance": "Fluxograma\nImagens antes e depois\nDescrever a alteração"}}}
        result = contract_preview(task)
        self.assertEqual([row["expected"] for row in result["criteria"]],
                         [["flow"], ["screenshots"], ["document"]])
        task["status"] = {"reviewType": "change"}
        self.assertTrue(all(row["expected"] == ["patch", "test"] for row in contract_preview(task)["criteria"]))
