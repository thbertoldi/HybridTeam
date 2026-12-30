"""Assemble the Studio artifact inside package-preview.sh's extracted commit."""

import gzip
import hashlib
import json
import platform
import shutil
import subprocess
import sys
import sysconfig
import tarfile
from pathlib import Path

import tomllib


def version(*command):
    return subprocess.check_output([*command, "--version"], text=True).strip()


def archive(folder, destination):
    # Keep native extensions as files and normalize tar metadata across builds.
    with (
        destination.open("wb") as raw,
        gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz,
        tarfile.open(fileobj=gz, mode="w|") as tar,
    ):
        for path in sorted(folder.rglob("*")):
            if path.is_symlink():
                raise ValueError(f"Unexpected link in Studio package: {path.name}")
            if path.is_file():
                entry = tarfile.TarInfo(str(path.relative_to(folder.parent)))
                entry.size = path.stat().st_size
                entry.mode = 0o755 if path == folder / "studio" else 0o644
                with path.open("rb") as stream:
                    tar.addfile(entry, stream)


def build(stage, kind="local-preview"):
    revision = (stage / "REVISION").read_text().strip()
    src = stage.parent / f"HybridTeam-{revision[:12]}"
    workspace = src / "workspace"
    ui = workspace / "ui"
    api_version = tomllib.loads((workspace / "pyproject.toml").read_text())["project"]["version"]
    ui_package = json.loads((ui / "package.json").read_text())
    target = sysconfig.get_platform()
    bundle = stage.parent / f"hybridteam-studio-{api_version}-{revision[:12]}-cp312-{target}"
    bundle.mkdir()

    subprocess.run(
        ["npm", "ci", "--include=dev", "--ignore-scripts", "--no-audit", "--no-fund", "--prefer-offline"],
        cwd=ui,
        check=True,
    )
    subprocess.run(["npm", "run", "build"], cwd=ui, check=True)
    shutil.copytree(ui / "dist", bundle / "ui/dist")
    for name in ("package.json", "package-lock.json"):
        shutil.copyfile(ui / name, bundle / "ui" / name)
    licenses = bundle / "ui/licenses"
    licenses.mkdir()
    for package in ui_package["dependencies"]:
        shutil.copyfile(ui / "node_modules" / package / "LICENSE", licenses / package.replace("/", "-"))

    # Copy the review and scope modules through their links to the catalog chart.
    api = bundle / "hybridteam_workspace"
    api.mkdir()
    for module in (workspace / api.name).glob("*.py"):
        if not module.resolve().is_relative_to(src):
            raise ValueError(f"Module outside the archived source: {module.name}")
        shutil.copyfile(module, api / module.name)
    for name in ("pyproject.toml", "uv.lock"):
        shutil.copyfile(workspace / name, bundle / name)
    requirements = bundle / "requirements.txt"
    with requirements.open("w") as output:
        subprocess.run(
            [
                "uv",
                "--no-config",
                "export",
                "--locked",
                "--extra",
                "s3",
                "--no-dev",
                "--no-emit-project",
                "--no-header",
                "--no-annotate",
                "--python",
                sys.executable,
            ],
            cwd=workspace,
            stdout=output,
            check=True,
        )
    vendor = bundle / "vendor"
    subprocess.run(
        [
            "uv",
            "--no-config",
            "pip",
            "install",
            "--python",
            sys.executable,
            "--no-build",
            "--require-hashes",
            "--link-mode",
            "copy",
            "--target",
            vendor,
            "-r",
            requirements,
        ],
        cwd=workspace,
        check=True,
    )
    # Console wrappers embed the builder's absolute Python path.
    shutil.rmtree(vendor / "bin")
    (vendor / ".lock").unlink(missing_ok=True)

    for name in ("LICENSE", "REVISION"):
        shutil.copyfile(stage / name, bundle / name)
    for name in ("studio", "run.py"):
        shutil.copyfile(src / "packaging/studio" / name, bundle / name)
    shutil.copyfile(src / "docs/studio-package.md", bundle / "README.md")

    charts = {}
    for chart in sorted(stage.glob("*.tgz")):
        prefix, component, chart_version = chart.stem.split("-", 2)
        charts[f"{prefix}-{component}"] = {"version": chart_version, "archive": chart.name}
    output = stage / (bundle.name + ".tar.gz")
    metadata = {
        "kind": kind,
        "revision": revision,
        "charts": charts,
        "studio": {
            "archive": output.name,
            "apiVersion": api_version,
            "uiVersion": ui_package["version"],
            "runtime": {
                "python": "CPython 3.12",
                "platform": target,
                "abi": sysconfig.get_config_var("SOABI"),
            },
            "builder": {
                "python": platform.python_version(),
                "libc": platform.libc_ver(),
                "uv": version("uv"),
                "node": version("node"),
                "npm": version("npm"),
            },
            "lockSHA256": {
                name: hashlib.sha256((bundle / name).read_bytes()).hexdigest()
                for name in ("uv.lock", "ui/package-lock.json")
            },
            "staticSHA256": {
                "/" + str(path.relative_to(ui / "dist")): hashlib.sha256(path.read_bytes()).hexdigest()
                for path in (ui / "dist").rglob("*")
                if path.is_file()
            },
        },
    }
    manifest = stage / "COMPATIBILITY.json"
    manifest.write_text(json.dumps(metadata, indent=2, sort_keys=True) + "\n")
    shutil.copyfile(manifest, bundle / manifest.name)
    archive(bundle, output)


if __name__ == "__main__":
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
        sys.exit("The Studio preview builder requires CPython 3.12.")
    build(Path(sys.argv[1]).resolve(), sys.argv[2] if len(sys.argv) > 2 else "local-preview")
