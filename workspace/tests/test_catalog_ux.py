"""Check the local catalog projection without starting a pilot or an executor."""

import unittest
from copy import deepcopy

from fastapi import HTTPException
from lab.codex_review import catalog
from lab.pilot_documents import profile


def task(plan):
    return {"status": {"plan": plan, "run": {"model": "receipt-only"}}}


class CatalogProjection(unittest.TestCase):
    def setUp(self):
        self.plan = profile({"model": "test-model", "effort": "high"})

    def test_documents_keep_the_requested_model_and_execution_limits(self):
        original = deepcopy(self.plan)
        entries = catalog({"documents": task(self.plan)})
        spec = entries[self.plan["agent"]]["spec"]
        self.assertEqual(spec["settings"], {
            "requestedModel": "test-model", "effort": "high",
            "shell": "disabled", "access": "read-only", "output": "structured text",
            "mode": "operator", "test": "Format and integrity",
        })
        self.assertEqual(spec["capabilities"], ["docs.write"])
        self.assertEqual(spec["componentVersions"], {c["name"]: c["version"] for c in self.plan["components"]})
        self.assertNotIn("enabled", spec)
        self.assertNotIn("status", entries[self.plan["agent"]])
        self.assertEqual(self.plan, original)

    def test_patch_and_document_profiles_share_only_the_model(self):
        code = deepcopy(self.plan)
        code.update(agent="codex-patch-author", requiredCapabilities=["code.revise", "evidence.prepare"])
        _, harness, runtime = code["components"]
        harness["name"] = "codex-cli"
        harness["settings"].update(output="exact replacements", extra="component-only")
        runtime["name"] = "local-check"
        runtime["settings"]["test"] = "Bubblewrap · isolated Python"
        code["components"].append({
            "category": "Skill", "name": "revise-code", "version": "1",
            "settings": {"instructions": "Read the supplied code."},
        })
        other = deepcopy(code)
        other["components"].reverse()
        other.update(summary="Task detail", check={"module": "task-test"}, taskUID="private-id")
        entries = catalog({"docs": task(self.plan), "a": task(code), "b": task(other)})
        patch = entries[code["agent"]]["spec"]
        self.assertEqual(patch["capabilities"], code["requiredCapabilities"])
        self.assertEqual(patch["settings"]["output"], "exact replacements")
        self.assertEqual(patch["settings"]["test"], runtime["settings"]["test"])
        self.assertNotIn("extra", patch["settings"])
        self.assertNotIn("instructions", patch["settings"])
        self.assertEqual(entries["revise-code"]["spec"]["settings"]["instructions"], "Read the supplied code.")
        self.assertEqual(entries[self.plan["agent"]]["spec"]["settings"]["output"], "structured text")
        for value in ["Task detail", "task-test", "private-id", "receipt-only"]:
            self.assertNotIn(value, str(patch))

    def test_no_implicit_choice_between_models_or_missing_settings(self):
        self.plan["components"].append({"name": "second", "category": "Model", "version": "2"})
        del self.plan["components"][1]["settings"]
        settings = catalog({"a": task(self.plan)})[self.plan["agent"]]["spec"]["settings"]
        self.assertEqual(settings, {"mode": "operator", "test": "Format and integrity"})

    def test_explicit_agent_is_authoritative_and_conflicts_fail_closed(self):
        agent = {"category": "Agent", "name": self.plan["agent"], "version": "1",
                 "capabilities": ["review"], "settings": {"role": "Reviewer"},
                 "components": ["codex-model"], "componentConditions": {"codex-model": "When requested"}}
        self.plan["components"].append(agent)
        self.assertEqual(catalog({"a": task(self.plan)})[agent["name"]]["spec"],
                         {k: v for k, v in agent.items() if k != "name"})
        other = deepcopy(self.plan)
        other["components"][-1]["settings"]["role"] = "Author"
        with self.assertRaises(HTTPException) as caught:
            catalog({"a": task(self.plan), "b": task(other)})
        self.assertEqual(caught.exception.status_code, 422)
