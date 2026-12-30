"""Refuse empty inventories and advisories even without an available fix."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from chart_images import RENDERS, collect, runtime_reference
from check_inventory import findings


class InventoryTest(unittest.TestCase):
    def setUp(self):
        self.required = {"pkg:pypi/example"}
        self.data = {"bomFormat": "CycloneDX", "components": [{"purl": "pkg:pypi/example@1.0"}]}

    def test_unfixed_advisory_blocks(self):
        self.assertEqual(findings(self.data, self.required), [])
        self.data["vulnerabilities"] = [{"id": "advisory"}]
        self.assertEqual(findings(self.data, self.required), ["advisory"])

    def test_empty_missing_and_incomplete(self):
        for data in ({}, {**self.data, "components": []}, {**self.data, "vulnerabilities": None}):
            with self.assertRaises((TypeError, ValueError)):
                findings(data, self.required)
        with self.assertRaises((TypeError, ValueError)):
            findings(self.data, {"pkg:npm/example"})

    def test_image_inventory_is_bound_to_the_scanned_reference(self):
        self.data["metadata"] = {"component": {"name": "image-a"}}
        self.assertEqual(findings(self.data, self.required, "image-a"), [])
        with self.assertRaisesRegex(ValueError, "does not match"):
            findings(self.data, self.required, "image-b")

    def test_reject_unpinned_unreviewed_or_additional_images(self):
        ref = "cgr.dev/chainguard/nginx@sha256:" + "a" * 64
        manifest = f"containers:\n  - image: {ref}\n"
        self.assertEqual(runtime_reference(manifest, "nginx"), ref)
        for candidate in (
            "kind: Service", "image: cgr.dev/chainguard/nginx:latest",
            manifest.replace("cgr.dev", "example.net"),
            manifest + "---\ninitContainers:\n  - image: new\n",
        ):
            with self.assertRaises(ValueError):
                runtime_reference(candidate, "nginx")

    def test_distribution_must_cover_all_charts_and_both_python_consumers(self):
        with tempfile.TemporaryDirectory() as temp:
            stage = Path(temp)
            charts = {key: {"archive": key + ".tgz"} for key in [*RENDERS, "hybridteam-retrieval"]}
            for item in charts.values():
                (stage / item["archive"]).touch()
            (stage / "COMPATIBILITY.json").write_text(json.dumps({"kind": "distribution", "charts": charts}))
            ref = "image: cgr.dev/chainguard/python@sha256:" + "a" * 64
            with (
                patch("chart_images.subprocess.check_output", side_effect=[ref, ref[:-1] + "b"]),
                self.assertRaisesRegex(ValueError, "no longer share"),
            ):
                collect(stage)
            (stage / "unlisted.tgz").touch()
            with self.assertRaisesRegex(ValueError, "archives differ"):
                collect(stage)
