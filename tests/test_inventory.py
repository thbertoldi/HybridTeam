"""Refuse empty inventories and advisories even without an available fix."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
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
