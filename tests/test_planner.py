"""Exercise catalog selection using the entries shipped by the Helm chart."""

from copy import deepcopy
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import Mock

import yaml


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "charts/hybridteam-catalog/files"))
from planner import plan_task


class CatalogPlannerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rendered = subprocess.check_output(["helm", "template", "planner-test", str(ROOT / "charts/hybridteam-catalog"),
                                            "--set", "workflow.enabled=true", "--set", "workflow.projectNamespace=fixture"])
        cls.shipped = {}
        for obj in yaml.safe_load_all(rendered):
            if obj and obj["kind"] == "CatalogEntry" and obj["metadata"].get("namespace") == "fixture":
                name = obj["metadata"]["name"]
                obj["metadata"].update(uid="test-" + name, generation=1)
                cls.shipped[name] = obj

    def setUp(self):
        self.entries = deepcopy(self.shipped)
        self.task = {"brief": dict(outcome="Summarize the check", context="CI", constraints="Read only",
                                   acceptance="Name the check and outcome"),
                     "requirements": {"source": "supplied", "report": "lint: passed", "includeMarker": False}}
        self.access = Mock(side_effect=lambda subject, name, verb: verb == "get")

    def plan(self, **kwargs):
        return plan_task(self.task, "ci-report", self.entries, self.access, **kwargs)

    def project(self):
        self.task["requirements"] = {"source": "project", "record": "ci-run-4821", "includeMarker": True}

    def clone(self, original, new):
        obj = deepcopy(self.entries[original])
        obj["metadata"].update(name=new, uid="test-" + new)
        self.entries[new] = obj
        return obj["spec"]

    def test_attached_record_needs_four_and_never_checks_destination(self):
        plan = self.plan()
        self.assertTrue(plan["ready"], plan["gaps"])
        self.assertCountEqual([c["category"] for c in plan["components"]], ["Model", "Harness", "Runtime", "Skill"])
        self.assertTrue(all(c["capabilities"] and c["uid"] and c["generation"] for c in plan["components"]))
        self.assertEqual(plan["templateRef"], "kagent/hybridteam-ci-supplied")
        self.access.assert_not_called()

    def test_project_record_requires_tool_and_named_read_only_access(self):
        self.project()
        plan = self.plan()
        self.assertTrue(plan["ready"], plan["gaps"])
        self.assertEqual(len(plan["components"]), 8)
        self.assertEqual(plan["destinationAccess"]["resource"], "hybridteam-ci-report")
        self.assertEqual(self.access.call_count, 4)
        self.assertEqual(plan["destinationAccess"]["verbs"], {"get": True, "patch": False, "update": False, "delete": False})
        for read, write in ((False, False), (True, True), (True, None)):
            with self.subTest(read=read, write=write):
                self.access.side_effect = lambda s, n, v: read if v == "get" else write
                revised = self.plan()
                self.assertFalse(revised["ready"])
                self.assertNotEqual(plan["fingerprint"], revised["fingerprint"])

    def test_other_write_authority_is_reported_even_if_patch_is_denied(self):
        self.project()
        for verb in ("update", "delete"):
            with self.subTest(verb=verb):
                self.access.side_effect = lambda s, n, v: v in ("get", verb)
                plan = self.plan()
                self.assertFalse(plan["ready"])
                self.assertTrue(any(verb.upper() in g for g in plan["gaps"]))
                self.assertFalse(plan["destinationAccess"]["verbs"]["patch"])

    def test_narrower_enabled_profile_is_selected_only_for_supported_task(self):
        self.assertEqual(self.plan()["agent"], "ci-brief-reader")
        self.entries["ci-brief-reader"]["spec"]["enabled"] = False
        self.assertEqual(self.plan()["agent"], "ci-summarizer")
        self.entries["ci-brief-reader"]["spec"]["enabled"] = True
        self.project()
        self.assertEqual(self.plan()["agent"], "ci-summarizer")

    def test_renamed_tool_and_permission_are_resolved_by_capabilities_and_binding(self):
        self.project()
        profile = self.entries["ci-summarizer"]["spec"]
        for old, new in (("ci-read-grant", "project-allowed-read"), ("read-ci-report", "another-connector")):
            component = self.clone(old, new)
            profile["components"].append(new)
            profile["componentVersions"][new] = component["version"]
            del self.entries[old]
        self.entries["another-connector"]["spec"]["settings"]["requiredGrant"] = "project-allowed-read"
        plan = self.plan()
        self.assertTrue(plan["ready"], plan["gaps"])
        self.assertIn("another-connector", [c["name"] for c in plan["components"]])

    def test_one_instruction_set_can_meet_two_requirements(self):
        self.task["requirements"]["includeMarker"] = True
        skill = self.clone("summarize-ci", "extract-and-cite")
        skill["capabilities"].append("ci.cite-marker")
        skill["settings"]["instructions"] += " Copy the marker exactly."
        profile = self.entries["ci-summarizer"]["spec"]
        profile["components"].append("extract-and-cite")
        profile["componentVersions"]["extract-and-cite"] = skill["version"]
        self.assertEqual([c["name"] for c in self.plan()["components"] if c["category"] == "Skill"], ["extract-and-cite"])
        self.task["requirements"]["includeMarker"] = False
        self.assertEqual([c["name"] for c in self.plan()["components"] if c["category"] == "Skill"], ["summarize-ci"])

    def test_missing_disabled_and_unpinned_entries_block_even_a_profile_claiming_the_capability(self):
        for mutation in ("deleted", "capability", "disabled", "pin", "reference", "instructions"):
            with self.subTest(mutation=mutation):
                self.entries = deepcopy(self.shipped)
                skill = self.entries["summarize-ci"]["spec"]
                if mutation == "deleted":
                    del self.entries["summarize-ci"]
                elif mutation == "pin":
                    for profile in ("ci-summarizer", "ci-brief-reader"):
                        del self.entries[profile]["spec"]["componentVersions"]["summarize-ci"]
                elif mutation == "instructions":
                    skill["settings"]["instructions"] = ""
                else:
                    skill.update({"capability": {"capabilities": ["other"]}, "disabled": {"enabled": False},
                                 "reference": {"reference": ""}}[mutation])
                self.assertFalse(self.plan()["ready"])

    def test_incompatible_pool_or_description_only_profile_blocks(self):
        self.entries["substrate-gvisor"]["spec"]["settings"]["workerPool"] = "kagent/other"
        self.assertFalse(self.plan()["ready"])
        self.entries = deepcopy(self.shipped)
        for profile in ("ci-summarizer", "ci-brief-reader"):
            del self.entries[profile]["spec"]["settings"]["suppliedTemplate"]
        self.assertFalse(self.plan()["ready"])

    def test_source_and_grant_must_bind_same_record_in_task_project(self):
        self.project()
        for component, field, value in (("read-ci-report", "destination", "other/hybridteam-ci-report"),
                                       ("project-ci-report", "record", "some-other-run"),
                                       ("ci-read-grant", "namespace", "other"), ("ci-read-grant", "verb", "create")):
            with self.subTest(component=component, field=field):
                self.entries = deepcopy(self.shipped)
                self.entries[component]["spec"]["settings"][field] = value
                self.assertFalse(self.plan()["ready"])
                self.access.assert_not_called()

    def test_runtime_rejects_unbound_first_choice_and_can_dispatch_the_next(self):
        wrong = self.clone("qwen-coder", "a-model")
        wrong["settings"]["executorBinding"] = "kagent/absent"
        profile = self.entries["ci-brief-reader"]["spec"]
        profile["components"].append("a-model")
        profile["componentVersions"]["a-model"] = wrong["version"]
        def verify(candidate):
            self.assertTrue(candidate["agentSettings"]["suppliedTemplate"])
            model = next(c for c in candidate["components"] if c["category"] == "Model")
            if model["settings"]["executorBinding"] == "kagent/absent":
                raise ValueError("model is not bound to the template")
            return {"agentRevision": "materialized-rev-1"}
        checked = Mock(side_effect=verify)
        plan = self.plan(verify_binding=checked)
        self.assertTrue(plan["ready"], plan["gaps"])
        self.assertEqual(checked.call_count, 2)
        self.assertEqual(plan["runtimeBinding"], {"agentRevision": "materialized-rev-1"})
        self.assertFalse(self.plan(verify_binding=lambda _: {})["ready"])

    def test_fingerprint_follows_selected_bindings_brief_and_evidence_only(self):
        fp = self.plan()["fingerprint"]
        self.entries["read-ci-report"]["metadata"]["generation"] = 7
        self.assertEqual(self.plan()["fingerprint"], fp)
        self.entries = dict(reversed(list(self.entries.items())))
        self.assertEqual(self.plan()["fingerprint"], fp)
        self.entries["qwen-coder"]["metadata"]["generation"] = 5
        self.assertNotEqual(self.plan()["fingerprint"], fp)
        self.assertNotEqual(self.plan(verify_binding=lambda _: {"agentRevision": "r1"})["fingerprint"],
                            self.plan(verify_binding=lambda _: {"agentRevision": "r2"})["fingerprint"])
        later = self.plan()["fingerprint"]
        self.task["brief"]["acceptance"] += " Include the marker."
        self.assertNotEqual(self.plan()["fingerprint"], later)

    def test_unknown_task_and_incomplete_brief_do_not_authorize_a_run(self):
        self.assertFalse(plan_task(self.task, "deploy", self.entries, self.access)["ready"])
        self.project()
        self.task["brief"]["outcome"] = "  "
        self.assertFalse(self.plan()["ready"])
        self.access.assert_not_called()


if __name__ == "__main__":
    unittest.main()
