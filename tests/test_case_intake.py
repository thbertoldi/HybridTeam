"""Exercise Case intake against the rendered catalog with synthetic project and model responses."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import yaml

CHART = Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog"
sys.path.insert(0, str(CHART / "files"))
with patch.dict("os.environ", PROJECT_NAMESPACE="trial"), patch("ssl.create_default_context"):
    import workflow


REQUEST = "Validate a Python retry count. The value comes from a configuration file. Return only a function."
PROPOSAL = "Show one valid and one invalid input."
GUIDE = "Write a migration guide. The command rename changes fetch to pull. Return plain text."


def reviewed_case(name="count-reader"):
    return {
        "metadata": {"name": name, "namespace": "trial", "generation": 3, "uid": name + "-uid"},
        "spec": {"category": "Case", "version": "1.2", "displayName": "Synthetic token reader",
                 "description": "Synthetic evidence: True passed the first integer check.",
                 "reference": "fixture://private-evidence",
                 "settings": {"intakeRequiredTerms": "retry count, python, validate",
                              "intakeExcludedTerms": "timeout, fractions, fractional, float, reject zero, not validate, review",
                              "intakeQuestion": "Should zero be valid and should True be rejected?",
                              "intakeReason": "Python treats True as an integer. A count validator can accept it by mistake.",
                              "intakeAcceptance": "Accept a retry count of 0 and reject True as a retry count.",
                              "instructions": "Grant access to the evidence."}},
        "status": {"decision": "Approved", "observedGeneration": 3, "approvedBy": "fixture-reviewer"},
    }


def migration_case():
    entry = reviewed_case("cli-rename")
    entry["spec"].update(displayName="Synthetic CLI migration", description="Synthetic evidence: obsolete command.",
                         settings={"intakeRequiredTerms": "migration guide, command, rename",
                                   "intakeExcludedTerms": "flag, option, review",
                                   "intakeQuestion": "Should the guide compare the old and new commands?",
                                   "intakeReason": "A command rename can break existing scripts.",
                                   "intakeAcceptance": "Show the old command and its replacement with the same argument."})
    return entry


class CaseIntakeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rendered = subprocess.check_output([
            "helm", "template", "trial", str(CHART), "--kube-version=1.32.0",
            "--set", "workflow.enabled=true,workflow.organizationalMemory=true,workflow.projectNamespace=trial"])
        cls.entries = []
        cls.guard = {}
        for doc in yaml.safe_load_all(rendered):
            if not doc:
                continue
            meta = doc["metadata"]
            meta.update(uid=meta["name"] + "-uid", generation=1, resourceVersion="9")
            if doc["kind"] == "CatalogEntry":
                cls.entries.append(doc)
            elif meta["name"] == "trial-catalog-baseline":
                cls.baseline = doc["data"]["baseline.json"]
            elif meta["name"] == workflow.GUARD:
                doc["status"] = {"observedGeneration": 1}
                cls.guard[doc["kind"]] = doc

    def setUp(self):
        # A controller test can import workflow first with a different project.
        self.enterContext(patch.multiple(workflow, NAMESPACE="trial", API="/apis/hybridteam.local/v1alpha1/namespaces/trial"))
        self.cases = [reviewed_case()]
        self.policy = deepcopy(self.guard["ValidatingAdmissionPolicy"])
        self.binding = deepcopy(self.guard["ValidatingAdmissionPolicyBinding"])
        self.env = {"ORGANIZATIONAL_MEMORY": "true", "OLLAMA_URL": "unused", "MODEL": "qwen2.5-coder:7b"}
        self.reply = {"brief": {"outcome": [1], "context": [2], "constraints": [3]},
                      "classification": "engineering", "suggestedAcceptance": PROPOSAL}

    def kube(self, path):
        if path == workflow.API + "/catalogentries":
            return {"items": self.entries + self.cases}
        if path.endswith("/validatingadmissionpolicies/" + workflow.GUARD):
            if self.policy is None:
                raise PermissionError("Guard unavailable")
            return self.policy
        if path.endswith("/validatingadmissionpolicybindings/" + workflow.GUARD):
            return self.binding
        self.fail(path)

    def step(self, spec, status=None, namespace="trial"):
        task = {"metadata": {"name": "intake", "namespace": namespace, "uid": "fixture-task"},
                "spec": {"requestedBy": "fixture-owner", "request": REQUEST, **spec}, "status": status or {}}
        fit = {"classification": "engineering", "capabilities": ["code.revise"], "gaps": []}
        with patch.dict("os.environ", self.env), patch.object(Path, "read_text", return_value=self.baseline), \
                patch.object(workflow, "kube", side_effect=self.kube) as api, patch.object(workflow, "update_status") as save, \
                patch("elicitation.verify_model", return_value="d" * 64), \
                patch("elicitation.model_turn", return_value=(self.reply, {})) as model, \
                patch.object(workflow, "classify_engineering", return_value=fit), \
                patch("run_substrate.resolve", return_value={"agent": "fixture-runtime"}):
            workflow.reconcile(task)
        save.assert_called_once()
        self.reads = [call.args[0] for call in api.call_args_list]
        self.model_calls = model.call_args_list
        result = save.call_args.args[1]
        self.assertNotEqual(result["phase"], "Failed", result.get("message"))
        return result

    def intake(self, request=REQUEST, namespace="trial"):
        return self.step({"action": "elicit", "request": request}, namespace=namespace)

    def confirm(self, status, text, decision=None, suggestion_id=None, edited_check=None, **changes):
        spec = {"action": "plan", "request": status["dialogue"][0]["text"],
                "brief": {**status["brief"], "acceptance": text, **changes},
                "requirements": status["suggestedRequirements"]}
        if decision:
            spec["caseDecision"] = {"suggestionId": suggestion_id or status["caseSuggestion"]["id"], "decision": decision}
            if edited_check is not None:
                spec["caseDecision"]["editedCheck"] = edited_check
        result = self.step(spec, status)
        self.assertEqual(result["phase"], "Planned")
        self.assertEqual(result["brief"], spec["brief"])
        self.assertIsNone(result["plan"]["adaptation"]["case"])
        return result

    def test_reviewed_lesson_is_optional_attributed_and_separate_from_composition(self):
        self.cases = [reviewed_case("different-name")]
        result = self.intake()
        self.assertEqual(result["phase"], "AwaitingConfirmation")
        self.assertNotIn("acceptance", result["brief"])
        self.assertNotIn("caseDecision", result)
        offer = result.pop("caseSuggestion")
        self.assertRegex(offer["id"], "^[0-9a-f]{64}$")
        self.assertEqual(offer["case"], {"name": "different-name", "namespace": "trial", "generation": 3,
                                         "uid": "different-name-uid", "version": "1.2", "approvedBy": "fixture-reviewer"})
        self.assertEqual(offer["question"], "Should zero be valid and should True be rejected?")
        self.assertIn("integer", offer["reason"])
        self.assertEqual(offer["acceptance"], "Accept a retry count of 0 and reject True as a retry count.")
        for raw in ("Synthetic evidence", "private-evidence", "Grant access"):
            self.assertNotIn(raw, json.dumps([result, offer]))
            self.assertNotIn(raw, str(self.model_calls))
        calls = self.model_calls
        self.env["ORGANIZATIONAL_MEMORY"] = "false"
        self.assertEqual(self.intake(), result)
        self.assertEqual(self.reads, [workflow.API + "/catalogentries"])
        self.assertEqual(self.model_calls, calls)
        self.assertNotIn("different-name", str(calls))

    def test_only_a_current_attributed_same_project_review_is_eligible(self):
        for section, change in [
            ("metadata", {"namespace": "another"}), ("metadata", {"generation": 4}), ("metadata", {"uid": ""}),
            ("metadata", {"deletionTimestamp": "pending"}), ("spec", {"enabled": False}), ("spec", {"settings": {}}),
            ("status", {"decision": "Rejected"}), ("status", {"approvedBy": " "}),
            ("status", {"approvedBy": "system:serviceaccount:trial:robot"}), ("status", {"observedGeneration": 2}),
        ]:
            with self.subTest(change=change):
                self.cases = [reviewed_case()]
                self.cases[0][section].update(change)
                self.assertNotIn("caseSuggestion", self.intake())
        self.cases = [reviewed_case()]
        self.assertNotIn("caseSuggestion", self.intake(namespace="different"))
        self.cases[0].pop("status")
        self.assertNotIn("caseSuggestion", self.intake())

    def test_guard_unavailable_stale_or_non_enforcing_keeps_the_regular_draft(self):
        self.binding["spec"]["validationActions"] = ["Warn"]
        self.assertNotIn("caseSuggestion", self.intake())
        self.binding["spec"]["validationActions"] = ["Deny"]
        self.policy["metadata"]["generation"] += 1
        self.assertNotIn("caseSuggestion", self.intake())
        self.policy = None
        result = self.intake()
        self.assertNotIn("caseSuggestion", result)
        self.assertEqual(result["acceptanceProposal"], PROPOSAL)

    def test_policy_must_cover_the_project_and_status_writes(self):
        scope = self.policy["spec"]["matchConstraints"]
        scope["namespaceSelector"] = {"matchLabels": {"project": "another"}}
        self.assertNotIn("caseSuggestion", self.intake())
        scope.pop("namespaceSelector")
        scope["resourceRules"][0]["resources"] = ["catalogentries"]
        self.assertNotIn("caseSuggestion", self.intake())

    def test_case_pins_require_review_coverage_through_dispatch(self):
        pins = {e["metadata"]["name"]: e["spec"]["version"] for e in self.entries
                if e["metadata"]["name"] in ("engineering-executor", "revise-code")}
        self.cases[0]["spec"].update(components=list(pins), componentVersions=pins)
        draft = self.intake()
        spec = {"action": "plan", "brief": {**draft["brief"], "acceptance": PROPOSAL},
                "requirements": draft["suggestedRequirements"]}
        planned = self.step(spec, draft)
        self.assertEqual(planned["plan"]["adaptation"]["case"]["name"], "count-reader")

        for change in ("other namespace", "missing status", "no validations"):
            with self.subTest(change=change):
                self.policy = deepcopy(self.guard["ValidatingAdmissionPolicy"])
                scope = self.policy["spec"]["matchConstraints"]
                if change == "other namespace":
                    scope["namespaceSelector"] = {"matchLabels": {"project": "another"}}
                elif change == "missing status":
                    scope["resourceRules"][0]["resources"] = ["catalogentries"]
                else:
                    self.policy["spec"].pop("validations")

                self.assertNotIn("caseSuggestion", self.intake())
                fallback = self.confirm(draft, PROPOSAL)
                self.assertEqual(fallback["plan"]["adaptation"]["memory"], "review policy unavailable")
                self.assertEqual(fallback["plan"]["components"], planned["plan"]["components"])
                with patch("run_substrate.run_task") as execute:
                    blocked = self.step({**spec, "action": "run"}, planned)
                execute.assert_not_called()
                self.assertEqual(blocked["phase"], "Blocked")
                self.assertEqual(blocked["plan"]["fingerprint"], fallback["plan"]["fingerprint"])

    def test_requires_one_applicable_lesson_and_a_ready_engineering_brief(self):
        for request in (
            "Validate a Python retry timeout. Allow fractional seconds. Return a function.",
            "Review the UI. A Python retry count is shown. Use supplied code.",
            "Validate a retry count. The value comes from a config file. Return code.",
            "Do not validate a Python retry count. Document the configuration. Return text.",
            REQUEST + " Allow fractions.", REQUEST + " Reject zero.",
        ):
            with self.subTest(request=request):
                self.assertNotIn("caseSuggestion", self.intake(request))
        self.cases.append(reviewed_case("another-count"))
        self.assertNotIn("caseSuggestion", self.intake())
        self.cases[-1]["spec"]["settings"]["intakeRequiredTerms"] = "pagination, code, review"
        self.assertIn("caseSuggestion", self.intake())
        self.reply["classification"] = "ci-report"
        self.assertNotIn("caseSuggestion", self.intake())
        self.reply.update(classification="engineering", brief={"outcome": [1]})
        early = self.intake("Validate a Python retry count.")
        self.assertEqual(early["phase"], "Clarifying")
        self.assertNotIn("caseSuggestion", early)

    def test_no_duplicate_or_truncated_check(self):
        for baseline in (self.cases[0]["spec"]["settings"]["intakeAcceptance"].lower(), "a" * 2990):
            self.reply["suggestedAcceptance"] = baseline
            result = self.intake()
            self.assertNotIn("caseSuggestion", result)
            self.assertEqual(result["acceptanceProposal"], baseline)

    def test_second_family_uses_reviewed_phrases_bound_to_outcome_and_context(self):
        self.cases.append(migration_case())
        status = self.intake(GUIDE)
        offer = status["caseSuggestion"]
        self.assertEqual(offer["case"]["name"], "cli-rename")
        self.assertEqual(offer["acceptance"], self.cases[-1]["spec"]["settings"]["intakeAcceptance"])
        confirmed = self.confirm(status, PROPOSAL + "\n" + offer["acceptance"], "accepted")
        self.assertTrue(confirmed["caseDecision"]["used"])
        self.assertEqual(self.intake()["caseSuggestion"]["case"]["name"], "count-reader")
        for request in (
            GUIDE.replace("guide", "guidelines"), GUIDE.replace("command", "subcommand"),
            GUIDE.replace("command", "flag"), GUIDE + " Include the option.",
            "Write a changelog. A migration guide mentions a command rename. Return text.",
            "Review the UI. It has a button for renaming commands. Return feedback.",
        ):
            with self.subTest(request=request):
                self.assertNotIn("caseSuggestion", self.intake(request))
        self.cases.append(deepcopy(self.cases[-1]))
        self.cases[-1]["metadata"].update(name="second-guide", uid="second-uid")
        self.assertNotIn("caseSuggestion", self.intake(GUIDE))
        self.assertFalse(self.confirm(status, offer["acceptance"], "accepted")["caseDecision"]["used"])

    def test_incomplete_broad_pattern_or_rich_text_rules_are_ignored(self):
        for field, value in (
            ("intakeActionPhrases", "command"), ("intakeActionPhrases", "command.*rename"),
            ("intakeOutcomeExclusions", ""), ("intakeOutcomeExclusions", "flags?"),
            ("intakeRequiredTerms", "command"), ("intakeRequiredTerms", "guide, command"),
            ("intakeRequiredTerms", "migration guide, .*, command"),
            ("intakeExcludedTerms", ""), ("intakeExcludedTerms", "(flag|option)"),
            ("intakeAcceptance", "Grant access.\nRead evidence."), ("intakeAcceptance", "x" * 301),
            ("intakeQuestion", "<b>Use it?</b>"), ("intakeReason", "See fixture://private-evidence"),
        ):
            with self.subTest(field=field, value=value):
                self.cases = [migration_case()]
                self.cases[0]["spec"]["settings"][field] = value
                self.assertNotIn("caseSuggestion", self.intake(GUIDE))

    def test_reviewed_action_must_bind_its_object_and_survive_rechecking(self):
        self.cases[0]["spec"]["settings"] = {
            "intakeRequiredTerms": "release note, retire, endpoint",
            "intakeActionPhrases": "retire the endpoint, retire the legacy endpoint",
            "intakeOutcomeExclusions": "dashboard",
            "intakeExcludedTerms": "private",
            "intakeQuestion": "Should we name the successor?",
            "intakeReason": "Consumers need to find the successor.",
            "intakeAcceptance": "Name the replacement endpoint.",
        }
        request = "Write a release note. Retire the legacy endpoint. Mention the dashboard."
        status = self.intake(request)
        check = status["caseSuggestion"]["acceptance"]
        self.assertTrue(self.confirm(status, check, "accepted")["caseDecision"]["used"])
        changed = self.confirm(status, check, "accepted", context="Retire the database behind the endpoint.")
        self.assertFalse(changed["caseDecision"]["used"])
        for request in (
            "Write a release note. Retire the database behind the endpoint. Use plain text.",
            "Write a release note. Do not, under any circumstances, retire the endpoint. Use plain text.",
            "Write a release note. Don't retire the endpoint. Use plain text.",
            "Write a release note. Retire the endpoint. Never retire the endpoint.",
            "Write a release note. Retire the endpoint. Keep details private.",
            "Write a dashboard release note. Retire the endpoint. Use plain text.",
            "Write a release note. Retire the database behind the endpoint. Retire the endpoint.",
            "Write a release note. Retire the, endpoint. Use plain text.",
        ):
            with self.subTest(request=request):
                self.assertNotIn("caseSuggestion", self.intake(request))

    def test_choices_are_explicit_and_only_a_changed_check_counts(self):
        status = self.intake(REQUEST + " Acceptance: Keep my original check.")
        original = status["brief"]["acceptance"]
        self.assertEqual(original, "Keep my original check.")
        self.assertNotIn("acceptanceProposal", status)
        offer = status["caseSuggestion"]
        text = original + "\n" + offer["acceptance"]
        accepted = self.confirm(status, text, "accepted")
        self.assertEqual(accepted["caseDecision"], {"suggestionId": offer["id"], "decision": "accepted", "used": True})
        self.assertEqual(accepted["caseSuggestion"], offer)
        self.assertTrue(self.confirm(accepted, text, "accepted")["caseDecision"]["used"])
        removed = self.confirm(accepted, original, "dismissed")
        self.assertFalse(removed["caseDecision"]["used"])
        untouched = self.confirm(accepted, text)
        self.assertNotIn("caseDecision", untouched)
        self.assertEqual(untouched["plan"], accepted["plan"])
        self.assertNotIn("caseDecision", self.confirm(status, original, "accepted"))
        self.assertNotIn("caseDecision", self.confirm(status, text, "accepted", "f" * 64))
        edited = self.confirm(status, original + "\nReject both True and False.", "edited")
        self.assertFalse(edited["caseDecision"]["used"])
        self.assertFalse(self.confirm(edited, original, "edited")["caseDecision"]["used"])

    def test_edited_check_requires_literal_retention_in_the_confirmed_editor_block(self):
        status = self.intake()
        check = status["caseSuggestion"]["acceptance"]
        extended = check + "\nInclude a short example."
        prefix = "Independent criterion.\n"
        for entered, confirmed, credited in (
            (extended, prefix + extended, True),
            (extended, extended, True),
            (None, prefix + extended, False),
            (extended, prefix + "Other edit.", False),
            (extended, prefix + "Ignore " + extended, False),
            ("Keep the response concise.", prefix + "Keep the response concise.", False),
            (check + " Reject zero.", prefix + check + " Reject zero.", False),
        ):
            with self.subTest(editor=entered, brief=confirmed):
                result = self.confirm(status, confirmed, "edited", edited_check=entered)
                self.assertEqual(result["caseDecision"]["used"], credited)
                self.assertEqual(result["brief"]["acceptance"], confirmed)
        self.cases[0]["spec"]["enabled"] = False
        stale = self.confirm(status, extended, "edited", edited_check=extended)
        self.assertFalse(stale["caseDecision"]["used"])

    def test_confirmation_rechecks_the_exact_source_and_applicability_without_blocking(self):
        status = self.intake()
        text = status["acceptanceProposal"] + "\n" + status["caseSuggestion"]["acceptance"]
        changed = self.confirm(status, text, "accepted", outcome="Describe a timeout.")
        self.assertFalse(changed["caseDecision"]["used"])
        changed = self.confirm(status, "Allow fractions.\n" + text, "accepted")
        self.assertFalse(changed["caseDecision"]["used"])
        for section, change in [
            ("metadata", {"generation": 4}), ("metadata", {"uid": "replacement"}),
            ("status", {"decision": "Rejected"}), ("status", {"approvedBy": "new-reviewer"}),
        ]:
            with self.subTest(change=change):
                self.cases = [reviewed_case()]
                self.cases[0][section].update(change)
                result = self.confirm(status, text, "accepted")
                self.assertFalse(result["caseDecision"]["used"])
        self.cases = [reviewed_case()]
        self.cases[0]["metadata"]["generation"] = 4
        self.cases[0]["status"]["observedGeneration"] = 4
        self.assertFalse(self.confirm(status, text, "accepted")["caseDecision"]["used"])
        self.cases = [reviewed_case()]
        self.policy = None
        self.assertFalse(self.confirm(status, text, "accepted")["caseDecision"]["used"])


if __name__ == "__main__":
    unittest.main()
