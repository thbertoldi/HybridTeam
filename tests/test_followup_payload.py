"""Run the Kubernetes follow-up payload offline with synthetic inputs."""

import base64
import hashlib
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import codex_followup as local
import followup_payload as payload

MODULE = "workspace/hybridteam_workspace/private_counter.py"
CHART = "charts/hybridteam-catalog/files/"
DOCUMENT = (("delivery_document.py", "ARTIFACT = 'Private document'\n"),)
TEST = """import unittest
from delivery_document import ARTIFACT
class PrivateDocument(unittest.TestCase):
    def test_confidential(self):
        self.assertTrue(ARTIFACT)
"""


class Contract(unittest.TestCase):
    def test_preserve_local_approval_and_keep_inputs_out_of_the_job_command(self):
        plan = local.plan(local.Inputs(None, DOCUMENT, ()))
        self.assertEqual(plan["runnerSha256"], "36f26405c7a93e4ec81defed388b98fdb7017d57ee62134e02aabaa9915c1d80")
        self.assertRegex(payload.fingerprint(), r"^[0-9a-f]{64}$")
        self.assertNotEqual(payload.fingerprint(), plan["runnerSha256"])
        names = local.validate(TEST)
        data, command = payload.prepare(DOCUMENT, TEST, names)
        self.assertEqual((data, command), payload.prepare(DOCUMENT, TEST, names))
        self.assertEqual(command[:5], ["/usr/bin/python", "-I", "-B", "-S", "-c"])
        self.assertEqual(list(data), ["part-000000"])
        raw = base64.b64decode(data["part-000000"], validate=True)
        self.assertEqual(command[-2:], ["1", hashlib.sha256(raw).hexdigest()])
        for secret in ("Private document", "delivery_document.py", "PrivateDocument", "test_confidential"):
            self.assertNotIn(secret, " ".join(command))
        _, changed = payload.prepare(((MODULE, "value = 8"),), TEST, names)
        self.assertEqual(changed[:-1], command[:-1])
        self.assertNotEqual(changed[-1], command[-1])

    def test_reject_changed_cases_unexpected_paths_and_module_collisions(self):
        names = local.validate(TEST)
        for files in (
            (), ((MODULE, "a"), (MODULE, "b")), DOCUMENT + ((MODULE, "b"),),
            (("/work/other.py", "a"),), ((CHART + "../hidden.py", "a"),),
            ((CHART + "check.py", "a"),), ((MODULE, b"binary"),),
        ):
            with self.subTest(files=files), self.assertRaises(ValueError):
                payload.prepare(files, TEST, names)
        with self.assertRaises(ValueError):
            payload.prepare(DOCUMENT, TEST, ["Other.test_name"])

    def test_only_one_complete_report_in_the_approved_order(self):
        names = ["A.test_á", "B.test_b"]
        prefix = local.digest(names) + ":"
        valid = prefix + "14"
        for output in (valid, valid + "\n"):
            self.assertEqual(payload.parse(output, names), [
                {"name": names[0], "state": "passed"}, {"name": names[1], "state": "error"},
            ])
        for output in (
            None, b"14", "", "14", prefix, prefix + "1", prefix + "114", prefix + "05", prefix + "１4",
            valid + " ", valid + "\n\n", "noise\n" + valid, valid + "\n" + valid,
        ):
            with self.subTest(output=output), self.assertRaises(ValueError):
                payload.parse(output, names)
        for changed in ([], names[::-1], ["A.test_á", "C.test_c"], [names[0]] * 2):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                payload.parse(valid, changed)


def isolated_command(directory, command):
    # Keep the image's UID, PID namespace, read-only input and isolated flags
    # while using the CI host's Python binary in a networkless mount namespace.
    return [
        *local._SANDBOX, "--as-pid-1", "--uid", "65532", "--gid", "65532",
        "--setenv", "PRIVATE_CANARY", "private", "--tmpfs", "/tmp", "--ro-bind", directory,
        "/input", "--remount-ro", "/", "/usr/bin/python3", *command[1:],
    ]


