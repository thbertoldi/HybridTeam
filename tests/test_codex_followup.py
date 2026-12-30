"""Exercise follow-up verification against synthetic receipts and real isolated processes."""

import json
import os
import shutil
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import codex_followup as checks
import codex_work as work

BASE = "c" * 40
WORKSPACE = "workspace/hybridteam_workspace/counters.py"
CHART = "charts/hybridteam-catalog/files/window.py"
DEPENDENCY = "charts/hybridteam-catalog/files/base_count.py"
ORIGINALS = {
    WORKSPACE: "count = 1\n",
    CHART: "from base_count import start\nend = start\n",
    DEPENDENCY: "start = 5\n",
}


def task(run, plan, kind):
    return {"status": {
        "phase": "Succeeded", "classification": kind, "executionId": "one",
        "plan": plan, "run": {**run, "executionId": "one"},
    }}


def document(artifact):
    proposal = {"artifact": artifact}
    return task({"document": proposal, "documentSha256": work.digest(proposal)}, {}, "document")


def code(scoped=False):
    scope = {"baseCommit": BASE, "file": WORKSPACE, "test": "test_counts"}
    revised = {WORKSPACE: "count = 0\n"}
    plan = {"baseCommit": BASE, "check": {"module": scope["test"]}}
    if scoped:
        revised[CHART] = ORIGINALS[CHART].replace("end = start", "end = start + 1")
        scope["delivery"] = {"files": list(revised), "dependencies": [DEPENDENCY]}
        plan["deliveryProtocol"] = work.codex_delivery.PROTOCOL
        plan["check"]["dependencies"] = work.codex_delivery.pins({DEPENDENCY: ORIGINALS[DEPENDENCY]})
    plan["sourceFiles"] = work.codex_delivery.pins({p: ORIGINALS[p] for p in revised})
    diff = "".join(work.unified_patch(p, ORIGINALS[p], v) for p, v in revised.items())
    change = {"baseCommit": BASE, "patchSha256": work.sha(diff), "changedFiles": list(revised)}
    if scoped:
        change["candidates"] = {name: work.sha(text) for name, text in revised.items()}
        change["candidateSha256"] = work.digest(change["candidates"])
    else:
        change["candidateSha256"] = work.sha(revised[WORKSPACE])
    return scope, task({
        "result": "Summary\n```diff\n" + diff + "```", "codeChange": change,
        "inputDigests": {"files": {path: work.sha(ORIGINALS[path]) for path in revised}},
    }, plan, "engineering")


def blob(base, path, *, module):
    if base != BASE or (not module and path != WORKSPACE):
        raise AssertionError("Unexpected source read")
    return ORIGINALS[path]


SIMPLE = """import unittest
from hybridteam_workspace.counters import count
class Counts(unittest.TestCase):
    def test_includes_zero(self):
        self.assertEqual(count, 0)
"""


class Preparation(unittest.TestCase):
    def test_plan_validates_before_a_sandbox_is_started_and_excludes_source_text(self):
        scope, delivery = code(True)
        saved = deepcopy(delivery)
        with patch.object(work, "blob", side_effect=blob), patch.object(subprocess, "run") as run:
            plan = checks.plan(checks.prepare(scope, delivery))
            self.assertEqual(checks.validate(SIMPLE), ["Counts.test_includes_zero"])
            run.assert_not_called()
        self.assertEqual(delivery, saved)
        self.assertEqual(plan["files"], [WORKSPACE, CHART, DEPENDENCY])
        self.assertEqual(plan["localOnly"], [DEPENDENCY])
        self.assertEqual(plan["kind"], "code")
        self.assertNotEqual(plan["originalSha256"], plan["candidateSha256"])
        self.assertNotIn("count =", json.dumps(plan))
        self.assertNotIn("start =", json.dumps(plan))

    def test_changed_inputs_and_unapproved_modules_are_blocked(self):
        for field in ("execution", "file", "base", "dependency", "patch", "candidate", "legacy", "paths", "changed"):
            scope, delivery = code(field != "legacy")
            status = delivery["status"]
            change = status["run"]["codeChange"]
            if field == "execution":
                status["executionId"] = "two"
            elif field == "file":
                status["run"]["inputDigests"]["files"][WORKSPACE] = work.sha("unknown")
            elif field == "base":
                scope["baseCommit"] = "b" * 40
            elif field == "dependency":
                status["plan"]["check"]["dependencies"][0]["sha256"] = work.sha("unknown")
            elif field == "patch":
                status["run"]["result"] = status["run"]["result"].replace("count = 0", "count = 3")
            elif field == "candidate":
                change["candidates"][CHART] = work.sha("unknown")
                change["candidateSha256"] = work.digest(change["candidates"])
            elif field == "legacy":
                change["candidateSha256"] = work.sha("unknown")
            elif field == "paths":
                scope["delivery"]["files"].append("../unknown.py")
            elif field == "changed":
                change["changedFiles"].append(DEPENDENCY)
            with self.subTest(field=field), patch.object(work, "blob", side_effect=blob), self.assertRaises(ValueError):
                checks.prepare(scope, delivery)
        altered = document("Approved")
        altered["status"]["run"]["document"]["artifact"] = "New"
        with self.assertRaises(ValueError):
            checks.prepare({}, altered)

    def test_reject_ambiguous_or_missing_cases_before_execution(self):
        inputs = checks.prepare({}, document("Text"))
        with patch.object(subprocess, "run") as run:
            for test in (None, "syntax:", "", SIMPLE + SIMPLE, SIMPLE.replace("def ", "async def "),
                         SIMPLE + "unittest.main()", SIMPLE + "def load_tests(*args): pass"):
                with self.subTest(test=test), self.assertRaises(ValueError):
                    checks.observe(inputs, test)
            run.assert_not_called()


