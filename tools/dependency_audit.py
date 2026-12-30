"""Check the repository's exact Python and npm inputs, then match them offline."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import tomllib
import zipfile
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
OSV_VERSION = "2.8.1"
OSV_SHA256 = "57f5f728d1d2e5fe74c38e9e900d3ce707316b206360cfc3a798eb997d183b1f"
ECOSYSTEMS = ("PyPI", "npm")
PIP = {"deploy/retrieval": "requirements.lock", "workspace/lab/retrieval": "requirements.txt"}
SCRIPTS = {"workspace/ui": {"build": "vite build"}, "tests/rancher-ui": {"test": "node --test *.test.cjs"}}
# Compare the complete set, including removals of install-script flags.
INSTALL_SCRIPTS = {
    (
        "workspace/ui",
        "esbuild",
        "0.28.2",
        "sha512-HKVLS8dvII+xoKW9kmqxbRKrnWEXfJJr/FZhhJmiqIB0e053QNYFqOBouTMO/k5sID4MvCiUCvv8b9M4h32wIA==",
    ),
    (
        "workspace/ui",
        "fsevents",
        "2.3.3",
        "sha512-5xoDfX+fL7faATnagmWPpbFtwh/R77WmMMqqHGS65C3vvB0YHrgF+B1YmZ3441tMj5n63k0212XNoJwzlhffQw==",
    ),
}


class AuditError(Exception):
    """A policy violation or incomplete audit. Only diagnostic text goes into CI."""


def require(condition, message):
    if not condition:
        raise AuditError(message)


def unique_keys(pairs):
    values = dict(pairs)
    require(len(values) == len(pairs), "Duplicate JSON keys")
    return values


def npm_packages(directory, manifest, lock, hooks):
    require(lock["lockfileVersion"] == 3, f"{directory} requires npm lockfile v3")
    packages = lock["packages"]
    require(
        manifest["scripts"] == SCRIPTS[directory] and not packages[""].get("hasInstallScript"),
        f"{directory} scripts need review",
    )
    for key in ("dependencies", "devDependencies", "optionalDependencies", "peerDependencies"):
        deps = manifest.get(key, {})
        require(deps == packages[""].get(key, {}), f"{directory} stale {key}")
        for name, pin in deps.items():
            require(
                packages["node_modules/" + name]["version"] == pin, f"{directory} requires exact direct pins"
            )

    result = set()
    for path, data in packages.items():
        if not path:
            continue
        name = path.rsplit("node_modules/", 1)[-1]
        version, digest = data["version"], data["integrity"]
        require(
            path.startswith("node_modules/")
            and re.fullmatch(r"(@[\w.-]+/)?[\w.-]+", name)
            and data.get("name", name) == name
            and re.fullmatch(r"\d+\.\d+\.\d+(?:-[\w.-]+)?", version),
            f"{directory} invalid npm pin",
        )
        filename = f"{name.split('/')[-1]}-{version}.tgz"
        require(
            data["resolved"] == f"https://registry.npmjs.org/{name}/-/{filename}"
            and re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", digest),
            f"{directory} invalid registry URL or integrity for {name}",
        )
        if data.get("hasInstallScript"):
            hooks.add((directory, name, version, digest))
        result.add(("npm", name, version))
    return result


def requirements(text, *, hashed):
    result = {}
    for line in text.replace("\\\n", " ").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        pin, *hashes = line.split()
        match = re.fullmatch(r"([\w.-]+)(\[binary\])?==([0-9][\w.+-]*)", pin)
        require(
            match
            and bool(hashes) == hashed
            and all(re.fullmatch(r"--hash=sha256:[a-f0-9]{64}", value) for value in hashes),
            "Expected exact requirement pins and SHA-256 hashes in compiled requirements",
        )
        name, extra, version = match.groups()
        name = re.sub(r"[-_.]+", "-", name.lower())
        require(name not in result, "Duplicate requirement")
        result[name] = version
        if extra:
            require(not hashed and name == "psycopg", "Unreviewed requirement extra")
            result["psycopg-binary"] = version
    require(result, "Empty requirements file")
    return {("PyPI", name, version) for name, version in result.items()}


def uv_packages(manifest, lock):
    project = manifest["project"]
    require(lock["requires-python"] == project["requires-python"], "Stale Python constraint")
    require(
        "build-system" not in manifest and "uv" not in manifest.get("tool", {}),
        "New Python dependency configuration needs review",
    )
    (root,) = [item for item in lock["package"] if item["source"] == {"virtual": "."}]
    require((root["name"], root["version"]) == (project["name"], project["version"]), "Stale uv project")
    direct = {(entry, "") for entry in project["dependencies"]}
    for extra, entries in project.get("optional-dependencies", {}).items():
        direct.update((entry, f"extra == '{extra}'") for entry in entries)
    metadata = root["metadata"]["requires-dist"]
    require(
        direct == {(row["name"] + row["specifier"], row.get("marker", "")) for row in metadata},
        "Stale uv dependency declarations",
    )
    groups = root["metadata"].get("requires-dev", {})
    require(
        {key: sorted(values) for key, values in manifest.get("dependency-groups", {}).items()}
        == {key: sorted(row["name"] + row["specifier"] for row in values) for key, values in groups.items()},
        "Stale uv dependency groups",
    )
    metadata = metadata + [row for values in groups.values() for row in values]

    result = set()
    for item in lock["package"]:
        if item is root:
            continue
        require(
            re.fullmatch(r"[a-z0-9][a-z0-9-]*", item["name"])
            and re.fullmatch(r"[0-9][\w.+-]*", item["version"]),
            "Invalid uv package pin",
        )
        require(
            item["source"] == {"registry": "https://pypi.org/simple"} and item["wheels"],
            "Expected PyPI registry and wheels in uv.lock",
        )
        for artifact in item["wheels"] + ([item["sdist"]] if "sdist" in item else []):
            require(
                artifact["url"].startswith("https://files.pythonhosted.org/packages/")
                and re.fullmatch(r"sha256:[a-f0-9]{64}", artifact["hash"]),
                "Unexpected uv artifact URL or hash",
            )
        result.add(("PyPI", item["name"], item["version"]))
    names = {name for _, name, _ in result}
    require(
        all(row["name"] in names for row in metadata)
        and all(dep["name"] in names for entry in lock["package"] for dep in entry.get("dependencies", [])),
        "Missing package in uv.lock",
    )
    for row in metadata:
        if row["specifier"].startswith("=="):
            require(("PyPI", row["name"], row["specifier"][2:]) in result, "Stale uv pin")
    return result


def inventory(root, stage):
    """Only copy checked lock data. Never inherit scanner overrides from the checkout."""
    inputs = set()
    expected = {}

    def read(relative):
        path = root / relative
        require(path.resolve() == path and path.is_file(), f"Missing or linked {relative}")
        inputs.add(relative)
        return path.read_text(encoding="utf-8")

    def add(path, content, packages):
        require(packages, f"Empty lockfile {path}")
        # OSV recognizes the requirements.txt basename for both pip lock formats.
        target = stage / path.replace("requirements.lock", "requirements.txt")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        expected[target] = (path, packages)

    hooks = set()
    for directory in SCRIPTS:
        path = f"{directory}/package-lock.json"
        content = read(path)
        data = json.loads(content, object_pairs_hook=unique_keys)
        manifest = json.loads(read(f"{directory}/package.json"), object_pairs_hook=unique_keys)
        add(path, content, npm_packages(directory, manifest, data, hooks))
    require(hooks == INSTALL_SCRIPTS, "Changed npm install scripts or package digests need review")
    for directory, filename in PIP.items():
        path = f"{directory}/{filename}"
        content = read(path)
        packages = requirements(content, hashed=True)
        direct = requirements(read(f"{directory}/requirements.in"), hashed=False)
        require(direct <= packages, f"Stale {path}")
        add(path, content, packages)
    content = read("workspace/uv.lock")
    manifest = tomllib.loads(read("workspace/pyproject.toml"))
    add("workspace/uv.lock", content, uv_packages(manifest, tomllib.loads(content)))

    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    for path in tracked:
        if re.fullmatch(
            r"package(-lock)?\.json|npm-shrinkwrap\.json|\.npmrc|yarn\.lock|pnpm-lock\.yaml|"
            r"bun\.lockb?|pyproject\.toml|uv\.(lock|toml)|requirements[^/]*\.(in|txt|lock)|"
            r"Pipfile(\.lock)?|poetry\.lock|pylock.*\.toml|setup\.(py|cfg)",
            Path(path).name,
        ):
            require(path in inputs, f"Uncovered dependency file {path!a}")
    return expected


def download(cache):
    """Fetch fixed public resources only. Keep the server's database publication time."""
    base = "https://github.com/google/osv-scanner/releases/download"
    url = f"{base}/v{OSV_VERSION}/osv-scanner_linux_amd64"
    with urlopen(url, timeout=90) as response, (cache / "osv-scanner").open("xb") as target:
        shutil.copyfileobj(response, target)
    for ecosystem in ECOSYSTEMS:
        target = cache / "osv-scalibr" / ecosystem / "all.zip"
        target.parent.mkdir(parents=True)
        url = f"https://osv-vulnerabilities.storage.googleapis.com/{ecosystem}/all.zip"
        with urlopen(url, timeout=90) as response:
            require(response.status == 200 and response.url == url, f"Unexpected {ecosystem} response")
            modified = parsedate_to_datetime(response.headers["Last-Modified"]).timestamp()
            with target.open("xb") as stream:
                shutil.copyfileobj(response, stream)
            require(
                target.stat().st_size == int(response.headers["Content-Length"]),
                f"Incomplete {ecosystem} download",
            )
        os.utime(target, (modified, modified))


