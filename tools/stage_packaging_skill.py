"""Verify a local openSUSE skill tree and optionally make a private review copy."""

import argparse
import hashlib
import json
import shutil
from pathlib import Path

ORIGIN = "https://github.com/openSUSE/openSUSE-packaging-skill"
VERSION = "v4.12.1"
REVISION = "f24258e2c9494f75f1e878cd9b8f53aa83c5ddaf"
SKILL = Path("skills/opensuse-packaging")
# Covers the names and bytes of the distribution, README and license. File modes
# are deliberately omitted so a non-executable review copy verifies identically.
EXPECTED = "636a3d13b88059a1c5593f3829c796cffe2264201530a446cf877c900340da62"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_package(root):
    paths = [Path("LICENSE"), Path("README.md"), SKILL]
    files = {}
    remaining = 4 * 1024 * 1024
    if (root / "skills").is_symlink():
        raise ValueError("Linked skill directory")
    while paths:
        name = paths.pop()
        path = root / name
        if path.is_symlink():
            raise ValueError("Unexpected symbolic link")
        if path.is_dir() and (name == SKILL or SKILL in name.parents):
            paths.extend(name / child.name for child in path.iterdir())
            continue
        if not path.is_file():
            raise ValueError("Missing file or unsupported entry")
        with path.open("rb") as stream:
            data = stream.read(remaining + 1)
        remaining -= len(data)
        if remaining < 0:
            raise ValueError("Package exceeds the review size limit")
        files[name.as_posix()] = data
    return files


def check(root, out=None):
    files = read_package(root)
    hashes = {name: sha(data) for name, data in files.items()}
    digest = sha(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode())
    if digest != EXPECTED:
        raise ValueError(
            "Package differs from the pinned distribution, README or license"
        )
    entry = files[(SKILL / "SKILL.md").as_posix()]
    if out is not None:
        out.mkdir(mode=0o700)
        try:
            for name, data in files.items():
                target = out / name
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("xb") as stream:
                    stream.write(data)
                target.chmod(0o600)
        except OSError:
            shutil.rmtree(out, ignore_errors=True)
            raise
    return {
        "source": ORIGIN,
        "version": VERSION,
        "revision": REVISION,
        "path": SKILL.as_posix(),
        "license": "Apache-2.0",
        "skillFiles": len(files) - 2,
        "entryCharacters": len(entry.decode("utf-8")),
        "entrySha256": sha(entry),
        "manifestSha256": digest,
        "sha256": hashes,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Local checkout or review copy")
    parser.add_argument(
        "--out", type=Path, help="Create this new directory after verification"
    )
    args = parser.parse_args()
    try:
        report = check(args.root, args.out)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
