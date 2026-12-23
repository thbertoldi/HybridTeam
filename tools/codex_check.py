"""Test one Python module in a disposable, networkless Linux sandbox."""

import subprocess
import tempfile
from pathlib import Path

# One trusted test module per assignment. A baseline assertion differs from a broken environment.
CHECK = """
import resource, sys, unittest
resource.setrlimit(resource.RLIMIT_CPU, (4,4))
resource.setrlimit(resource.RLIMIT_AS, (384<<20,384<<20))
resource.setrlimit(resource.RLIMIT_NPROC, (16,16))
resource.setrlimit(resource.RLIMIT_FSIZE, (256,256))
sys.path.insert(0, '/work')
suite = unittest.defaultTestLoader.loadTestsFromName('check')
result = unittest.TestResult()
suite.run(result)
if not result.testsRun or result.errors or result.skipped or result.unexpectedSuccesses or result.expectedFailures:
    sys.exit(20)
print("assertion failed" if result.failures else "passed")
"""


def regression(path, source, test):
    with tempfile.TemporaryDirectory(prefix="ht-check-") as directory:
        root = Path(directory)
        module = root / "hybridteam_workspace" / Path(path).name
        module.parent.mkdir()
        module.write_text(source, encoding="utf-8")
        (root / "check.py").write_text(test, encoding="utf-8")
        args = [
            "bwrap",
            "--unshare-all",
            "--new-session",
            "--die-with-parent",
            "--cap-drop",
            "ALL",
            "--ro-bind",
            "/usr",
            "/usr",
            "--symlink",
            "usr/lib",
            "/lib",
            "--symlink",
            "usr/lib64",
            "/lib64",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--ro-bind",
            directory,
            "/work",
            "--chdir",
            "/work",
            "--clearenv",
            "--setenv",
            "LANG",
            "C.UTF-8",
            "/usr/bin/python3",
            "-I",
            "-B",
            "-S",
            "-c",
            CHECK,
        ]
        # An early sys.exit(0) during import must never be taken as a successful test run.
        with tempfile.TemporaryFile() as report:
            code = subprocess.run(
                args,
                stdin=subprocess.DEVNULL,
                stdout=report,
                stderr=subprocess.DEVNULL,
                timeout=12,
                check=False,
            ).returncode
            report.seek(0)
            result = report.read(256)
        if code or result not in (b"passed\n", b"assertion failed\n"):
            raise ValueError("Sandbox, import or test error")
        return result == b"passed\n"
