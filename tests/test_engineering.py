"""Engineering configuration, revision-scoped Case reuse and execution receipts."""

from copy import deepcopy
import io
from pathlib import Path
import json
import subprocess
import sys
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "charts/hybridteam-catalog/files"))
from adaptation import engineering_plan, guard_current, GUARD
from run_substrate import engineering_delivery, prompt_for, resolve, run_task
from engineering_api import inference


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
                     "components": ["engineering-executor", name, "design-tests"],
                     "componentVersions": {"engineering-executor": profile["version"], name: "1.0.0", "design-tests": "1.0.0"}},
            "status": {"decision": "Approved", "observedGeneration": 2, "approvedBy": "fixture-reviewer"}}
        return self.entries["prior-review"]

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

    def test_native_adapter_forwards_the_provider_artifact_and_offers_zero_tools(self):
        task = {"model": "project-model", "messages": [{"role": "user", "content": "Draft a design note."}],
                "tools": [{"function": {"name": "ask_user"}}], "stream": True}
        for reply, expected in [("An original design note. ", ("An original design note.", "")),
                                ("INPUT_NEEDED: source excerpt", ("", "source excerpt"))]:
            answer = {"model": "project-model", "done": True, "message": {"role": "assistant", "content": reply}}
            with patch("engineering_api.urlopen", return_value=io.BytesIO(json.dumps(answer).encode())) as call:
                result = inference(task, "project-model", "http://local-model")
            payload = json.loads(call.call_args.args[0].data)
            self.assertNotIn("tools", payload)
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
