"""Pack one verified version and collect only case states from a restricted Linux Job."""

import base64
import hashlib
import io
import json
import re
import zipfile

import codex_delivery
import codex_followup as local
from codex_work import digest, require

# Project each part as a separate immutable Secret at /input/<key>. Large
# individual modules and long suites can cross part boundaries.
_PART_BYTES = 768 * 1024
_FLAGS = ["-I", "-B", "-S", "-c"]
_WORKER = "import zipfile\n" + local._HARNESS_TEMPLATE % {
    "cases": "zipfile.ZipFile(sys.argv[1]).read('cases.json')",
    "path": "sys.argv[1]",
}

# The supervisor owns the only log descriptor. Disable access through
# /proc/1/fd before launching the suite under the same unprivileged UID.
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

# Import directly from the sealed archive. Neither the test nor a module
# under test can rewrite source files between verification and import.
fd = os.memfd_create('suite', os.MFD_CLOEXEC | os.MFD_ALLOW_SEALING)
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
    cases = archive.read('cases.json')
count = len(json.loads(cases))
marker = os.urandom(16)
with tempfile.TemporaryFile(dir='/tmp') as report:
    subprocess.run(
        [sys.executable, *{_FLAGS!r}, {_WORKER!r}, path],
        cwd=root, env={{'LANG': 'C.UTF-8'}}, pass_fds=(fd,), input=marker,
        stdout=report, stderr=subprocess.DEVNULL, timeout={local._TIMEOUT}, check=True,
    )
    report.seek(0)
    header = report.read(len(marker))
    states = report.read(count + 1)
if header != marker or len(states) != count or any(s not in {tuple(local._STATES)!r} for s in states):
    raise SystemExit(1)
with os.fdopen(log, 'wb') as stream:
    stream.write(hashlib.sha256(cases).hexdigest().encode('ascii') + b':' +
                 bytes(48 + s for s in states) + b'\\n')
"""
_COMMAND = ["/usr/bin/python", *_FLAGS, _SUPERVISOR]


def fingerprint():
    """Bind authorization to the supervisor, harness, transfer and observation format."""
    return digest([_COMMAND, _PART_BYTES, local._STATES])


def _sources(files):
    reason = "Unexpected follow-up module."
    require(isinstance(files, tuple) and files, reason)
    sources = {}
    for item in files:
        require(isinstance(item, tuple) and len(item) == 2, reason)
        path, text = item
        require(isinstance(path, str) and isinstance(text, str), reason)
        if path == "delivery_document.py":
            require(len(files) == 1, reason)
            name = path
        else:
            require(re.fullmatch(codex_delivery.MODULE, path), reason)
            name = path.removeprefix("workspace/") if path.startswith("workspace/") else path.rsplit("/", 1)[1]
        require(name != "check.py" and name not in sources, reason)
        sources[name] = text
    return sources


def prepare(files, test, names):
    """Return base64 Secret fields and a command containing only trusted code, size and digest."""
    require(names == local.validate(test), "The approved scenarios changed.")
    sources = _sources(files)
    sources["check.py"] = test
    sources["cases.json"] = json.dumps(names, separators=(",", ":"))
    payload = io.BytesIO()
    with zipfile.ZipFile(payload, "w") as archive:
        if any(path.startswith("hybridteam_workspace/") for path in sources):
            # zipimport needs a directory entry to discover a namespace package.
            archive.writestr(zipfile.ZipInfo("hybridteam_workspace/"), b"")
        for path, text in sources.items():
            archive.writestr(zipfile.ZipInfo(path), text.encode("utf-8"))
    raw = payload.getvalue()
    data = {
        f"part-{n:06d}": base64.b64encode(raw[start:start + _PART_BYTES]).decode("ascii")
        for n, start in enumerate(range(0, len(raw), _PART_BYTES))
    }
    return data, [*_COMMAND, str(len(data)), hashlib.sha256(raw).hexdigest()]


def parse(output, names):
    """Accept one complete, ordered report bound to the approved case list."""
    reason = "The isolated Job did not yield a complete result."
    require(
        isinstance(output, str) and isinstance(names, list) and names
        and all(isinstance(name, str) and name for name in names) and names == sorted(set(names)),
        reason,
    )
    binding, _, states = output.removesuffix("\n").partition(":")
    require(
        binding == digest(names) and len(states) == len(names) and re.fullmatch("[1-4]+", states),
        reason,
    )
    return [
        {"name": name, "state": local._STATES[int(state)]}
        for name, state in zip(names, states, strict=True)
    ]