def check_database(path, ecosystem):
    age = time.time() - path.stat().st_mtime
    require(-300 <= age <= 48 * 3600, f"Invalid publication time or stale {ecosystem} database")
    with zipfile.ZipFile(path) as archive:
        require(archive.testzip() is None, f"Corrupt {ecosystem} database")
        for prefix in ("MAL-", "GHSA-"):
            record = next((name for name in archive.namelist() if name.startswith(prefix)), None)
            require(record, f"Missing {prefix} records for {ecosystem}")
            data = json.loads(archive.read(record))
            require(
                data["id"] + ".json" == record
                and any(row["package"]["ecosystem"] == ecosystem for row in data["affected"]),
                f"Unexpected {prefix} data for {ecosystem}",
            )


def findings(process, expected):
    # OSV can emit package data on database errors. Never accept that partial report.
    require(process.returncode in (0, 1), f"OSV-Scanner failed with status {process.returncode}")
    require(not process.stderr.strip(), "OSV-Scanner reported an error")
    results = json.loads(process.stdout, object_pairs_hook=unique_keys)["results"]
    remaining = dict(expected)
    alerts = set()
    for result in results:
        path = Path(result["source"]["path"])
        require(path in remaining, "Unexpected or duplicate scan source")
        source, packages = remaining.pop(path)
        seen = set()
        for row in result["packages"]:
            pkg = row["package"]
            package = (pkg["ecosystem"], pkg["name"], pkg["version"])
            seen.add(package)
            for advisory in row.get("vulnerabilities", []):
                require(re.fullmatch(r"[a-zA-Z0-9._-]+", advisory["id"]), "Invalid advisory ID")
                alerts.add((source, *package, advisory["id"]))
        require(seen == packages, f"Incomplete or unexpected package coverage for {source}")
    require(not remaining, "Missing lockfile in scanner report")
    require(process.returncode == int(bool(alerts)), "OSV exit status disagrees with report")
    return sorted(alerts)


