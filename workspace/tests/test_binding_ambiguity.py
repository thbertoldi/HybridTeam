"""Routing a fallback must still respect overlapping instruction choices."""

import unittest
from copy import deepcopy

from test_same_composition import CHOICE_REQUIRED, adapted_candidates, inputs, reference
from planner import select_ordered


class BindingAmbiguity(unittest.TestCase):
    def test_rejected_bindings_preserve_later_instruction_choice(self):
        ranked = inputs()
        top = min(ranked)
        other = deepcopy(ranked[top][0])
        other["agent"] = "other"
        other["components"][0]["settings"]["instructions"] = "Use a different method."
        alternate = reference("alternate", ["code"])
        alternate["spec"]["components"] = ["other", "code"]
        alternate["spec"]["componentVersions"] = {"other": "1", "code": "1"}
        ranked[(0, 5, 0, 0, -1, 0, "other", top[-1])] = (other, [alternate])
        attempts = []

        def bind(candidate):
            attempts.append(candidate["agent"])
            return {"binding": True} if candidate["agent"] == "other" else None

        result = select_ordered(
            adapted_candidates(ranked, [], "enabled"), "brief", False, bind
        )
        self.assertEqual(attempts, ["engineer", "engineer"])
        self.assertIn(CHOICE_REQUIRED, result["gaps"])
        self.assertFalse(result["agent"])
