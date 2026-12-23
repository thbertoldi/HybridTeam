"""Only synthetic acceptances. Exercise the real local receipt writer with no executor or network."""

import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from hybridteam_workspace.draft_case import InvalidDraft
from hybridteam_workspace.evidence import ATTACHMENTS, REVIEWED, fingerprint, review
from lab.pilot_lesson import draft

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import codex_work as pilot

FIELDS = {
    "opt_in": True,
    "name": "zero-values",
    "version": "1.0.0",
    "lesson": "Check whether zero is a valid count.",
    "applicability": "Integer counters.",
    "counterexample": "A duration may include fractions.",
}
BASE = "b" * 40
ORIGIN = "a" * 64


def reviewed(task):
    task["metadata"]["annotations"][REVIEWED] = review(task, None)["digest"]
    return task


def synthetic_delivery():
    scope = {
        "name": "private-task",
        "file": "workspace/hybridteam_workspace/metrics.py",
        "test": "test_counts",
        "request": "private-request",
        "brief": {key: "private-" + key for key in ("outcome", "context", "constraints", "acceptance")},
    }
    config = {
        "agent": pilot.AGENT,
        "model": "test-model",
        "effort": "high",
        "skills": pilot.SKILLS,
        "tasks": [scope],
    }
    skills = [
        {
            "name": name,
            "version": "1.0.0",
            "category": "Skill",
            "settings": {"instructions": "private-skill-" + name},
        }
        for name in pilot.SKILLS
    ]
    proposal = {
        "summary": "private-output",
        "check": "private-proposal",
        "edits": [{"before": "count = 1", "after": "count = 0"}],
    }
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        tests = root / "workspace/tests"
        tests.mkdir(parents=True)
        (tests / "test_counts.py").write_text("private-test")
        with (
            patch.object(pilot, "ROOT", root),
            patch.object(pilot, "git", return_value=BASE),
            patch.object(pilot, "blob", return_value="count = 1\n"),
            patch.object(pilot, "skill_snapshots", return_value=skills),
        ):
            job = pilot.prepare(config, BASE, pilot.CLI_VERSION)[scope["name"]]
        task = job.task
        task["metadata"].update(uid="example-uid", annotations={"hybridteam.local/source-revision": ORIGIN})
        task["spec"]["planRevision"] = 1
        plan = task["status"]["plan"]
        plan.update(taskUID=task["metadata"]["uid"], planRevision=1, scopeSha256=fingerprint(config))
        plan["origin"] = {
            "kind": "commit",
            "project": "private-org/private-project",
            "key": "private-key",
            "url": "https://example.invalid/private-code",
            "revision": ORIGIN,
        }
        plan["adaptation"] = {"memory": "enabled"}
        plan["fingerprint"] = fingerprint(plan)
        with (
            patch.object(pilot, "execute", return_value=(proposal, {})),
            patch.object(pilot, "regression", return_value=True),
        ):
            if not pilot.work(job, root):
                raise AssertionError("The synthetic patch fixture failed.")
    verdict = {"verdict": "accepted", "comment": "private-comment"}
    task["spec"]["evaluation"] = verdict
    task["status"]["evaluation"] = {**verdict, "by": "operator", "at": "2026-01-01T00:00:00Z"}
    return reviewed(task)


