"""Observe a separately authorized unittest suite against a verified local delivery."""

import ast
import json
import os
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import codex_delivery
import codex_work
from codex_work import digest, require, sha


@dataclass(frozen=True)
class Inputs:
    original: tuple[tuple[str, str], ...] | None
    candidate: tuple[tuple[str, str], ...]
    local: tuple[str, ...]


def _code(scope, recorded, run):
    change = run["codeChange"]
    base = recorded["baseCommit"]
    scoped = "delivery" in scope
    require(
        re.fullmatch("[0-9a-f]{40}", base)
        and base == scope["baseCommit"] == change["baseCommit"]
        and recorded["check"]["module"] == scope["test"]
        and recorded.get("deliveryProtocol") == (codex_delivery.PROTOCOL if scoped else None),
        "The delivery is outside the local code grant.",
    )
    primary = scope["file"]
    if scoped:
        files, local = codex_delivery.paths(scope["delivery"], primary)
    else:
        require(re.fullmatch(r"workspace/hybridteam_workspace/[a-z][a-z0-9_]*\.py", primary), "Unknown module.")
        files, local = [primary], []
    pins = recorded["sourceFiles"]
    dependencies = recorded["check"].get("dependencies", [])
    require(
        [item["path"] for item in pins] == files
        and [item["path"] for item in dependencies] == local
        and {item["path"]: item["sha256"] for item in pins} == run["inputDigests"]["files"],
        "The authorized list of modules changed.",
    )
    original = {}
    for item in pins + dependencies:
        name = item["path"]
        content = codex_work.blob(base, name, module=scoped)
        require(sha(content) == item["sha256"], "A pinned test input changed.")
        original[name] = content

    _, marker, block = run["result"].partition("```diff\n")
    patch = block.removesuffix("```")
    require(marker and block.endswith("```") and sha(patch) == change["patchSha256"], "The saved patch changed.")
    changed = change["changedFiles"]
    sections = re.split(r"(?=^--- a/[^\n]+\n\+\+\+ b/[^\n]+\n@@ )", patch, flags=re.MULTILINE)
    require(
        changed and changed == [path for path in files if path in changed] and not sections[0],
        "Unexpected changed modules.",
    )
    candidate = original.copy()
    for path, diff in zip(changed, sections[1:], strict=True):
        candidate[path] = codex_delivery.replay(path, original[path], diff)
        require(candidate[path] != original[path], "Empty change.")
    checksums = {path: sha(candidate[path]) for path in changed}
    if scoped:
        require(checksums == change["candidates"], "The proposed modules changed.")
    require(
        (digest(checksums) if scoped else checksums[primary]) == change["candidateSha256"],
        "The proposed version changed.",
    )
    return Inputs(tuple(original.items()), tuple(candidate.items()), tuple(local))


def prepare(scope, task):
    """Reconstruct inputs after the caller verifies the current operator, grant and receipt."""
    try:
        status = task["status"]
        run = status["run"]
        require(
            status["phase"] == "Succeeded" and status["executionId"] == run["executionId"],
            "A completed delivery is required.",
        )
        if status["classification"] == "document":
            document = run["document"]
            require(
                "codeChange" not in run
                and digest(document) == run["documentSha256"]
                and isinstance(document["artifact"], str),
                "The delivered document changed.",
            )
            module = "ARTIFACT = " + ascii(document["artifact"]) + "\n"
            return Inputs(None, (("delivery_document.py", module),), ())
        return _code(scope, status["plan"], run)
    except (KeyError, TypeError, AttributeError, IndexError, OSError, subprocess.SubprocessError) as exc:
        raise ValueError("Could not reconstruct the verified delivery.") from exc


def validate(test):
    """Derive the exact case list without importing any proposed code on the host."""
    try:
        require(isinstance(test, str), "Expected a Python test module.")
        module = ast.parse(test, filename="check.py")
        compile(module, "check.py", "exec")
    except (SyntaxError, RecursionError, OverflowError) as exc:
        raise ValueError("Invalid test module.") from exc
    cases = []
    for group in module.body:
        if isinstance(group, ast.Expr) and isinstance(group.value, ast.Call):
            fn = group.value.func
            require(not (isinstance(fn, ast.Attribute) and fn.attr == "main"), "Do not run a test launcher.")
        if isinstance(group, (ast.FunctionDef, ast.AsyncFunctionDef)):
            require(group.name != "load_tests", "Use explicit test methods.")
        if isinstance(group, ast.ClassDef):
            for method in group.body:
                if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) and method.name.startswith("test_"):
                    require(isinstance(method, ast.FunctionDef), "Use synchronous unittest methods.")
                    cases.append(f"{group.name}.{method.name}")
    require(cases and len(set(cases)) == len(cases), "Expected unique unittest cases.")
    return sorted(cases)


