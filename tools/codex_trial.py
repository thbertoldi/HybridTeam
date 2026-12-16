"""Replay one Studio regression on two local Git snapshots. No Codex execution."""

import hashlib
import io
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "docs/examples/codex-pilot"
BEFORE = "645ebef72f6d6c07cc47a33729012ef868a4c7be"
AFTER = "47b5025524ba336fcffad4cd72a162c232dc2d44"


def git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args], cwd=ROOT, timeout=15,
        env={"PATH": os.environ.get("PATH", os.defpath), "TMPDIR": "/tmp", "KUBECONFIG": os.devnull,
             "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
             "GIT_NO_LAZY_FETCH": "1", "GIT_ALLOW_PROTOCOL": ""},
    )


def replay(revision, fixture, test):
    # Preserve the package's two relative symlinks and their targets from the same commit.
    archive = git("archive", "--format=tar", revision, "workspace/hybridteam_workspace",
                  "charts/hybridteam-catalog/files/component_review.py", "tools/draft_case.py")
    with tempfile.TemporaryDirectory(prefix="ht-resync-") as folder:
        with tarfile.open(fileobj=io.BytesIO(archive)) as source:
            source.extractall(folder, filter="data")
        root = Path(folder) / "workspace"
        (root / "test_task_inputs.py").write_bytes(fixture)
        script = root / "resync_regression.py"
        script.write_bytes(test)
        return subprocess.run(
            [sys.executable, "-I", "-B", str(script)], cwd=ROOT, timeout=30,
            env={"HOME": folder, "TMPDIR": "/tmp", "KUBECONFIG": os.devnull, "PATH": os.defpath},
            capture_output=True, text=True, check=False,
        )


def main():
    fixture = git("cat-file", "blob", AFTER + ":workspace/tests/test_task_inputs.py")
    test = (EXAMPLE / "resync_regression.py").read_bytes()
    print("Regression SHA-256", hashlib.sha256(test).hexdigest())
    for revision, code, observation, summary in (
        (BEFORE, 1, "stale draft HTTP 201, stored tasks 2", "FAILED (failures=1)"),
        (AFTER, 0, "stale draft HTTP 409, stored tasks 1", "OK"),
    ):
        result = replay(revision, fixture, test)
        if (result.returncode != code or result.stdout.strip() != observation
                or (revision == BEFORE and "(201, 2) != (409, 1)" not in result.stderr)
                or "Ran 1 test in " not in result.stderr or not result.stderr.rstrip().endswith(summary)):
            print(f"{revision[:7]} unexpected result (exit {result.returncode})", file=sys.stderr)
            print(result.stdout, result.stderr, file=sys.stderr)
            return 1
        print(f"{revision[:7]} {summary} (exit {result.returncode}), {result.stdout.strip()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
