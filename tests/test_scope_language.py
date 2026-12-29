"""Guard against offers and specialist instructions based on a negated request."""

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog/files"))
import task_scope
from case_intake import suggest_case
from task_scope import TaskScope


API = {"scopeRequiredTerms": "API contract, review", "scopeExcludedTerms": "preview"}
CONTRATO = {"scopeRequiredTerms": "contrato da API, revise", "scopeExcludedTerms": "prévia"}
GUIDE = {"intakeRequiredTerms": "migration guide, command", "intakeExcludedTerms": "preview",
         "intakeActionPhrases": "rename the command, command rename"}
GUIA = {"intakeRequiredTerms": "guia de migração, comando", "intakeExcludedTerms": "prévia",
        "intakeActionPhrases": "renomear o comando"}


class ScopeLanguageTest(unittest.TestCase):
    def test_neither_anchor_nor_support_can_come_from_a_negated_clause(self):
        for settings, outcome, context in (
            (API, "Review the CLI, not the API contract.", ""),
            (API, "Don't review the API contract.", "Review the CLI."),
            (API, "Describe the API contract.", "Never review the CLI."),
            (CONTRATO, "Revise a CLI, não o contrato da API.", ""),
            (CONTRATO, "Não revise o contrato da API.", "Revise a CLI."),
            (CONTRATO, "Explique o contrato da API.", "Não revise a CLI."),
        ):
            with self.subTest(outcome=outcome):
                scope = TaskScope({"outcome": outcome, "context": context}, "Review the API contract.")
                self.assertFalse(scope.applies(settings, generic=True))
                self.assertTrue(scope.applies({}, generic=True))

    def test_unrelated_negation_preserves_the_requested_subject(self):
        for settings, outcome in (
            (API, "Review the API contract, not the CLI."),
            (API, "Review the API contract without editing the CLI."),
            (API, "Don't edit the CLI, but review the API contract."),
            (API, "Review the API contract and do not edit the CLI."),
            (CONTRATO, "Revise a mudança no contrato da API, não a CLI."),
            (CONTRATO, "Revise o contrato da API sem editar a CLI."),
            (CONTRATO, "Não edite a CLI, mas revise o contrato da API."),
            (CONTRATO, "Revise o contrato da API e não edite a CLI."),
        ):
            with self.subTest(outcome=outcome):
                self.assertTrue(TaskScope({"outcome": outcome}, "").applies(settings))

    def test_offer_needs_an_affirmative_action_and_no_conflicting_instruction(self):
        for settings, outcome, action, veto, unrelated in (
            (GUIDE, "Write a migration guide.", "Rename the command.", "Don’t rename the command.",
             "Do not rename the database."),
            (GUIA, "Escreva o guia de migração.", "Renomear o comando.", "Não renomear o comando.",
             "Nunca renomear o banco."),
        ):
            entry = {
                "metadata": {"name": "guide", "namespace": "demo", "generation": 1, "uid": "revision"},
                "spec": {"category": "Case", "version": "1", "reference": "fixture://guide",
                         "settings": {**settings, "intakeQuestion": "Compare the commands?",
                                      "intakeReason": "A rename can break scripts.",
                                      "intakeAcceptance": "Show the new command."}},
                "status": {"decision": "Approved", "observedGeneration": 1, "approvedBy": "owner"},
            }

            def offer(context, materials="", constraints="", acceptance=""):
                brief = {"outcome": outcome, "context": context, "constraints": constraints}
                return suggest_case({"guide": entry}, "demo", brief, materials, acceptance or "Check the examples.")

            with self.subTest(outcome=outcome):
                self.assertIsNone(offer(veto))
                self.assertIsNone(offer(action, materials=veto))
                self.assertIsNone(offer(action, constraints=veto))
                self.assertIsNone(offer(action, acceptance=veto))
                self.assertIsNone(offer("", materials=action))
                self.assertIsNone(offer(action, materials=settings["intakeExcludedTerms"]))
                self.assertIsNotNone(offer(action, materials=unrelated))
                self.assertIsNotNone(offer(action.rstrip(".") + ", " + unrelated))

    def test_action_is_literal_and_never_spans_clauses(self):
        for context in ("Rename the, command.", "No command rename.", "The command rename is not planned.",
                        "Do not, under any circumstances, rename the command.",
                        "Do not, without prior approval, rename the command.",
                        "Never, except in staging, rename the command."):
            with self.subTest(context=context):
                self.assertFalse(TaskScope({"outcome": "Write a migration guide.", "context": context}, "")
                                 .applies(GUIDE))
        scope = TaskScope({"outcome": "Write a migration guide.", "context": "Rename the command."}, "")
        self.assertFalse(scope.applies({**GUIDE, "intakeActionPhrases": "rename.*command"}))

    def test_text_is_partitioned_once_per_field_across_distinct_cases(self):
        brief = {"outcome": "Write a migration guide.", "context": "Rename the command."}
        with patch.object(task_scope, "_partition", wraps=task_scope._partition) as partition:
            scope = TaskScope(brief, "Never rename the database.")
            for index in range(2000):
                self.assertTrue(scope.applies({**GUIDE, "intakeExcludedTerms": f"preview{index}"}))
            self.assertEqual(partition.call_count, 4)
        self.assertFalse(TaskScope(brief, "Never rename the command.").applies(GUIDE))


if __name__ == "__main__":
    unittest.main()