# Redirect Python and native stdout before importing the tests. A per-process
# marker distinguishes a complete run from an early exit or incidental output.
# The suite still runs in the interpreter it tests and requires owner review.
_HARNESS_TEMPLATE = """
import json, os, resource, sys, unittest
from pathlib import Path

def run():
    report = os.dup(1)
    os.dup2(2, 1)
    marker = sys.stdin.buffer.read()
    names = json.loads(%(cases)s)
    for limit, size in ((resource.RLIMIT_CPU, 4), (resource.RLIMIT_AS, 384 << 20),
                        (resource.RLIMIT_NPROC, 16), (resource.RLIMIT_FSIZE, len(names) + len(marker))):
        resource.setrlimit(limit, (size, size))
    states = {}
    class Result(unittest.TestResult):
        current = None
        def startTest(self, case):
            super().startTest(case)
            self.current = type(case).__name__ + '.' + case._testMethodName
            if self.current in states:
                raise ValueError()
        def stopTest(self, case):
            self.current = None
        def record(self, state):
            if self.current is None:
                raise ValueError()
            states[self.current] = max(states.get(self.current, 0), state)
        def addSuccess(self, case): self.record(1)
        def addSkip(self, case, reason): self.record(2)
        def addFailure(self, case, err): self.record(3)
        def addError(self, case, err): self.record(4)
        def addExpectedFailure(self, case, err): self.record(4)
        def addUnexpectedSuccess(self, case): self.record(4)
        def addSubTest(self, case, subtest, err):
            if err:
                self.record(3 if issubclass(err[0], case.failureException) else 4)
    sys.path.insert(0, %(path)s)
    try:
        import check
    except ImportError:
        # A new symbol can exist only on the proposed side. The suite could
        # not load for this version. No assertion outcome can be inferred.
        os.write(report, marker + bytes([4]) * len(names))
        return
    suite = unittest.defaultTestLoader.loadTestsFromModule(check)
    result = Result()
    suite.run(result)
    if result.testsRun != len(names) or sorted(states) != names:
        raise ValueError()
    os.write(report, marker + bytes(states[name] for name in names))

run()
"""

# Keep the local script byte-for-byte stable for previously approved plans.
_HARNESS = _HARNESS_TEMPLATE % {"cases": "Path('/work/cases.json').read_text()", "path": "'/work'"}
_STATES = {1: "passed", 2: "skipped", 3: "failed", 4: "error"}
_SANDBOX = (
    "bwrap", "--unshare-all", "--new-session", "--die-with-parent", "--cap-drop", "ALL",
    "--ro-bind", "/usr", "/usr", "--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64",
    "--dev", "/dev", "--proc", "/proc", "--clearenv", "--setenv", "LANG", "C.UTF-8",
)
_PYTHON = ("--chdir", "/work", "--remount-ro", "/", "/usr/bin/python3", "-I", "-B", "-S", "-c", _HARNESS)
_TIMEOUT = 12


def plan(inputs):
    """Bind approval to versions and runner settings, without disclosing local source text."""
    return {
        "kind": "document" if inputs.original is None else "code",
        "files": [path for path, _ in inputs.candidate],
        "localOnly": list(inputs.local),
        "runner": "Bubblewrap · Python unittest",
        "runnerSha256": digest([_SANDBOX, _PYTHON, _STATES, _TIMEOUT]),
        "originalSha256": digest(inputs.original) if inputs.original is not None else None,
        "candidateSha256": digest(inputs.candidate),
    }


def _run(files, test, names):
    launcher = shutil.which("bwrap")
    require(launcher, "Bubblewrap is required for an additional test.")
    marker = os.urandom(16)
    with tempfile.TemporaryDirectory(prefix="ht-followup-") as directory:
        root = Path(directory)
        for path, text in files:
            parent = root / "hybridteam_workspace" if path.startswith("workspace/") else root
            parent.mkdir(exist_ok=True)
            with (parent / Path(path).name).open("x", encoding="utf-8") as file:
                file.write(text)
        (root / "cases.json").write_text(json.dumps(names), encoding="ascii")
        with (root / "check.py").open("x", encoding="utf-8") as file:
            file.write(test)
        with tempfile.TemporaryFile() as report:
            result = subprocess.run(
                [*_SANDBOX, "--ro-bind", directory, "/work", *_PYTHON],
                executable=launcher, env={}, input=marker, stdout=report, stderr=subprocess.DEVNULL,
                check=False, timeout=_TIMEOUT,
            )
            report.seek(0)
            header = report.read(len(marker))
            states = report.read(len(names) + 1)
    require(
        not result.returncode and header == marker and len(states) == len(names)
        and all(state in _STATES for state in states),
        "The isolated suite did not yield a complete result.",
    )
    return [{"name": name, "state": _STATES[state]} for name, state in zip(names, states, strict=True)]


def observe(inputs, test):
    """After explicit authorization, use an independent sandbox per version of the same test."""
    names = validate(test)
    try:
        return {
            "original": _run(inputs.original, test, names) if inputs.original is not None else None,
            "candidate": _run(inputs.candidate, test, names),
        }
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("The isolated test was interrupted or unavailable.") from exc
