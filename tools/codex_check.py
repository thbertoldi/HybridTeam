"""Run pinned Python checks in a disposable, networkless Linux sandbox."""

import re
import subprocess
import tempfile
from pathlib import Path

# One trusted test module per assignment. A baseline assertion differs from a broken environment.
CHECK = """
import os, resource, sys, unittest
from pathlib import Path
resource.setrlimit(resource.RLIMIT_CPU, (4,4))
resource.setrlimit(resource.RLIMIT_AS, (384<<20,384<<20))
resource.setrlimit(resource.RLIMIT_NPROC, (16,16))
resource.setrlimit(resource.RLIMIT_FSIZE, (256,256))
output = sys.stdout
sys.stdout = open(os.devnull, "w")
for module in Path('/work').rglob('*.py'):
    compile(module.read_bytes(), str(module), "exec")
sys.path.insert(0, '/work')
suite = unittest.defaultTestLoader.loadTestsFromName('check')
if len(sys.argv) > 1:
    prefix = "test_" + sys.argv[1].lower() + "_"
    def matching(group):
        for case in group:
            if isinstance(case, unittest.TestSuite):
                yield from matching(case)
            elif case.id().split(".")[-1].startswith(prefix):
                yield case
    suite = unittest.TestSuite(matching(suite))
result = unittest.TestResult()
suite.run(result)
if not result.testsRun or result.errors or result.skipped or result.unexpectedSuccesses or result.expectedFailures:
    sys.exit(20)
print("assertion failed" if result.failures else "passed", file=output)
"""


def regression(path, source, test):
    return check_files({path: source}, test)


def check_files(files, test, criterion=None):
    """Load only pinned modules into a fresh read-only sandbox for this criterion."""
    if criterion is not None and not re.fullmatch(r"C[1-9][0-9]*", criterion):
        raise ValueError("Unknown criterion")
    with tempfile.TemporaryDirectory(prefix="ht-check-") as directory:
        root = Path(directory)
        for path, source in files.items():
            name = Path(path).name
            if not re.fullmatch(r"[a-z][a-z0-9_]*\.py", name) or name == "check.py":
                raise ValueError("Invalid check module")
            module = (root if path.startswith("charts/hybridteam-catalog/files/") else root / "hybridteam_workspace") / name
            module.parent.mkdir(exist_ok=True)
            with module.open("x", encoding="utf-8") as code:
                code.write(source)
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
            *([criterion] if criterion else []),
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
