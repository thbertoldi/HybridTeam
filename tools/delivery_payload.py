"""Run a pinned delivery suite against one version in a restricted Linux Job."""

import base64
import hashlib
import io
import json
import re
import zipfile

import codex_followup
import followup_payload
from codex_work import digest, require

# Match codex_check.CHECK, including compilation of *every* pinned module,
# unittest discovery hooks and untagged cases in the full suite.
_CHECK = """
import os, resource, sys, unittest, zipfile

def run():
    report = os.dup(1)
    os.dup2(2, 1)
    marker = sys.stdin.buffer.read()
    for limit, size in ((resource.RLIMIT_CPU, 4), (resource.RLIMIT_AS, 384 << 20),
                        (resource.RLIMIT_NPROC, 16), (resource.RLIMIT_FSIZE, 256)):
        resource.setrlimit(limit, (size, size))
    path = sys.argv.pop(1)
    with zipfile.ZipFile(path) as archive:
        for module in archive.namelist():
            if module.endswith('.py'):
                compile(archive.read(module), module, 'exec')
    sys.path.insert(0, path)
    suite = unittest.defaultTestLoader.loadTestsFromName('check')
    if len(sys.argv) > 1:
        prefix = 'test_' + sys.argv[1].lower() + '_'
        def matching(group):
            for case in group:
                if isinstance(case, unittest.TestSuite):
                    yield from matching(case)
                elif case.id().split('.')[-1].startswith(prefix):
                    yield case
        suite = unittest.TestSuite(matching(suite))
    result = unittest.TestResult()
    suite.run(result)
    if not result.testsRun or result.errors or result.skipped or result.unexpectedSuccesses or result.expectedFailures:
        raise SystemExit(20)
    os.write(report, marker + (b'0' if result.failures else b'1'))

run()
"""

# Only PID 1 writes to the log. Its descriptors must also be inaccessible
# via /proc while each fresh interpreter imports the submitted modules.
_FLAGS = followup_payload._FLAGS
_SUPERVISOR = f"""
import os
log = os.dup(1)
with open(os.devnull, 'wb') as quiet:
    os.dup2(quiet.fileno(), 1)
    os.dup2(quiet.fileno(), 2)

import ctypes, fcntl, hashlib, json, subprocess, sys, tempfile, zipfile
from pathlib import Path

PR_SET_DUMPABLE = 4
if os.getpid() != 1 or os.getuid() != 65532 or ctypes.CDLL(None).prctl(PR_SET_DUMPABLE, 0, 0, 0, 0):
    raise SystemExit(1)

root = Path('/input')
parts = [f'part-{{n:06d}}' for n in range(int(sys.argv[1]))]
if {{p.name for p in root.iterdir() if not p.name.startswith('..')}} != set(parts):
    raise SystemExit(1)
fd = os.memfd_create('delivery', os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
with os.fdopen(fd, 'wb', closefd=False) as archive:
    for part in parts:
        archive.write((root / part).read_bytes())
fcntl.fcntl(fd, fcntl.F_ADD_SEALS,
            fcntl.F_SEAL_SEAL | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_GROW | fcntl.F_SEAL_WRITE)
path = f'/proc/self/fd/{{fd}}'
with open(path, 'rb') as archive:
    if hashlib.file_digest(archive, 'sha256').hexdigest() != sys.argv[2]:
        raise SystemExit(1)
with zipfile.ZipFile(path) as archive:
    groups = archive.read('groups.json')

bits = bytearray()
for group in json.loads(groups):
    marker = os.urandom(16)
    with tempfile.TemporaryFile(dir='/tmp') as report:
        command = [sys.executable, *{_FLAGS!r}, {_CHECK!r}, path]
        if group is not None:
            command.append(group)
        subprocess.run(
            command, cwd=root, env={{'LANG': 'C.UTF-8'}}, pass_fds=(fd,), input=marker,
            stdout=report, stderr=subprocess.DEVNULL, timeout={codex_followup._TIMEOUT}, check=True,
        )
        report.seek(0)
        result = report.read(len(marker) + 2)
    if result not in (marker + b'0', marker + b'1'):
        raise SystemExit(1)
    bits.append(result[-1])
if not bits:
    raise SystemExit(1)
with os.fdopen(log, 'wb') as stream:
    stream.write(hashlib.sha256(groups).hexdigest().encode('ascii') + b':' + bits + b'\\n')
"""
_COMMAND = ["/usr/bin/python", *_FLAGS, _SUPERVISOR]


def fingerprint():
    """Bind the planned execution to the group runner and its transfer format."""
    return digest([_COMMAND, followup_payload._PART_BYTES])


def _validate(groups):
    require(isinstance(groups, list) and groups and all(
        group is None or isinstance(group, str) and re.fullmatch(r"C[1-9][0-9]*", group)
        for group in groups
    ), "Expected delivery criteria or the full suite.")


def prepare(files, test, groups):
    """Pack the exact modules, trusted workspace test and ordered group list as Secret parts."""
    _validate(groups)
    require(isinstance(files, dict) and files and isinstance(test, str), "Invalid delivery suite.")
    modules = []
    for path, text in files.items():
        require(isinstance(path, str) and path.rsplit("/", 1)[-1] != "check.py", "Invalid check module.")
        # The legacy single-file runner also accepts a bare workspace filename.
        modules.append((path if "/" in path else "workspace/hybridteam_workspace/" + path, text))
    sources = followup_payload._sources(tuple(modules))
    sources["check.py"] = test
    sources["groups.json"] = json.dumps(groups, separators=(",", ":"))
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        if any(path.startswith("hybridteam_workspace/") for path in sources):
            archive.writestr(zipfile.ZipInfo("hybridteam_workspace/"), b"")
        for path, text in sources.items():
            archive.writestr(zipfile.ZipInfo(path), text.encode("utf-8"))
    raw = payload.getvalue()
    size = followup_payload._PART_BYTES
    parts = {
        f"part-{n:06d}": base64.b64encode(raw[start:start + size]).decode("ascii")
        for n, start in enumerate(range(0, len(raw), size))
    }
    return parts, [*_COMMAND, str(len(parts)), hashlib.sha256(raw).hexdigest()]


def output_limit(groups):
    """Allow one extra byte so truncation cannot hide a trailing log message."""
    _validate(groups)
    return 64 + 1 + len(groups) + 1 + 1


def parse(output, groups):
    """Return one boolean per requested group only after a complete, ordered report."""
    _validate(groups)
    reason = "The isolated delivery check did not yield a complete result."
    require(isinstance(output, str), reason)
    binding, _, bits = output.removesuffix("\n").partition(":")
    require(binding == digest(groups) and len(bits) == len(groups) and re.fullmatch("[01]+", bits), reason)
    return [bit == "1" for bit in bits]
