"""Verify a pinned openSUSE skill tree or compare a local candidate offline."""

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


def read_package(root, *, candidate=False):
    paths = [Path("LICENSE"), Path("README.md"), SKILL]
    files, executable = {}, {}
    remaining = 4 * 1024 * 1024
    if root.is_symlink() or (root / "skills").is_symlink():
        raise ValueError("Linked skill directory")
    if not (root / SKILL).is_dir():
        raise ValueError("Missing skill directory")
    entries = 0
    while paths:
        name = paths.pop()
        path = root / name
        if path.is_symlink():
            raise ValueError("Unexpected symbolic link")
        if path.is_dir() and (name == SKILL or SKILL in name.parents):
            for child in path.iterdir():
                entries += 1
                if entries > 1024:
                    raise ValueError("Too many entries for a packaging skill review")
                paths.append(name / child.name)
            continue
        if candidate and name.parent == Path(".") and not path.exists():
            # A removed top-level license or README must appear in the diff.
            continue
        if not path.is_file():
            raise ValueError("Missing file or unsupported entry")
        with path.open("rb") as stream:
            data = stream.read(remaining + 1)
        remaining -= len(data)
        if remaining < 0:
            raise ValueError("Package exceeds the review size limit")
        files[name.as_posix()] = data
        executable[name.as_posix()] = path.stat().st_mode & 0o111
    return files, executable


def manifest(files):
    hashes = {name: sha(data) for name, data in files.items()}
    digest = sha(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode())
    return hashes, digest


def verified(root):
    files, executable = read_package(root)
    hashes, digest = manifest(files)
    if digest != EXPECTED:
        raise ValueError(
            "Package differs from the pinned distribution, README or license"
        )
    return files, executable, hashes


def check(root, out=None, *, check_copy=False):
    files, executable, hashes = verified(root)
    if check_copy and any(executable.values()):
        raise ValueError("Executable bits on a private review copy")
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
        "manifestSha256": EXPECTED,
        "sha256": hashes,
    }


def catalog_impact(paths):
    """Only count explicit namespace, component and version matches."""
    if not paths:
        return None
    records = {}
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data = data.get("items", [data])
        if not isinstance(data, list):
            raise TypeError("Expected an exported CatalogEntry or list")
        for entry in data:
            if not isinstance(entry, dict) or entry.get("kind") != "CatalogEntry":
                raise ValueError("Expected a CatalogEntry")
            meta, spec = entry["metadata"], entry["spec"]
            key = (meta.get("namespace"), meta["name"])
            if key in records:
                raise ValueError("Duplicate catalog entry in the same namespace")
            records[key] = spec
    targets = {f"sha256:{EXPECTED}", f"{ORIGIN}/tree/{REVISION}/{SKILL}"}
    skills, citations, pins = {}, [], []
    for (ns, name), spec in records.items():
        if spec["category"] != "Skill":
            continue
        item = {"namespace": ns, "name": name, "version": spec["version"]}
        if spec["reference"] in targets:
            skills[ns, name] = item
        elif any(
            REVISION in spec.get("settings", {}).get(field, "")
            for field in ("instructions", "instruction")
        ):
            citations.append(item)
    for (ns, name), spec in records.items():
        if not ns or spec["category"] != "Agent":
            continue
        for component in spec.get("components", []):
            skill = skills.get((ns, component))
            if (
                skill
                and spec.get("componentVersions", {}).get(component) == skill["version"]
            ):
                pins.append(
                    {
                        "namespace": ns,
                        "agent": name,
                        "version": spec["version"],
                        "skill": component,
                        "skillVersion": skill["version"],
                    }
                )
    return {
        "entries": len(records),
        "packageSkills": list(skills.values()),
        "profilePins": pins,
        "sourceCitations": citations,
    }


def compare(root, candidate, catalogs=()):
    before, previous_mode, previous = verified(root)
    after, current_mode = read_package(candidate, candidate=True)
    current, digest = manifest(after)
    changes = []
    for name in sorted(previous.keys() | current.keys()):
        old, new = previous.get(name), current.get(name)
        was, now = previous_mode.get(name), current_mode.get(name)
        if (old, was) == (new, now):
            continue
        if old is None:
            change = "added"
        elif new is None:
            change = "removed"
        else:
            change = "modified" if old != new else "mode-only"
        sensitive = (
            was
            or now
            or name == f"{SKILL}/SKILL.md"
            or name.startswith((f"{SKILL}/scripts/", f"{SKILL}/agents/"))
            or before.get(name, b"").startswith(b"#!")
            or after.get(name, b"").startswith(b"#!")
        )
        changes.append(
            {
                "path": name,
                "change": change,
                "executionSensitive": bool(sensitive),
                "beforeSha256": old,
                "afterSha256": new,
                "beforeExecuteBits": None if was is None else oct(was),
                "afterExecuteBits": None if now is None else oct(now),
            }
        )
    return {
        "pinnedRevision": REVISION,
        "pinnedManifestSha256": EXPECTED,
        "candidateManifestSha256": digest,
        "changes": changes,
        "catalogImpact": catalog_impact(catalogs),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Local checkout or review copy")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--out", type=Path, help="Create this new directory after verification"
    )
    mode.add_argument(
        "--check-copy",
        action="store_true",
        help="Also reject executable bits on a staged copy",
    )
    mode.add_argument(
        "--compare", type=Path, help="Local candidate tree. Exit 1 for changes"
    )
    parser.add_argument(
        "--catalog",
        type=Path,
        nargs="+",
        help="Local CatalogEntry JSON files for --compare",
    )
    args = parser.parse_args()
    if args.catalog and not args.compare:
        parser.error("--catalog requires --compare")
    try:
        if args.compare:
            report = compare(args.root, args.compare, args.catalog)
        else:
            report = check(args.root, args.out, check_copy=args.check_copy)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2, sort_keys=True))
    if report.get("changes"):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
