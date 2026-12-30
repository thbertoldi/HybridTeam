"""Require component coverage and zero reported vulnerabilities in both distributable products."""

import json
import sys
from pathlib import Path


def findings(report, required):
    if report.get("bomFormat") != "CycloneDX" or not report.get("components"):
        raise ValueError("Missing CycloneDX inventory")
    purls = {p["purl"].split("@")[0] for p in report["components"] if p.get("purl")}
    missing = required - purls
    if missing:
        raise ValueError(f"Incomplete scan, missing {sorted(missing)}")
    vulnerabilities = report.get("vulnerabilities", [])
    if not isinstance(vulnerabilities, list):
        raise TypeError("Invalid vulnerability list")
    return sorted({entry["id"] for entry in vulnerabilities})


def main(studio, retrieval):
    ok = True
    for filename, required in (
        (studio, {"pkg:pypi/fastapi", "pkg:pypi/cryptography", "pkg:pypi/boto3", "pkg:npm/vue"}),
        (retrieval, {"pkg:pypi/onnxruntime", "pkg:pypi/tokenizers", "pkg:apk/wolfi/python-3.12"}),
    ):
        data = json.loads(Path(filename).read_text())
        advisories = findings(data, required)
        print(f"{Path(filename).name} • {len(data['components'])} components • {len(advisories)} advisories")
        if advisories:
            print("\n".join(advisories), file=sys.stderr)
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
