"""Compare primary delivery Jobs with the existing trusted local regression runner."""

import base64
import hashlib
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import codex_check
import delivery_payload as payload
import followup_payload
from codex_work import digest

if __package__:
    from . import test_followup_payload as sandbox
else:
    import test_followup_payload as sandbox

MODULE = "workspace/hybridteam_workspace/private_counter.py"
CHART = "charts/hybridteam-catalog/files/"
FILES = {
    MODULE: "value = 0\n",
    CHART + "offset.py": "first = 2\n",
    CHART + "window.py": "from offset import first\nend = first + 1\n",
}
TEST = """import unittest
from hybridteam_workspace import private_counter
from window import end

class CounterCheck(unittest.TestCase):
    def test_c1_updated(self):
        self.assertEqual(private_counter.value, 1)
    def test_c2_derived(self):
        self.assertEqual(end, 3)
    def test_c10_original(self):
        self.assertEqual(private_counter.value, 0)

def load_tests(loader, tests, pattern):
    return unittest.TestSuite([tests])
"""


class Contract(unittest.TestCase):
    def test_bind_the_version_and_order_without_placing_inputs_in_the_command(self):
        groups = ["C10", "C1", None]
        parts, command = payload.prepare(FILES, TEST, groups)
        self.assertEqual((parts, command), payload.prepare(FILES, TEST, groups))
        self.assertRegex(payload.fingerprint(), "^[0-9a-f]{64}$")
        self.assertNotEqual(payload.fingerprint(), followup_payload.fingerprint())
        self.assertEqual(command[:5], ["/usr/bin/python", "-I", "-B", "-S", "-c"])
        self.assertEqual(list(parts), ["part-000000"])
        raw = base64.b64decode(parts["part-000000"], validate=True)
        self.assertEqual(command[-2:], ["1", hashlib.sha256(raw).hexdigest()])
        for private in ("CounterCheck", "C10", "private_counter", "first = 2", "test_c1_updated"):
            self.assertNotIn(private, " ".join(command))
        for files, test, order in ((FILES, TEST, groups[::-1]), (FILES, TEST + "\n", groups),
                                   ({**FILES, MODULE: "value = 1"}, TEST, groups)):
            _, changed = payload.prepare(files, test, order)
            self.assertEqual(command[:-1], changed[:-1])
            self.assertNotEqual(command[-1], changed[-1])

    def test_reject_invalid_criteria_unapproved_paths_and_ambiguous_modules(self):
        for groups in (None, [], "C1", ["c1"], ["C01"], ["C0"], ["C1\n"], [1], [False], ["all"]):
            with self.subTest(groups=groups), self.assertRaises(ValueError):
                payload.prepare(FILES, TEST, groups)
        for files in (
            {}, {"../test.py": ""}, {CHART + "check.py": ""}, {"check.py": ""},
            {MODULE: b"binary"}, {MODULE: "", "private_counter.py": ""},
        ):
            with self.subTest(files=files), self.assertRaises(ValueError):
                payload.prepare(files, TEST, [None])

    def test_reject_partial_reordered_repeated_and_malformed_reports(self):
        groups = ["C1", None]
        prefix = digest(groups) + ":"
        valid = prefix + "10"
        self.assertEqual(payload.output_limit(groups), len(valid + "\n") + 1)
        for output in (valid, valid + "\n"):
            self.assertEqual(payload.parse(output, groups), [True, False])
        for output in (
            "", None, b"10", "10", prefix + "1", prefix + "001", prefix + "12", prefix + "１0",
            valid + "\n\n", valid + "\n" + valid, "noise" + valid, valid + " ", digest(groups[::-1]) + ":10",
        ):
            with self.subTest(output=output), self.assertRaises(ValueError):
                payload.parse(output, groups)


