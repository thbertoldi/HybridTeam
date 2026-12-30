"""Extract the actual, digest-pinned default runtime images from the distributable charts."""

import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

# The retrieval service has no default image. CI scans its exported image directly.
RENDERS = {
    "hybridteam-catalog": ("python", ["--set", "workflow.enabled=true"]),
    "hybridteam-liz": ("python", ["--set", "project.cluster=preview,studio.origin=https://studio.example.com,tls.secretName=tls"]),
    "hybridteam-rancher": ("nginx", []),
}


def images(value):
    if isinstance(value, dict):
        for key, child in value.items():
            if key == "image":
                yield child
            else:
                yield from images(child)
    elif isinstance(value, list):
        for child in value:
            yield from images(child)


def runtime_reference(rendered, role):
    references = set(images(list(yaml.safe_load_all(rendered))))
    if len(references) != 1:
        raise ValueError(f"Expected exactly one distinct {role} runtime, got {references}")
    reference = references.pop()
    if not re.fullmatch(rf"cgr\.dev/chainguard/{role}@sha256:[0-9a-f]{{64}}", reference):
        raise ValueError(f"Unreviewed {role} runtime reference")
    return reference


def collect(stage):
    metadata = json.loads((stage / "COMPATIBILITY.json").read_text())
    if metadata["kind"] != "distribution" or set(metadata["charts"]) != set(RENDERS) | {"hybridteam-retrieval"}:
        raise ValueError("Unexpected distribution chart inventory")
    archives = {entry["archive"] for entry in metadata["charts"].values()}
    if archives != {archive.name for archive in stage.glob("*.tgz")}:
        raise ValueError("Chart archives differ from the compatibility manifest")
    selected = {}
    for chart, (role, settings) in RENDERS.items():
        archive = stage / metadata["charts"][chart]["archive"]
        rendered = subprocess.check_output(["helm", "template", "audit", str(archive), *settings], text=True)
        reference = runtime_reference(rendered, role)
        if selected.setdefault(role, reference) != reference:
            raise ValueError(f"Charts no longer share the pinned {role} runtime. Scan both before release.")
    return selected


if __name__ == "__main__":
    for runtime, ref in collect(Path(sys.argv[1])).items():
        print(runtime, ref)
