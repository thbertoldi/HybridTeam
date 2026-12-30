"""Local synthetic regression checks for delivery bookkeeping. No model call or operator decision."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import codex_check
import codex_delivery as delivery
import codex_work as worker
from lab.pilot_lesson import InvalidDraft, verify_candidate

BASE = "a" * 40
PRIMARY = "charts/hybridteam-catalog/files/primary.py"
SECONDARY = "charts/hybridteam-catalog/files/secondary.py"
SOURCES = {PRIMARY: "value = 0\n", SECONDARY: "other = 2\n"}
TEST = """import unittest
import primary
class Example(unittest.TestCase):
    def test_c1_value(self):
        self.assertEqual(primary.value, 1)
"""
OTHER_CHECK = """
    def test_unchanged_dependency(self):
        import secondary
        self.assertEqual(secondary.other, 2)
"""


@unittest.skipUnless(shutil.which("bwrap"), "Requires the isolated Linux operator")
class ReviewDelivery(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tests = self.root / "workspace/tests"
        self.tests.mkdir(parents=True)
        skills = [
            {
                "name": n,
                "version": "1.0.0",
                "category": "Skill",
                "settings": {"instructions": n},
            }
            for n in worker.SKILLS
        ]
        for name, value in [
            ("ROOT", self.root),
            ("git", lambda *args: BASE),
            ("blob", lambda base, name, **kw: SOURCES[name]),
            ("skill_snapshots", lambda _: skills),
        ]:
            self.enterContext(patch.object(worker, name, value))
        self.model = self.enterContext(patch.object(worker, "execute"))

    def prepare(self, test=TEST, text="Check the value."):
        (self.tests / "test_values.py").write_text(test)
        brief = {
            "outcome": "Set the value.",
            "context": "Example.",
            "constraints": "Python.",
            "acceptance": text,
        }
        row = {
            "name": "fixture",
            "file": PRIMARY,
            "test": "test_values",
            "request": "Set value to one.",
            "brief": brief,
        }
        config = {
            "agent": worker.AGENT,
            "model": "fixture-model",
            "effort": "high",
            "skills": worker.SKILLS + [delivery.SKILL],
            "tasks": [row],
        }
        scope = {"files": list(SOURCES), "dependencies": []}
        job = worker.prepare(
            config,
            BASE,
            worker.CLI_VERSION,
            delivery=scope,
            check_criteria="Check the value.",
        )["fixture"]
        job.task["metadata"].update(
            uid="fixture", annotations={"hybridteam.local/source-revision": "a" * 64}
        )
        job.task["spec"]["planRevision"] = 1
        plan = job.task["status"]["plan"]
        plan.update(
            planRevision=1,
            taskUID="fixture",
            origin={"revision": "a" * 64},
            adaptation={"memory": "enabled"},
            scopeSha256=worker.digest(scope),
        )
        plan["fingerprint"] = worker.digest(plan)
        return job

    def submit(self, job, extra=()):
        steps = [
            {"label": n, "detail": "Step detail.", "alternative": ""}
            for n in ["Load", "Edit", "Review"]
        ]
        rows = [
            {
                "criterion": key,
                "change": "Change a value.",
                "verify": "Check the value.",
                "limitation": "Local only.",
            }
            for key in delivery.criteria(job.task)
        ]
        proposal = {
            "summary": "Set the value.",
            "diagram": {"title": "Value", "criterion": "C1", "steps": steps},
            "evidence": rows,
            "edits": [
                {"path": PRIMARY, "before": "value = 0", "after": "value = 1"},
                *extra,
            ],
        }
        self.model.return_value = (proposal, {})
        ok = worker.work(job, self.root)
        saved = json.loads((self.root / "task.json").read_text())
        self.assertEqual(ok, saved["status"]["phase"] == "Succeeded")
        return ok, saved

    def test_intact_receipt_validates(self):
        ok, saved = self.submit(self.prepare())
        self.assertTrue(ok)
        self.assertTrue(verify_candidate(saved)[1])
        run = saved["status"]["run"]
        self.assertEqual(run["codeChange"]["changedFiles"], [PRIMARY])
        self.assertEqual(
            run["codeChange"]["patchSha256"],
            worker.sha((self.root / "change.patch").read_text()),
        )

    def test_drift_in_authorized_suite_blocks_model(self):
        job = self.prepare()
        job.test += "\n"
        ok, _saved = self.submit(job)
        self.assertFalse(ok)
        self.model.assert_not_called()

    def test_out_of_scope_edit_rejected(self):
        ok, _saved = self.submit(
            self.prepare(), [{"path": "external.py", "before": "x", "after": "y"}]
        )
        self.assertFalse(ok)
        self.assertFalse((self.root / "change.patch").exists())

    def test_uncovered_text_not_marked_as_tested(self):
        ok, saved = self.submit(
            self.prepare(text="Check the value.\nNew human criterion.")
        )
        self.assertTrue(ok)
        run = saved["status"]["run"]
        self.assertIsNone(run["delivery"]["evidence"][1]["candidatePassed"])
        self.assertTrue(verify_candidate(saved)[1])

    def test_invalid_python_in_changed_module_must_block_success(self):
        ok, _saved = self.submit(
            self.prepare(),
            [{"path": SECONDARY, "before": "other = 2", "after": "other ="}],
        )
        self.assertFalse(
            ok, "A secondary module with a syntax error was accepted as runnable."
        )

    def test_module_wide_regression_must_not_be_reported_as_passing(self):
        job = self.prepare(test=TEST + OTHER_CHECK)
        ok, _saved = self.submit(
            job, [{"path": SECONDARY, "before": "other = 2", "after": "other = 9"}]
        )
        full = codex_check.check_files(
            {PRIMARY: "value = 1\n", SECONDARY: "other = 9\n"}, job.test
        )
        self.assertFalse(full)
        self.assertFalse(
            ok, "A failing untagged test was filtered out of the authorized module."
        )

    def test_benign_stdout_does_not_replace_result(self):
        files = {PRIMARY: 'value = 1\nprint("diagnostic")\n'}
        self.assertTrue(codex_check.check_files(files, TEST, "C1"))

    def test_inconsistent_candidate_metadata_is_rejected(self):
        ok, saved = self.submit(self.prepare())
        self.assertTrue(ok)
        change = saved["status"]["run"]["codeChange"]
        change["candidates"][PRIMARY] = worker.sha("value = 2\n")
        change["candidateSha256"] = worker.digest(change["candidates"])
        with self.assertRaises((ValueError, InvalidDraft)):
            verify_candidate(saved)