@unittest.skipUnless(shutil.which("bwrap") and Path("/usr/bin/python3").exists(), "Linux test sandbox")
class DeliverySuite(unittest.TestCase):
    def launch(self, files, test, groups, expected):
        process = sandbox.Supervisor().launch(*payload.prepare(files, test, groups))
        if expected is None:
            self.assertNotEqual(process.returncode, 0)
            self.assertEqual(process.stdout, "")
        else:
            self.assertEqual(process.returncode, 0)
            self.assertEqual(process.stdout, digest(groups) + ":" + "".join("1" if ok else "0" for ok in expected) + "\n")
            self.assertEqual(payload.parse(process.stdout, groups), expected)

    def test_nested_discovery_and_multifile_results_match_local_on_both_versions(self):
        groups = ["C10", "C2", "C1", None]
        for files, expected in (
            (FILES, [True, True, False, False]),
            ({**FILES, MODULE: "value = 1\n"}, [False, True, True, False]),
        ):
            self.assertEqual([codex_check.check_files(files, TEST, g) for g in groups], expected)
            self.launch(files, TEST, groups, expected)

    def test_real_workspace_composition_suite_with_its_pinned_imports(self):
        modules = ("adaptation", "component_review", "composition", "planner", "run_substrate",
                   "task_contract", "task_granularity", "task_scope")
        files = {CHART + name + ".py": (ROOT / CHART / (name + ".py")).read_text() for name in modules}
        test = (ROOT / "workspace/tests/test_same_composition.py").read_text()
        groups = ["C1", "C2", None]
        expected = [codex_check.check_files(files, test, group) for group in groups]
        self.assertEqual(expected, [True, True, True])
        self.launch(files, test, groups, expected)

    def test_full_suite_still_checks_untagged_regressions_when_the_criterion_passes(self):
        test = """import unittest
from hybridteam_workspace import sample
class Check(unittest.TestCase):
    def test_c1_present(self):
        self.assertIsInstance(sample.value, int)
    def test_preserve_zero(self):
        self.assertEqual(sample.value, 0)
"""
        for value, passed in ((0, True), (1, False)):
            source = f"value = {value}\n"
            self.assertEqual(codex_check.regression("sample.py", source, test), passed)
            self.launch({"sample.py": source}, test, ["C1", None], [True, passed])

    def test_each_group_has_fresh_modules_limits_and_private_output(self):
        files = {"sample.py": "import os\nos.write(2, b'private import')\nvalue = 0\n"}
        test = """import os, resource, sys, unittest
from hybridteam_workspace import sample
os.write(1, b"private stdout")
print("private message")
class Fresh(unittest.TestCase):
    def test_c1_mutation(self):
        self.assertEqual(sample.value, 0)
        sample.value += 1
        self.assertNotIn('PRIVATE_CANARY', os.environ)
        for limit, size in ((resource.RLIMIT_CPU, 4), (resource.RLIMIT_AS, 384 << 20),
                            (resource.RLIMIT_NPROC, 16), (resource.RLIMIT_FSIZE, 256)):
            self.assertEqual(resource.getrlimit(limit), (size, size))
        with self.assertRaises(OSError):
            os.truncate(sys.path[0], 0)
        with self.assertRaises(OSError):
            os.listdir('/proc/1/fd')
    def test_c2_fresh(self):
        self.assertEqual(sample.value, 0)
    def test_untagged(self):
        self.fail('private diagnostic')
"""
        self.launch(files, test, ["C1", "C1", "C2", None], [True, True, True, False])

    def test_missing_tests_compile_errors_skips_and_interrupted_groups_never_emit_partial_results(self):
        self.launch(FILES, "import unittest\n", [None], None)
        self.launch(FILES, TEST, ["C2", "C3"], None)
        self.launch({**FILES, CHART + "unused.py": "bad syntax!"}, TEST, ["C2"], None)
        self.launch(FILES, "import nonexistent_module\n" + TEST, [None], None)
        for decorator, operation in (
            ("", "self.skipTest('private')"), ("", "raise RuntimeError('private')"),
            ("", "os.write(1, b'passed'); os._exit(0)"),
            ("@unittest.expectedFailure", "pass"), ("@unittest.expectedFailure", "self.fail()"),
        ):
            test = f"""import os, unittest
class Errors(unittest.TestCase):
    def test_c1_ok(self): pass
    {decorator}
    def test_c2_other(self): {operation}
"""
            with self.subTest(operation=operation):
                self.launch(FILES, test, ["C1", "C2"], None)

    def test_large_dependency_and_modified_or_missing_secret_parts(self):
        files = {**FILES, CHART + "offset.py": "#" + "a" * (1024 * 1024) + "\nfirst = 2\n"}
        self.launch(files, TEST, ["C2"], [True])
        parts, command = payload.prepare(files, TEST, ["C2"])
        self.assertEqual(list(parts), ["part-000000", "part-000001"])
        first, second = parts.values()
        altered = base64.b64encode(base64.b64decode(second) + b"extra").decode("ascii")
        for change in ({"part-000000": first}, {**parts, "part-000001": altered},
                       {**parts, "part-000002": first}):
            result = sandbox.Supervisor().launch(change, command)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
