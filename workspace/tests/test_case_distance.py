"""Exercise the catalog planner in both the controller tree and the isolated Studio check."""

import sys
import unittest
from pathlib import Path

if Path(__file__).name != "check.py":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "charts/hybridteam-catalog/files"))

import adaptation
import task_scope


def case(name, pins, strong=True):
    versions = {"executor": "1", **pins}
    return {
        "metadata": {"uid": name, "name": name, "generation": 1},
        "status": {"approvedBy": "test-reviewer"},
        "spec": {"version": "1", "components": list(versions), "componentVersions": versions,
                 "settings": {"componentRevisionDigest": "sample"} if strong else {}, "reference": name},
    }


def choices(*cases):
    plan = {"agent": "executor", "components": [{"name": "read", "version": "1"},
                                                {"name": "test", "version": "2"}], "gaps": []}
    return list(adaptation.adapted_candidates({(0, 1, "executor", ()): (plan, cases)}, [], "enabled"))


class AdaptationDistance(unittest.TestCase):
    def test_c1_rank_and_explain(self):
        cases = [case("alpha", {"read": "1", "write": "1"}), case("zeta", {"read": "1"}),
                 case("beta", {"read": "1"})]
        proposals = choices(*cases)
        self.assertEqual([p["adaptation"]["case"]["name"] for p in proposals], ["beta", "zeta", "alpha"])
        first = proposals[0]["adaptation"]
        self.assertEqual(first["fit"], {"changes": 1, "total": 2, "replaced": [], "alternatives": 2})
        self.assertEqual(first["retained"], ["read"])
        self.assertEqual(first["added"], ["test"])
        self.assertEqual(proposals[-1]["adaptation"]["omitted"], ["write"])
        self.assertEqual([c["metadata"]["name"] for c in cases], ["alpha", "zeta", "beta"])

    def test_c1_compare_fractions_before_names_or_raw_counts(self):
        # Both require one edit. Adding an extra pair to the baseline gives 1/3 rather than 1/2.
        proposals = choices(case("alpha", {"read": "1"}), case("zeta", {"read": "1", "test": "2", "extra": "1"}))
        self.assertEqual([p["adaptation"]["case"]["name"] for p in proposals], ["zeta", "alpha"])
        self.assertEqual([p["adaptation"]["fit"]["total"] for p in proposals], [3, 2])

    def test_c2_version_pins_and_empty_baseline(self):
        self.assertTrue(hasattr(task_scope, "adaptation_fit"))
        self.assertEqual(task_scope.adaptation_fit({"read": "1", "test": "1"}, {"read": "1", "test": "2"}),
                         {"changes": 2, "total": 3, "replaced": ["test"]})
        self.assertEqual(task_scope.adaptation_fit({}, {}), {"changes": 0, "total": 0, "replaced": []})
        self.assertEqual(task_scope.adaptation_fit({"z": "1", "x": "1", "a": "1"}, {"z": "2", "x": "1", "a": "2"}),
                         {"changes": 4, "total": 5, "replaced": ["a", "z"]})
        change = choices(case("v1", {"read": "1", "test": "1"}))[0]["adaptation"]
        self.assertEqual(change["fit"], {"changes": 2, "total": 3, "replaced": ["test"], "alternatives": 0})
        self.assertEqual(change["added"], change["omitted"])
        self.assertEqual(change["added"], ["test"])

    def test_c3_revision_precedes_proximity_and_no_permissions_transfer(self):
        old = case("alpha", {"read": "1", "test": "2"}, False)
        current = case("omega", {"read": "1", "write": "2"})
        winner = choices(old, current)[0]
        self.assertEqual(winner["adaptation"]["case"]["name"], "omega")
        self.assertEqual(winner["adaptation"]["fit"]["changes"], 2)
        self.assertEqual(winner["adaptation"]["fit"]["total"], 3)
        self.assertEqual([c["name"] for c in winner["components"]], ["read", "test"])
        self.assertNotIn("fit", choices(None)[0]["adaptation"])
