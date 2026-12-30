"""Engineering configuration, revision-scoped Case reuse and execution receipts."""

import hashlib
import io
import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "charts/hybridteam-catalog/files"))
from adaptation import GUARD, choices, engineering_plan, guard_current
from component_review import component_catalog
from elicitation import classify_engineering
from engineering_api import inference
from planner import evaluate
from run_substrate import engineering_delivery, prompt_for, resolve, run_task


class EngineeringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        output = subprocess.check_output(["helm", "template", "example", str(ROOT / "charts/hybridteam-catalog"),
                                          "--set", "workflow.enabled=true"])
        cls.catalog = {}
        for obj in yaml.safe_load_all(output):
            if obj and obj["kind"] == "CatalogEntry":
                meta = obj["metadata"]
                meta.update(uid=meta["name"] + "-uid", generation=1)
                cls.catalog[meta["name"]] = obj

    def setUp(self):
        self.entries = deepcopy(self.catalog)
        self.task = {"brief": {"outcome": "Review the API contract.", "context": "list(pageSize) returns an array.",
                               "constraints": "Work from the brief.", "acceptance": "Explain empty pages."},
                     "requirements": {"source": "brief", "materials": "list(0) returns []"}}
        self.fit = {"capabilities": ["code.review"], "gaps": []}

    def plan(self, memory="enabled", verify=None):
        return engineering_plan(self.task, self.fit, self.entries, verify, memory)

    def case(self):
        # Two equivalent skills allow the experiment to distinguish a Case contribution from a catalog tie.
        alternate = deepcopy(self.entries["review-change"])
        name = "z-review-interfaces"
        alternate["metadata"].update(name=name, uid="alternate")
        self.entries[name] = alternate
        profile = self.entries["engineering-executor"]["spec"]
        profile["components"].append(name)
        profile["componentVersions"][name] = alternate["spec"]["version"]
        self.entries["prior-review"] = {
            "metadata": {"name": "prior-review", "namespace": "hybridteam-demo", "uid": "fixture-uid", "generation": 2},
            "spec": {"category": "Case", "version": "1.1.0", "reference": "fixture://original-delivery",
                     "settings": {"scopeRequiredTerms": "API contract, review", "scopeExcludedTerms": "layout, style"},
                     "components": ["engineering-executor", name, "design-tests"],
                     "componentVersions": {"engineering-executor": profile["version"], name: "1.0.0", "design-tests": "1.0.0"}},
            "status": {"decision": "Approved", "observedGeneration": 2, "approvedBy": "fixture-reviewer"}}
        return self.entries["prior-review"]

    def copy_case(self, name):
        entry = deepcopy(self.entries["prior-review"])
        entry["metadata"].update(name=name, uid=name + "-uid")
        self.entries[name] = entry
        return entry

    def assert_alternatives(self, actual, expected, count):
        self.assertNotEqual(actual["fingerprint"], expected["fingerprint"])
        normalized = deepcopy(actual)
        self.assertEqual(normalized["adaptation"]["fit"]["alternatives"], count)
        normalized["adaptation"]["fit"]["alternatives"] = 0
        normalized["fingerprint"] = expected["fingerprint"]
        self.assertEqual(normalized, expected)

    def test_equivalent_cases_share_evaluation_but_keep_the_winning_revision(self):
        self.task["requirements"].update(preferredAgent="engineering-executor", requiredSkills=["write-documentation"])
        self.case()
        winner = self.copy_case("a-review")
        winner["metadata"]["generation"] = 7
        winner["status"].update(observedGeneration=7, approvedBy="another-reviewer")
        spec = winner["spec"]
        spec.update(version="2", reference="fixture://another-delivery")
        spec["components"].append("write-documentation")
        spec["componentVersions"]["write-documentation"] = "1.0.0"
        original = self.entries.pop("prior-review")
        expected = self.plan()
        self.assertEqual(expected["adaptation"]["retained"], ["write-documentation", "z-review-interfaces"])
        self.assertEqual(expected["adaptation"]["case"]["generation"], 7)
        self.entries["prior-review"] = original
        for i in range(100):
            self.copy_case(f"similar-{i}")
        self.entries = dict(reversed(self.entries.items()))
        with patch("adaptation.evaluate", wraps=evaluate) as evaluated:
            self.assert_alternatives(self.plan(), expected, 101)
        # One shared skill preference and the catalog-only alternative.
        self.assertEqual(evaluated.call_count, 2)
        winner["metadata"]["generation"] += 1
        fallback = self.plan()
        self.assertEqual(fallback["adaptation"]["case"]["name"], "prior-review")
        self.assertNotEqual(fallback["fingerprint"], expected["fingerprint"])
        winner["status"]["observedGeneration"] += 1
        revised = self.plan()
        self.assertEqual(revised["adaptation"]["case"]["generation"], 8)
        self.assertNotEqual(revised["fingerprint"], expected["fingerprint"])

    def test_ineligible_revisions_cannot_win_the_case_name_tie(self):
        self.case()
        expected = self.plan()
        self.copy_case("a-foreign")["metadata"]["namespace"] = "other-project"
        self.copy_case("a-deleted")["metadata"]["deletionTimestamp"] = "deleting"
        self.copy_case("a-disabled")["spec"]["enabled"] = False
        self.copy_case("a-system")["status"]["approvedBy"] = "system:serviceaccount:fixture:worker"
        self.copy_case("a-rejected")["status"]["decision"] = "Rejected"
        self.copy_case("a-stale")["status"]["observedGeneration"] = 1
        self.copy_case("a-missing-pin")["spec"]["componentVersions"].pop("z-review-interfaces")
        self.copy_case("a-old-skill")["spec"]["componentVersions"]["z-review-interfaces"] = "old"
        self.copy_case("a-old-profile")["spec"]["componentVersions"]["engineering-executor"] = "old"
        self.assertEqual(self.plan(), expected)

    def test_binding_fallback_preserves_case_order_across_overlapping_skill_sets(self):
        self.task["requirements"].update(preferredAgent="engineering-executor", requiredSkills=["z-review-interfaces"])
        self.case()
        self.copy_case("a-first")
        middle = self.copy_case("b-middle")["spec"]
        middle["components"].append("review-change")
        middle["componentVersions"]["review-change"] = "1.0.0"
        attempts = []

        def verify(candidate):
            case = candidate["adaptation"]["case"]
            name = case["name"] if case else None
            attempts.append(name)
            if name != "prior-review":
                raise ValueError("Binding unavailable")
            return {"agentRevision": "r1"}

        actual = self.plan(verify=verify)
        self.assertEqual(attempts, ["a-first", "prior-review"])
        self.assertTrue(actual["ready"], actual)
        failed = self.plan(verify=lambda _: {})
        self.assertFalse(failed["ready"])
        self.assertEqual(failed["adaptation"]["case"]["name"], "a-first")
        self.assertEqual(len(failed["gaps"]), 1)
        del self.entries["a-first"], self.entries["b-middle"]
        self.assert_alternatives(actual, self.plan(verify=verify), 2)

    def test_adapts_from_case_before_presentation_and_rechecks_review(self):
        case = self.case()
        p = self.plan()
        self.assertTrue(p["ready"], p)
        self.assertEqual(p["adaptation"]["retained"], ["z-review-interfaces"])
        self.assertEqual(p["adaptation"]["omitted"], ["design-tests"])
        self.assertEqual(p["adaptation"]["case"]["uid"], "fixture-uid")
        self.task["requirements"]["requiredSkills"] = ["write-documentation"]
        adapted = self.plan()
        self.assertIn("write-documentation", adapted["adaptation"]["added"])
        self.assertNotEqual(adapted["fingerprint"], p["fingerprint"])
        self.assertIn("documentation", prompt_for(self.task, adapted, "test")[0])
        for memory in ("disabled", "review policy unavailable"):
            self.assertIsNone(self.plan(memory)["adaptation"]["case"])
        case["metadata"]["generation"] += 1
        fallback = self.plan()
        self.assertIsNone(fallback["adaptation"]["case"])
        self.assertIn("review-change", [i["name"] for i in fallback["components"]])
        self.assertNotEqual(fallback["fingerprint"], adapted["fingerprint"])

    def test_review_guidance_follows_planned_capabilities_and_selected_skills(self):
        def payload():
            prompt, _ = prompt_for(self.task, self.plan(), "demo")
            return json.loads(prompt.split("\n", 1)[1])

        self.assertNotIn("reviewGuidance", payload())
        self.fit["capabilities"] = ["design.compare"]
        self.task["requirements"]["requiredSkills"] = ["design-tests"]
        data = payload()
        self.assertEqual(data["materials"], self.task["requirements"]["materials"])
        self.assertIn("flow", data["reviewGuidance"][1])
        self.assertIn("test-cases", data["reviewGuidance"][2])
        self.assertIn("Never report these as executed", data["reviewGuidance"][2])
        self.task["requirements"]["requiredSkills"] = []
        for capability, hint in (("docs.write", "Markdown headings"), ("code.revise", "unified diff")):
            self.fit["capabilities"] = [capability]
            self.assertIn(hint, payload()["reviewGuidance"][1])

    def test_collector_template_reaches_only_a_reviewed_artifact_plan(self):
        name, cap = "otel-collector-review", "otel.pipeline.review"
        raw = (ROOT / "workspace/ui/src/skills" / name / "SKILL.md").read_text()
        header = yaml.safe_load(raw.split("---\n")[1])
        baseline = {n: entry["spec"] for n, entry in self.catalog.items()}
        skill = deepcopy(self.entries["review-change"])
        skill["metadata"].update(name=name, uid="fixture-skill")
        skill["spec"].update(reviewRequired=True, capabilities=[cap], version=header["metadata"]["version"],
                             displayName="Collector review", description=header["description"],
                             reference="fixture://collector", settings={"instructions": raw})
        self.entries[name] = skill
        agent = self.entries["engineering-executor"]
        agent["spec"]["reviewRequired"] = True
        agent["spec"]["components"].append(name)
        agent["spec"]["componentVersions"][name] = skill["spec"]["version"]
        agent["spec"]["capabilities"].append(cap)
        self.task["brief"].update(outcome="Review the supplied pipeline.", context="OTLP traces.",
                                  acceptance="Identify undefined exporters.")
        self.task["requirements"]["materials"] = "service.pipelines.traces.exporters = [missing]"
        self.fit["capabilities"] = [cap]

        def eligible():
            return component_catalog(self.entries, "hybridteam-demo", baseline, True)

        for entry in (skill, agent):
            self.assertFalse(engineering_plan(self.task, self.fit, eligible(), None, "disabled")["ready"])
            entry["status"] = {"approvedBy": "fixture-reviewer", "decision": "Approved", "observedGeneration": 1}
        reply = {"delivery": "return_artifact", "capabilities": [cap], "missingInputs": [], "destinationActions": []}
        with patch("elicitation.model_turn", return_value=(reply, {})) as turn:
            fit = classify_engineering("fixture", "stub", self.task["brief"], self.task["requirements"]["materials"],
                                       choices(eligible())["skills"])
        self.assertIn(header["description"], turn.call_args.args[3]["availableCapabilities"][cap])
        plan = engineering_plan(self.task, fit, eligible(), None, "disabled")
        self.assertTrue(plan["ready"], plan["gaps"])
        self.assertFalse({"Tool", "Permission"} & {item["category"] for item in plan["components"]})
        message, skills = prompt_for(self.task, plan, "fixture")
        self.assertEqual([item["name"] for item in skills], [name])
        self.assertEqual(json.loads(message.split("\n", 1)[1])["skills"], [raw])
        skill["metadata"]["generation"] += 1
        self.assertFalse(engineering_plan(self.task, fit, eligible(), None, "disabled")["ready"])

    def test_evidence_skill_and_profile_need_separate_current_reviews(self):
        rendered = subprocess.check_output([
            "helm", "template", "example", str(ROOT / "charts/hybridteam-catalog"),
            "--set", "workflow.enabled=true,workflow.evidenceProposals=true",
        ])
        baseline = {name: entry["spec"] for name, entry in self.catalog.items()}
        names = {"engineering-with-evidence", "generate-evidence"}
        self.assertFalse(names.intersection(baseline))
        for obj in yaml.safe_load_all(rendered):
            if obj and obj["kind"] == "CatalogEntry" and obj["metadata"]["name"] in names:
                meta = obj["metadata"]
                meta.update(uid="synthetic-" + meta["name"], generation=1)
                self.entries[meta["name"]] = obj
        self.task["requirements"]["requiredSkills"] = ["generate-evidence"]
        self.task["brief"]["acceptance"] = "Include the boundary.\n\nExplain empty pages."

        def proposal(active=True):
            entries = component_catalog(self.entries, "hybridteam-demo", baseline, active)
            return engineering_plan(self.task, self.fit, entries, None, "disabled")

        for name in ("generate-evidence", "engineering-with-evidence"):
            self.assertFalse(proposal()["ready"])
            self.assertTrue(self.entries[name]["spec"]["reviewRequired"])
            self.entries[name]["status"] = {"approvedBy": "synthetic-reviewer", "decision": "Approved",
                                             "observedGeneration": 1}
        p = proposal()
        self.assertTrue(p["ready"], p["gaps"])
        self.assertEqual(p["agent"], "engineering-with-evidence")
        self.assertFalse({c["category"] for c in p["components"]} & {"Tool", "Permission"})
        prompt, skills = prompt_for(self.task, p, "test")
        source = ROOT / "charts/hybridteam-catalog/skills/generate-evidence/SKILL.md"
        self.assertEqual(next(s["instructions"] for s in skills if s["name"] == "generate-evidence"),
                         source.read_text().strip())
        self.assertEqual(json.loads(prompt.split("\n", 1)[1])["criterionIds"],
                         {"C1": "Include the boundary.", "C2": "Explain empty pages."})
        self.task["requirements"].pop("requiredSkills")
        self.assertNotIn("generate-evidence", [c["name"] for c in proposal()["components"]])
        self.task["requirements"]["preferredAgent"] = "engineering-with-evidence"
        fixed = proposal()
        self.assertIn("generate-evidence", [c["name"] for c in fixed["components"]])
        self.assertEqual(fixed["adaptation"]["requestedSkills"], [])
        self.assertFalse(proposal(False)["ready"])
        self.entries["generate-evidence"]["metadata"]["generation"] = 2
        self.assertFalse(proposal()["ready"])

    def test_prompt_and_receipt_preserve_the_exact_inline_skill(self):
        plan = self.plan()
        skill = next(c for c in plan["components"] if c["category"] == "Skill")
        text = "\t " + "é" * 131070 + "\r\n"
        self.assertEqual(len(text.encode()), 262144)
        skill["settings"]["instructions"] = text
        prompt, skills = prompt_for(self.task, plan, "test")
        self.assertEqual(json.loads(prompt.split("\n", 1)[1])["skills"], [text])
        self.assertEqual(skills[0]["instructions"], text)
        self.assertEqual(skills[0]["sha256"], hashlib.sha256(text.encode()).hexdigest())
        skill["settings"]["instructions"] = " \t\n"
        with self.assertRaisesRegex(ValueError, "no executable instructions"):
            prompt_for(self.task, plan, "test")

    def test_native_adapter_forwards_the_provider_artifact_and_offers_zero_tools(self):
        task = {"model": "project-model", "messages": [{"role": "user", "content": "Draft a design note."}],
                "tools": [{"function": {"name": "ask_user"}}], "stream": True}
        for reply, expected in [("    return value\n", ("    return value\n", "")),
                                ("  INPUT_NEEDED: source excerpt", ("", "source excerpt"))]:
            answer = {"model": "project-model", "done": True, "message": {"role": "assistant", "content": reply}}
            with patch("engineering_api.urlopen", return_value=io.BytesIO(json.dumps(answer).encode())) as call:
                result = inference(task, "project-model", "http://local-model")
            payload = json.loads(call.call_args.args[0].data)
            self.assertNotIn("tools", payload)
            self.assertEqual(payload["options"], {"temperature": 0})
            self.assertIs(payload["truncate"], False)
            self.assertEqual(payload["messages"][-1], task["messages"][-1])
            self.assertEqual(engineering_delivery(result["message"]["content"], "TASK_STATE_COMPLETED"), expected)

    def test_ready_snapshot_without_its_egress_grant_blocks_dispatch(self):
        plan = self.plan()
        meta = {"generation": 1, "annotations": {"hybridteam.local/project": "hybridteam-demo"}}
        agent = {"metadata": meta, "status": {"latestSuccessfulRevision": "r1", "desiredRevision": "r1",
                 "conditions": [{"type": "Ready", "status": "True", "observedGeneration": 1},
                                {"type": "EgressPoliciesApplied", "status": "False", "observedGeneration": 1}]}}
        with patch("run_substrate.runtime_object", side_effect=[agent, {"metadata": meta}]):
            with self.assertRaisesRegex(ValueError, "egress policy"):
                resolve(plan, "hybridteam-demo")

    def test_manual_selection_and_missing_inputs(self):
        self.task["requirements"]["preferredAgent"] = "engineering-executor-compatible"
        p = self.plan()
        self.assertTrue(p["ready"])
        self.assertIn("qwen-coder-compatible", [i["name"] for i in p["components"]])
        self.entries["review-change"]["spec"]["enabled"] = False
        self.assertFalse(self.plan()["ready"])
        self.fit["gaps"] = ["Provide the source for the requested change."]
        self.assertIn(self.fit["gaps"][0], self.plan()["gaps"])

    def test_proposed_text_and_requested_remote_action_have_distinct_plans(self):
        for outcome in ("Open a pull request to change the API.", "Summarize it and open a Jira ticket.",
                        "Abra um pull request com a mudança."):
            with self.subTest(outcome=outcome):
                self.task["brief"]["outcome"] = outcome
                plan = self.plan()
                self.assertFalse(plan["ready"])
                self.assertTrue(any("outside the task" in g for g in plan["gaps"]))
        for outcome in ("Explain how to open a pull request.", "Draft a pull request description.",
                        "Document how to open and merge a pull request.", "Explique como abrir um pull request."):
            with self.subTest(outcome=outcome):
                self.task["brief"].update(outcome=outcome, constraints="Do not open a pull request.")
                self.assertTrue(self.plan()["ready"])

    def test_governed_case_guard_and_runtime_receipt(self):
        meta = {"name": GUARD, "uid": "fixture", "generation": 2, "resourceVersion": "7"}
        policy = {"metadata": meta, "status": {"observedGeneration": 2}, "spec": {"failurePolicy": "Fail"}}
        binding = {"metadata": meta, "spec": {"policyName": GUARD, "validationActions": ["Deny"]}}
        self.assertTrue(guard_current(policy, binding))
        policy["status"]["observedGeneration"] = 1
        self.assertFalse(guard_current(policy, binding))
        p = self.plan()
        with patch("run_substrate.resolve", return_value={"agent": "kagent/hybridteam-engineering"}), \
                patch("run_substrate.rpc", return_value={}), patch("run_substrate.send_task") as send:
            for state, answer, passed in [("TASK_STATE_COMPLETED", json.dumps({"artifact": "Return an empty page.", "missingInput": ""}), True),
                                          ("TASK_STATE_INPUT_REQUIRED", "Supply the current API contract.", False),
                                          ("TASK_STATE_COMPLETED", json.dumps({"artifact": "", "missingInput": "Provide the contract."}), False),
                                          ("TASK_STATE_COMPLETED", json.dumps({"name": "ask_user", "arguments": {"questions": ["Which API?"]}}), False)]:
                send.return_value = "session", {"task_id": "task", "state": state, "reply": answer}
                receipt = run_task(self.task, p, "hybridteam-demo", "example")
                self.assertEqual(all(c["passed"] for c in receipt["checks"]), passed)
                self.assertEqual(bool(receipt.get("missingInput")), not passed)
                self.assertEqual(receipt["toolCalls"], [])
