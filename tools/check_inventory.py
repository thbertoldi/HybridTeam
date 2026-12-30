"""Require component coverage and zero reported vulnerabilities in each distribution runtime."""

import json
import sys
from pathlib import Path

REQUIRED = {
    "studio": {"pkg:pypi/fastapi", "pkg:pypi/cryptography", "pkg:pypi/boto3", "pkg:npm/vue"},
    "retrieval": {"pkg:pypi/onnxruntime", "pkg:pypi/tokenizers", "pkg:apk/wolfi/python-3.12"},
    "python": {"pkg:apk/wolfi/wolfi-baselayout", "pkg:apk/wolfi/python-3.15"},
    "nginx": {"pkg:apk/wolfi/wolfi-baselayout", "pkg:apk/wolfi/nginx-mainline"},
}


def findings(report, required, reference=None):
    if report.get("bomFormat") != "CycloneDX" or not report.get("components"):
        raise ValueError("Missing CycloneDX inventory")
    if reference and report["metadata"]["component"]["name"] != reference:
        raise ValueError("Scanned image does not match the chart reference")
    purls = {p["purl"].split("@")[0] for p in report["components"] if p.get("purl")}
    missing = required - purls
    if missing:
        raise ValueError(f"Incomplete scan, missing {sorted(missing)}")
    vulnerabilities = report.get("vulnerabilities", [])
    if not isinstance(vulnerabilities, list):
        raise TypeError("Invalid vulnerability list")
    return sorted({entry["id"] for entry in vulnerabilities})


def main(stage):
    lines = (stage / "CHART_IMAGES").read_text().splitlines()
    references = dict(line.split() for line in lines)
    if len(lines) != len(references) or set(references) != REQUIRED.keys() - {"studio", "retrieval"}:
        raise ValueError("Unexpected chart runtime inventory")
    ok = True
    for name, required in REQUIRED.items():
        filename = stage / f"{name}.cdx.json"
        data = json.loads(filename.read_text())
        advisories = findings(data, required, references.get(name))
        print(f"{filename.name} • {len(data['components'])} components • {len(advisories)} advisories")
        if advisories:
            print("\n".join(advisories), file=sys.stderr)
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1])))
