"""Exercise the managed CI plan and receipt with local chart objects and simulated I/O."""

from copy import deepcopy
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

import yaml

CHART = Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog"
sys.path.insert(0, str(CHART / "files"))
from planner import plan_task
from run_substrate import resolve, run_task


class MCPBindingTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rendered = subprocess.check_output(
            ["helm", "template", "mcp-test", str(CHART), "--set", "workflow.enabled=true",
             "--set", "workflow.projectNamespace=fixture"], env={**os.environ, "KUBECONFIG": os.devnull})
        cls.catalog, cls.runtime = {}, {}
        for obj in yaml.safe_load_all(rendered):
            if not obj:
                continue
            kind, meta = obj["kind"], obj["metadata"]
            name = meta["name"]
            meta.update(uid=kind + "-" + name, generation=1)
            if kind == "CatalogEntry" and meta.get("namespace") == "fixture":
                cls.catalog[name] = obj
            if kind in ("Agent", "AgentTemplate", "ModelConfig", "RemoteMCPServer"):
                cls.runtime[kind.lower() + "s", name] = obj
        for resource, kind, spec in [
            ("harnesses", "Harness", {"kagent": {}, "substrate": {"workerPoolRef": {"name": "kagent-default"}}}),
            ("workerpools", "WorkerPool", {"sandboxClasses": [{"name": "gvisor"}]}),
        ]:
            cls.runtime[resource, "kagent-default"] = {
                "kind": kind, "metadata": {"name": "kagent-default", "uid": kind, "generation": 1}, "spec": spec}
        cls.runtime["agents", "hybridteam-ci-reader"]["status"] = {
            "latestSuccessfulRevision": "r1", "desiredRevision": "r1",
            "conditions": [{"type": kind, "status": "True", "observedGeneration": 1}
                           for kind in ("Ready", "EgressPoliciesApplied")],
        }

    def setUp(self):
        self.entries, self.objects = deepcopy(self.catalog), deepcopy(self.runtime)
        self.task = {"brief": {"outcome": "Summarize the build", "context": "CI", "constraints": "Read only",
                               "acceptance": "Name the check and outcome."},
                     "requirements": {"source": "project", "record": "ci-run-4821"}}
        self.server = self.objects["remotemcpservers", "hybridteam-ci-report"]
        self.mcp = self.objects["agenttemplates", "hybridteam-ci-reader"]["spec"]["tools"][0]["mcp"]
        base = self.objects["modelconfigs", "hybridteam-ci-ollama"]["metadata"]["annotations"]["hybridteam.local/model-upstream"]
        self.enterContext(patch.dict(os.environ, {"OLLAMA_URL": base}))
        self.enterContext(patch("run_substrate.runtime_object", side_effect=lambda kind, name, *_: self.objects[kind, name]))
        model = self.entries["qwen-coder"]["spec"]
        tags = {"models": [{"name": model["settings"]["model"], "digest": model["reference"].split("@")[1]}]}
        self.enterContext(patch("run_substrate.urlopen", side_effect=lambda *_args, **_kw: io.BytesIO(json.dumps(tags).encode())))

    def plan(self, allow=("get",)):
        return plan_task(self.task, "ci-report", self.entries, lambda subject, resource, verb: verb in allow,
                         lambda configuration: resolve(configuration, "fixture"))

    def test_checked_server_is_in_plan_and_receipt_even_without_a_call(self):
        plan = self.plan()
        self.assertTrue(plan["ready"], plan["gaps"])
        bindings = plan["runtimeBinding"]["bindings"]
        self.assertEqual([b for b in bindings if b["kind"] == "RemoteMCPServer"], [{
            "kind": "RemoteMCPServer", "namespace": "kagent", "name": "hybridteam-ci-report",
            "uid": "RemoteMCPServer-hybridteam-ci-report", "generation": 1, "operation": "read_ci_report",
        }])
        turn = {"task_id": "fixture", "state": "TASK_STATE_COMPLETED", "reply": "No report."}
        with patch("run_substrate.send_task", return_value=("session", turn)), patch("run_substrate.rpc", return_value={}):
            run = run_task(self.task, plan, "fixture", "example")
        self.assertEqual(run["bindings"], bindings)
        self.assertEqual(run["toolCalls"], [])
        self.assertFalse(any(e.get("receiptId") for e in run["evidence"]))
        self.assertFalse(all(c["passed"] for c in run["checks"]))

    def test_replaced_or_revised_server_changes_the_plan_but_status_refresh_does_not(self):
        original = self.plan()["fingerprint"]
        meta = self.server["metadata"]
        meta["resourceVersion"] = "202"
        self.assertEqual(original, self.plan()["fingerprint"])
        for key, value in (("generation", 2), ("uid", "replacement")):
            with self.subTest(key=key), patch.dict(meta, {key: value}):
                revised = self.plan()
                self.assertTrue(revised["ready"], revised["gaps"])
                self.assertNotEqual(original, revised["fingerprint"])

    def test_inconsistent_tool_or_server_blocks_planning(self):
        for target, change in (
            (self.entries["read-ci-report"]["spec"]["settings"], {"operation": "other_tool"}),
            (self.mcp, {"tools": ["read_ci_report", "other_tool"]}),
            (self.mcp["server"], {"name": "other-server"}),
            (self.mcp["server"], {"namespace": "other"}),
            (self.server["metadata"], {"name": "unrelated"}),
            (self.server["spec"], {"url": "http://other.invalid/mcp"}),
            (self.server["spec"], {"protocol": "SSE"}),
        ):
            with self.subTest(change=change), patch.dict(target, change):
                plan = self.plan()
                self.assertFalse(plan["ready"])
                self.assertNotIn("runtimeBinding", plan)
                self.assertIn("could not verify", plan["gaps"][0])

    def test_extra_write_access_still_prevents_selection(self):
        for verb in ("patch", "update", "delete"):
            with self.subTest(verb=verb):
                plan = self.plan(("get", verb))
                self.assertFalse(plan["ready"])
                self.assertTrue(plan["destinationAccess"]["verbs"][verb])
                self.assertNotIn("runtimeBinding", plan)
                self.assertFalse(any(c["category"] == "Tool" for c in plan["components"]))


if __name__ == "__main__":
    unittest.main()