@unittest.skipUnless(shutil.which("bwrap") and Path("/usr/bin/python3").exists(), "Linux test sandbox")
class Supervisor(unittest.TestCase):
    def launch(self, data, command):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            root.chmod(0o755)
            for key, value in data.items():
                part = root / key
                part.write_bytes(base64.b64decode(value, validate=True))
                part.chmod(0o444)
            result = subprocess.run(
                isolated_command(directory, command), text=True, capture_output=True, timeout=20, check=False,
            )
        self.assertEqual(result.stderr, "")
        return result

    def run_cases(self, files, test, codes):
        names = local.validate(test)
        result = self.launch(*payload.prepare(files, test, names))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, local.digest(names) + ":" + codes + "\n")
        return payload.parse(result.stdout, names)

    def test_imports_limits_read_only_archive_and_minimal_output_even_for_native_writes(self):
        files = (
            (MODULE, "import os\nos.write(2, b'private module')\nvalue = 3\n"),
            (CHART + "window.py", "from start import first\nend = first + 1\n"),
            (CHART + "start.py", "first = 2\n"),
        )
        self.run_cases(files, """import os, resource, sys, unittest
print('private import')
os.write(1, b'private stdout')
os.write(2, b'private stderr')
from hybridteam_workspace.private_counter import value
from window import end
class Cenários(unittest.TestCase):
    def test_a(self):
        self.assertEqual(value, end)
        self.assertNotIn('PRIVATE_CANARY', os.environ)
        for limit, size in ((resource.RLIMIT_CPU, 4), (resource.RLIMIT_AS, 384 << 20),
                            (resource.RLIMIT_NPROC, 16), (resource.RLIMIT_FSIZE, 20)):
            self.assertEqual(resource.getrlimit(limit), (size, size))
        with self.assertRaises(OSError):
            os.truncate(sys.path[0], 0)
        with self.assertRaises(OSError):
            os.listdir('/proc/1/fd')
        with self.assertRaises(OSError):
            os.mkdir('/input/new')
    def test_b(self):
        self.skipTest('private skip')
    def test_c(self):
        with self.subTest(label='private'):
            self.fail('private failure')
    def test_d(self):
        raise RuntimeError('private error')
""", "1234")

    def test_absent_symbol_is_an_error_on_the_original_side_only(self):
        test = TEST.replace("delivery_document", "hybridteam_workspace.private_counter")
        self.run_cases(((MODULE, "old = 1"),), test, "4")
        self.run_cases(((MODULE, "ARTIFACT = 1"),), test, "1")

    def test_large_document_and_300_scenarios_cross_secret_boundaries(self):
        lines = [f"Section {i:03}" for i in range(300)]
        artifact = "Olá!\nraise RuntimeError()\n" + "\n".join(lines[:-1]) + "x" * (1024 * 1024)
        document = {"artifact": artifact}
        inputs = local.prepare({}, {"status": {
            "phase": "Succeeded", "classification": "document", "executionId": "one",
            "run": {"executionId": "one", "document": document, "documentSha256": local.digest(document)},
        }})
        test = "import unittest\nfrom delivery_document import ARTIFACT\nclass Sections(unittest.TestCase):\n"
        test += "".join(f"    def test_{i:03}(self): self.assertIn({line!r}, ARTIFACT)\n"
                        for i, line in enumerate(lines))
        data, _ = payload.prepare(inputs.candidate, test, local.validate(test))
        self.assertEqual(list(data), ["part-000000", "part-000001"])
        self.assertTrue(all(len(base64.b64decode(value)) <= 768 * 1024 for value in data.values()))
        observed = self.run_cases(inputs.candidate, test, "1" * 299 + "3")
        self.assertEqual(observed, local.observe(inputs, test)["candidate"])

    def test_modified_missing_and_extra_input_never_produce_a_report(self):
        data, command = payload.prepare(DOCUMENT, TEST, local.validate(TEST))
        (key, encoded), = data.items()
        # A ZIP reader would tolerate these trailing bytes.
        extra = base64.b64encode(base64.b64decode(encoded) + b"altered").decode("ascii")
        for changed in ({}, {key: extra}, {**data, "part-000001": encoded}):
            result = self.launch(changed, command)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")

    def test_early_exit_import_failure_and_incomplete_suite_never_produce_a_report(self):
        for test in (
            "import os\nos.write(1, b'1')\nos._exit(0)\n" + TEST,
            "raise RuntimeError('private')\n" + TEST,
            TEST.replace("(unittest.TestCase)", ""),
        ):
            result = self.launch(*payload.prepare(DOCUMENT, test, local.validate(test)))
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(result.stdout, "")