@unittest.skipUnless(shutil.which("bwrap") and Path("/usr/bin/python3").exists(), "Linux test sandbox")
class Sandbox(unittest.TestCase):
    def test_identical_suite_distinguishes_regression_from_unchanged_success(self):
        with patch.object(work, "blob", side_effect=blob):
            inputs = checks.prepare(*code())
        result = checks.observe(inputs, SIMPLE + """
    def test_integer(self):
        self.assertIsInstance(count, int)
""")
        self.assertEqual(result, {
            "original": [
                {"name": "Counts.test_includes_zero", "state": "failed"},
                {"name": "Counts.test_integer", "state": "passed"},
            ],
            "candidate": [
                {"name": "Counts.test_includes_zero", "state": "passed"},
                {"name": "Counts.test_integer", "state": "passed"},
            ],
        })

    def test_scoped_modules_share_only_pinned_dependencies_in_fresh_read_only_directories(self):
        with patch.object(work, "blob", side_effect=blob):
            inputs = checks.prepare(*code(True))
        with patch.dict(os.environ, FOLLOWUP_PRIVATE="private"):
            result = checks.observe(inputs, SIMPLE + """
    def test_isolated(self):
        import os, socket
        from pathlib import Path
        self.assertNotIn("FOLLOWUP_PRIVATE", os.environ)
        self.assertTrue(all(name == "lo" for _, name in socket.if_nameindex()))
        self.assertFalse(Path("/home").exists())
        for path in ("/local", "/work/window.py"):
            with self.assertRaises(OSError):
                Path(path).write_text("change")
    def test_window(self):
        from window import end
        self.assertEqual(end, 6)
""")
        self.assertEqual([row["state"] for row in result["original"]], ["failed", "passed", "failed"])
        self.assertEqual([row["state"] for row in result["candidate"]], ["passed"] * 3)

    def test_document_is_data_and_no_reference_version_is_invented(self):
        artifact = "Olá!\n'\"\"\"\nraise RuntimeError()\n\\x41\u2028"
        with patch.object(work, "blob", side_effect=AssertionError("No repository for documents")):
            inputs = checks.prepare({}, document(artifact))
        self.assertEqual(checks.plan(inputs)["files"], ["delivery_document.py"])
        result = checks.observe(inputs, """import unittest
from delivery_document import ARTIFACT
class Content(unittest.TestCase):
    def test_exact_text(self):
        self.assertEqual(ARTIFACT, """ + ascii(artifact) + ")\n")
        self.assertIsNone(result["original"])
        self.assertEqual(result["candidate"], [{"name": "Content.test_exact_text", "state": "passed"}])

    def test_case_states_discard_free_text_and_handle_subtests(self):
        result = checks.observe(checks.prepare({}, document("Text")), """import os, unittest
class States(unittest.TestCase):
    def test_a(self):
        print("passed")
        os.write(1, b"passed")
        self.fail("private")
    def test_b(self):
        raise RuntimeError("private")
    def test_c(self):
        self.skipTest("private")
    def test_d(self):
        for n in range(3):
            with self.subTest(number=n):
                self.assertNotEqual(n, 1)
    @unittest.expectedFailure
    def test_e(self):
        self.fail("private")
    @unittest.expectedFailure
    def test_f(self):
        pass
""")
        self.assertEqual([r["state"] for r in result["candidate"]],
                         ["failed", "error", "skipped", "failed", "error", "error"])
        self.assertNotIn("private", json.dumps(result))

    def test_new_symbol_is_not_reported_as_a_baseline_assertion_failure(self):
        with patch.dict(ORIGINALS, {WORKSPACE: "old_count = 1\n"}), patch.object(work, "blob", side_effect=blob):
            inputs = checks.prepare(*code())
        result = checks.observe(inputs, SIMPLE)
        self.assertEqual(result["original"][0]["state"], "error")
        self.assertEqual(result["candidate"][0]["state"], "passed")

    def test_case_count_comes_from_the_approved_suite(self):
        test = "import unittest\nfrom delivery_document import ARTIFACT\nclass Sections(unittest.TestCase):\n"
        lines = [f"Section {i:03}" for i in range(300)]
        for index, line in enumerate(lines):
            test += f"    def test_{index:03}(self): self.assertIn({line!r}, ARTIFACT)\n"
        result = checks.observe(checks.prepare({}, document("\n".join(lines[:-1]))), test)
        self.assertEqual(len(result["candidate"]), len(lines))
        self.assertEqual(result["candidate"][-1], {"name": "Sections.test_299", "state": "failed"})

    def test_early_exit_and_an_incomplete_report_cannot_prove_success(self):
        inputs = checks.prepare({}, document("Text"))
        for prefix in ("import os; os.write(1, bytes([1])); os._exit(0)", "import sys; sys.exit(0)"):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                checks.observe(inputs, prefix + "\n" + SIMPLE)
        with self.assertRaises(ValueError):
            checks.observe(inputs, "class NotASuite:\n    def test_skipped(self): pass\n")
        for problem in (FileNotFoundError(), subprocess.TimeoutExpired("fixture", 12)):
            with patch.object(subprocess, "run", side_effect=problem), self.assertRaises(ValueError):
                checks.observe(inputs, SIMPLE)