class PilotLesson(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.task = synthetic_delivery()

    def reject(self, task, **changes):
        with self.assertRaises(InvalidDraft) as error:
            draft(task, **{**FIELDS, **changes})
        self.assertNotIn("private-", str(error.exception))

    def change(self, key, value):
        task = deepcopy(self.task)
        fields = key.split(".")
        target = task
        for field in fields[:-1]:
            target = target[int(field)] if isinstance(target, list) else target[field]
        target[fields[-1]] = value
        return task

    def test_draft_contains_safe_provenance_and_portable_pins_without_granting_reuse(self):
        original = deepcopy(self.task)
        entry = draft(self.task, **FIELDS)
        self.assertEqual(self.task, original)
        self.assertEqual(set(entry), {"apiVersion", "kind", "metadata", "spec"})
        self.assertEqual(entry["kind"], "CatalogEntry")
        self.assertEqual(entry["metadata"], {"name": "zero-values", "namespace": "engineering"})
        spec, run = entry["spec"], original["status"]["run"]
        self.assertEqual(spec["category"], "Case")
        self.assertIs(spec["enabled"], False)
        self.assertIs(spec["reviewRequired"], True)
        self.assertEqual(spec["description"], FIELDS["lesson"])
        self.assertIn("example-uid/generations/1/runs/" + run["executionId"], spec["reference"])
        self.assertEqual(
            spec["componentVersions"],
            {
                "codex-patch-author": "1.0.0",
                "codex-model": "test-model",
                "codex-cli": pilot.CLI_VERSION.removeprefix("codex-cli "),
                "local-check": "1.0.0",
                "revise-code": "1.0.0",
                "generate-evidence": "1.0.0",
            },
        )
        self.assertCountEqual(spec["components"], spec["componentVersions"])
        settings = spec["settings"]
        self.assertEqual(settings["reviewScope"], "local-codex-pilot")
        self.assertEqual(settings["reviewedBy"], "operator")
        self.assertEqual(settings["ownerVerdict"], "accepted")
        self.assertEqual(settings["modelSource"], "requested")
        self.assertEqual(settings["originRevision"], ORIGIN)
        self.assertEqual(settings["executionId"], run["executionId"])
        self.assertEqual(settings["evidenceDigest"], review(original, None)["digest"])
        for key in ("baseCommit", "patchSha256", "candidateSha256"):
            self.assertEqual(settings[key], run["codeChange"][key])
        for text in ("private-", "example.invalid", "count = 0", "metrics.py", "approvedBy"):
            self.assertNotIn(text, json.dumps(entry))

    def test_explicit_opt_in_and_bounded_public_text(self):
        for key, value in (
            ("opt_in", False),
            ("opt_in", 1),
            ("name", "revise-code"),
            ("name", "Upper"),
            ("version", "private-key@company"),
            ("applicability", "https://example.invalid/"),
            ("lesson", "Bearer private-key"),
            ("lesson", "several\nlines"),
            ("counterexample", "x" * 241),
        ):
            with self.subTest(key=key):
                self.reject(self.task, **{key: value})

    def test_requires_current_local_operator_acceptance_and_no_attachments(self):
        for key, value in (
            ("metadata.generation", 2),
            ("metadata.deletionTimestamp", "now"),
            ("status.observedGeneration", True),
            ("status.phase", "Failed"),
            ("spec.requestedBy", "owner"),
            ("spec.evaluation", None),
            ("spec.evaluation.comment", "different"),
            ("spec.evaluation.verdict", "needs-work"),
            ("status.evaluation.by", "owner"),
            ("status.evaluation.at", ""),
            ("status.evaluation.verdict", "needs-work"),
            ("status.run.executionId", "ht-" + "e" * 32),
        ):
            with self.subTest(key=key):
                self.reject(self.change(key, value))
        for changes in ({REVIEWED: ""}, {REVIEWED: "b" * 64}, {ATTACHMENTS: "a" * 64}, {ATTACHMENTS: "bad"}):
            task = deepcopy(self.task)
            task["metadata"]["annotations"].update(changes)
            self.reject(task)
        for task in (None, {}, self.change("status.run", [])):
            self.reject(task)

    def test_stale_acceptance_does_not_follow_the_task_or_run(self):
        task = self.change("status.executionId", "ht-" + "e" * 32)
        task["status"]["run"]["executionId"] = task["status"]["executionId"]
        self.reject(task)
        self.reject(self.change("metadata.uid", "new-uid"))
        self.reject(self.change("status.run.usage", {"inputTokens": 1}))
        self.reject(reviewed(self.change("status.plan.fingerprint", "0" * 64)))

    def test_rehashed_receipts_still_need_the_exact_pilot_plan_inputs_patch_and_checks(self):
        for key, value in (
            ("status.plan.adaptation.memory", "disabled"),
            ("status.plan.origin.revision", "f" * 64),
            ("status.plan.taskUID", "other"),
            ("status.plan.planRevision", 2),
            ("status.plan.scopeSha256", "bad"),
            ("status.plan.components.1.settings.shell", "enabled"),
            ("status.plan.components.2.category", "Tool"),
            ("status.plan.check.module", "test_other"),
            ("status.plan.components.3.settings.instructions", "replaced"),
            ("status.plan.agentVersion", "2"),
            ("status.run.state", "TASK_STATE_FAILED"),
            ("status.run.toolCalls", ["unexpected"]),
            ("status.run.model", "other"),
            ("status.run.harness", "other"),
            ("status.run.skills.0.version", "other"),
            ("status.run.skills.1.instructions", "replacement"),
            ("status.run.skills.0.sha256", "e" * 64),
            ("status.run.skills", []),
            ("spec.request", "changed"),
            ("spec.brief.acceptance", "changed"),
            ("spec.requirements.materials", "changed"),
            ("status.run.inputDigests.files", {}),
            ("status.run.promptSha256", "d" * 64),
            ("status.run.result", "different"),
            ("status.run.codeChange.baseCommit", "f" * 40),
            ("status.run.codeChange.changedFiles", ["x.py"]),
            ("status.run.codeChange.patchSha256", "e" * 64),
            ("status.run.codeChange.candidateSha256", "bad"),
            ("status.run.checks.0.passed", 1),
            ("status.run.checks.1.observed", "Passed"),
            ("status.run.checks.2.passed", False),
            ("status.run.checks.2.observed", "Assertion failed"),
            ("status.run.checks", [{"passed": True}]),
        ):
            with self.subTest(key=key):
                task = self.change(key, value)
                plan = task["status"]["plan"]
                del plan["fingerprint"]
                plan["fingerprint"] = fingerprint(plan)
                self.reject(reviewed(task))