def scan(cache, stage, expected):
    scanner = cache / "osv-scanner"
    with scanner.open("rb") as binary:
        require(
            hashlib.file_digest(binary, "sha256").hexdigest() == OSV_SHA256, "OSV-Scanner checksum mismatch"
        )
    for ecosystem in ECOSYSTEMS:
        check_database(cache / "osv-scalibr" / ecosystem / "all.zip", ecosystem)
    if not os.access(scanner, os.X_OK):
        scanner.chmod(0o500)
    command = [
        str(scanner),
        "scan",
        "source",
        "--offline",
        "--no-resolve",
        "--all-packages",
        "--all-vulns",
        "--format=json",
        "--verbosity=error",
    ]
    command.extend(f"--lockfile={path}" for path in expected)
    process = subprocess.run(
        command,
        cwd=stage,
        timeout=300,
        capture_output=True,
        check=False,
        env={"OSV_SCANNER_LOCAL_DB_CACHE_DIRECTORY": str(cache), "HOME": str(stage)},
    )
    return findings(process, expected)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--offline", type=Path, help="use a previously downloaded scanner and databases")
    options.add_argument("--save-cache", type=Path, help="download to a new directory and retain it")
    args = parser.parse_args(argv)
    try:
        with tempfile.TemporaryDirectory() as temporary:
            stage = Path(temporary).resolve() / "locks"
            expected = inventory(ROOT, stage)
            if args.offline:
                cache = args.offline.resolve()
            else:
                cache = (args.save_cache or stage.parent / "cache").resolve()
                cache.mkdir(mode=0o700)
                download(cache)
            alerts = scan(cache, stage, expected)
        count = sum(len(packages) for _, packages in expected.values())
        unique = {package for _, packages in expected.values() for package in packages}
        malicious = sum(alert[-1].startswith("MAL-") for alert in alerts)
        print(
            f"OSV-Scanner {OSV_VERSION} checked {count} entries across {len(expected)} locks "
            f"({len(unique)} distinct package versions). "
            f"{len(alerts)} findings including {malicious} MAL records."
        )
        for source, ecosystem, name, version, advisory in alerts:
            print(
                f"- {source} — {ecosystem} {name} {version} [{advisory}](https://osv.dev/vulnerability/{advisory})"
            )
        return int(bool(alerts))
    except AuditError as error:
        print(f"Audit blocked. {error}", file=sys.stderr)
    except (
        OSError,
        HTTPException,
        subprocess.SubprocessError,
        zipfile.BadZipFile,
        KeyError,
        TypeError,
        ValueError,
        AttributeError,
    ) as error:
        print(
            f"Audit incomplete ({type(error).__name__}). Check inputs, scanner and databases.",
            file=sys.stderr,
        )
    return 2


if __name__ == "__main__":
    sys.exit(main())
