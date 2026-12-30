"""Keep one ranking for a plan reached by different approved skill preferences."""

import sys
import unittest
from copy import deepcopy
from pathlib import Path

if Path(__file__).name != "check.py":
    sys.path.insert(
        0, str(Path(__file__).resolve().parents[2] / "charts/hybridteam-catalog/files")
    )

from adaptation import adapted_candidates
import adaptation
from planner import CHOICE_REQUIRED, digest
from task_scope import adaptation_fit
from itertools import product


def reference(name, names, strong=True):
    versions = dict.fromkeys(["engineer", *names], "1")
    return {
        "metadata": {"uid": name, "name": name, "generation": 1},
        "status": {"approvedBy": "reviewer"},
        "spec": {
            "version": "1",
            "components": list(versions),
            "componentVersions": versions,
            "settings": {"componentRevisionDigest": "revision"} if strong else {},
            "reference": name,
        },
    }


def inputs(strong=True):
    names = ("code", "docs", "model", "runtime", "interface")
    plan = {
        "agent": "engineer",
        "components": [
            {
                "name": name,
                "version": "1",
                "category": "Skill",
                "capabilities": [],
                "settings": {"instructions": name},
            }
            for name in names
        ],
        "gaps": [],
    }
    far, close = (
        reference("two-skills", names[:2], strong),
        reference("one-skill", names[1:]),
    )
    return {
        (0, 5, 0, 0, -2, 0, "engineer", names): (plan, [far]),
        (0, 5, 0, 0, -1, 0, "engineer", names): (deepcopy(plan), [close]),
        (0, 5, 0, 0, 0, 0, "engineer", names): (deepcopy(plan), [None]),
    }


class SameComposition(unittest.TestCase):
    def test_c1_distance_uses_all_cases_of_a_configuration(self):
        ranked = inputs()
        saved = deepcopy(ranked)
        proposals = list(adapted_candidates(ranked, [], "enabled"))
        self.assertEqual(ranked, saved)
        self.assertEqual(
            [p["adaptation"]["case"]["name"] for p in proposals[:2]],
            ["one-skill", "two-skills"],
        )
        self.assertEqual(
            [p["adaptation"]["fit"]["alternatives"] for p in proposals[:2]], [1, 1]
        )
        self.assertEqual(len(proposals), 3)
        self.assertIsNone(proposals[-1]["adaptation"]["case"])

    def test_c2_strength_across_groups_and_separate_plan(self):
        ranked = inputs(False)
        top = min(ranked)
        plan, cases = ranked[top]
        cases[0]["spec"]["components"] += ["model", "runtime", "interface"]
        cases[0]["spec"]["componentVersions"].update(
            dict.fromkeys(["model", "runtime", "interface"], "1")
        )
        other = {**plan, "agent": "other"}
        ranked[(0, 5, 0, 0, -1, 0, "other", top[-1])] = (other, [None])
        proposals = list(adapted_candidates(ranked, [], "enabled"))
        self.assertEqual(proposals[0]["adaptation"]["case"]["name"], "one-skill")
        self.assertEqual(proposals[1]["adaptation"]["case"]["name"], "two-skills")
        self.assertEqual(proposals[2]["agent"], "other")
        self.assertEqual(proposals[0]["adaptation"]["fit"]["alternatives"], 1)
        self.assertNotIn("fit", proposals[-1]["adaptation"])


PROFILE = "executor"
STACK = ["model", "harness", "runtime"]
SKILLS = ["review", "write-doc"]
PLAN = STACK + SKILLS


def entry(name, category, capabilities, **settings):
    return {
        "metadata": {
            "name": name,
            "namespace": "project",
            "uid": "uid-" + name,
            "generation": 1,
        },
        "spec": {
            "category": category,
            "version": "1",
            "enabled": True,
            "displayName": name,
            "reference": "fixture://" + name,
            "capabilities": capabilities,
            "settings": settings,
        },
    }


def catalog():
    items = [
        entry(
            "model",
            "Model",
            ["text.generate"],
            model="m",
            provider="p",
            executorBinding="project/m",
        ),
        entry(
            "harness",
            "Harness",
            ["agent.execute"],
            harnessRef="project/h",
            workerPool="project/p",
        ),
        entry(
            "runtime",
            "Runtime",
            ["execution.isolate"],
            sandboxClass="s",
            workerImage="w",
            workerPool="project/p",
        ),
        entry("review", "Skill", ["code.review"], instructions="Explain API changes."),
        entry(
            "write-doc",
            "Skill",
            ["docs.write"],
            instructions="Draft the documentation.",
        ),
        entry(
            "grant",
            "Permission",
            ["destination.write"],
            subject="worker",
            namespace="project",
            resource="configmaps",
            resourceName="fixture",
            verb="update",
        ),
    ]
    refs = [item["metadata"]["name"] for item in items]
    profile = entry(
        PROFILE,
        "Agent",
        ["code.review", "docs.write"],
        role="Executor",
        namespace="project",
        briefAgent="project/a",
        briefTemplate="project/t",
    )
    profile["spec"].update(components=refs, componentVersions=dict.fromkeys(refs, "1"))
    return {item["metadata"]["name"]: item for item in [*items, profile]}


def add_case(entries, name, components, strong=True):
    case = entry(
        name,
        "Case",
        [],
        scopeRequiredTerms="API contract, review",
        scopeExcludedTerms="layout",
    )
    names = [PROFILE, *components]
    spec = case["spec"]
    versions = {n: entries[n]["spec"]["version"] for n in names}
    spec.update(components=names, componentVersions=versions)
    if strong:
        revisions = {
            n: [
                versions[n],
                entries[n]["metadata"]["uid"],
                entries[n]["metadata"]["generation"],
            ]
            for n in names
        }
        spec["settings"]["componentRevisionDigest"] = digest(revisions)
    case["status"] = {
        "decision": "Approved",
        "approvedBy": "fixture-reviewer",
        "observedGeneration": 1,
    }
    entries[name] = case
    return case


def plan(entries, verify=None, memory="enabled"):
    brief = {
        "outcome": "Review the API contract.",
        "context": "Draft documentation for list().",
        "constraints": "Use supplied text.",
        "acceptance": "Explain empty pages.",
    }
    spec = {
        "brief": brief,
        "requirements": {"source": "brief", "materials": "list() returns []"},
    }
    fit = {"capabilities": ["code.review", "docs.write"], "gaps": []}
    return adaptation.engineering_plan(spec, fit, entries, verify, memory)


class PlannerDistance(unittest.TestCase):
    def setUp(self):
        self.entries = catalog()

    def check_winner(self, expected, changes, total, alternatives):
        before = deepcopy(self.entries)
        actual = plan(self.entries)
        self.assertEqual(self.entries, before)
        self.assertTrue(actual["ready"], actual["gaps"])
        self.assertEqual([c["name"] for c in actual["components"]], PLAN)
        selected = actual["adaptation"]
        self.assertEqual(
            (selected["case"]["name"], selected["fit"]),
            (
                expected,
                {
                    "changes": changes,
                    "total": total,
                    "replaced": [],
                    "alternatives": alternatives,
                },
            ),
        )
        self.assertEqual(actual, plan(dict(reversed(self.entries.items()))))
        return actual

    def test_c1_same_plan_different_number_of_hints(self):
        add_case(self.entries, "a-far", SKILLS)
        add_case(self.entries, "z-near", PLAN[:-1])
        self.check_winner("z-near", 1, 5, 1)

    def test_c1_alternatives_even_if_current_winner_is_correct(self):
        add_case(self.entries, "a-exact", PLAN)
        add_case(self.entries, "z-near", PLAN[:-1])
        self.check_winner("a-exact", 0, 5, 1)

    def test_c1_fraction_and_name_as_in_receipt(self):
        base = {
            "agent": PROFILE,
            "components": [{"name": n, "version": "1"} for n in ["x", "y"]],
            "gaps": [],
        }
        entries = {n: entry(n, "Skill", []) for n in [PROFILE, "x", "y", "z", "w"]}
        cases = [
            add_case(entries, n, list(keys), False)
            for n, keys in [("a", "x"), ("c", "xyz"), ("b", "xyw")]
        ]
        ranked = {(0, 2, PROFILE, ("x", "y")): (base, cases)}
        before = deepcopy(ranked)
        results = list(adaptation.adapted_candidates(ranked, [], "enabled"))
        self.assertEqual(ranked, before)
        values = [
            (p["adaptation"]["case"]["name"], p["adaptation"]["fit"]) for p in results
        ]
        self.assertEqual(
            values,
            [
                (name, {"changes": 1, "total": den, "replaced": [], "alternatives": 2})
                for name, den in [("b", 3), ("c", 3), ("a", 2)]
            ],
        )

    def test_c1_multiple_replacements_and_empty(self):
        self.assertEqual(
            adaptation_fit(
                {"z": "1", "x": "1", "a": "1"}, {"a": "2", "x": "1", "z": "2"}
            ),
            {"changes": 4, "total": 5, "replaced": ["a", "z"]},
        )
        self.assertEqual(
            adaptation_fit({}, {}), {"changes": 0, "total": 0, "replaced": []}
        )
        for seq in product([None, "1", "2"], repeat=6):
            left, right = [
                {k: v for k, v in zip("zxa", t) if v} for t in [seq[:3], seq[3:]]
            ]
            same = sum(v == right.get(k) for k, v in left.items())
            replaced = sorted(k for k in left if k in right and left[k] != right[k])
            total = len(left) + len(right) - same
            self.assertEqual(
                adaptation_fit(left, right),
                {"total": total, "changes": total - same, "replaced": replaced},
            )

    def test_c2_strong_revision_wins_across_hints(self):
        add_case(self.entries, "a-old", PLAN, False)
        add_case(self.entries, "z-current", PLAN[:-1])
        self.check_winner("z-current", 1, 5, 1)

    def test_c2_grant_is_omitted_and_stale_revision_is_excluded(self):
        old = add_case(self.entries, "a-old", PLAN, False)
        current = add_case(self.entries, "z-current", PLAN + ["grant"])
        result = self.check_winner("z-current", 1, 6, 1)
        self.assertEqual(result["adaptation"]["omitted"], ["grant"])
        self.assertEqual(result["destinationAccess"], {})
        self.assertEqual(
            result["deliveryContract"]["allowedOperations"],
            ["Use the supplied information", "Return an artifact in this task"],
        )
        self.assertNotIn("fit", plan(self.entries, memory="disabled")["adaptation"])
        self.entries["grant"]["metadata"]["generation"] += 1
        self.check_winner("a-old", 0, 5, 0)
        old["status"]["decision"] = "Rejected"
        self.assertNotIn("fit", plan(self.entries)["adaptation"])
        self.assertEqual(current["status"]["decision"], "Approved")

    def test_c2_binding_fallback_preserves_candidate_and_catalog(self):
        add_case(self.entries, "a-old", PLAN, False)
        add_case(self.entries, "z-current", PLAN[:-1])
        attempts = []

        def verify(candidate):
            info = candidate["adaptation"]
            attempts.append(
                (
                    (info.get("case") or {}).get("name"),
                    info.get("fit", {}).get("alternatives"),
                )
            )
            self.assertEqual(candidate["gaps"], [])
            self.assertEqual([c["name"] for c in candidate["components"]], PLAN)
            if info["case"]:
                raise ValueError("Binding rejected for fixture.")
            return {"ok": True}

        result = plan(self.entries, verify)
        self.assertTrue(result["ready"])
        self.assertNotIn("fit", result["adaptation"])
        self.assertEqual(attempts, [("z-current", 1), ("a-old", 1), (None, None)])

    def test_c2_distinct_instructions_require_owner_choice(self):
        self.entries["other"] = entry(
            "other", "Skill", ["code.review"], instructions="Check response codes."
        )
        agent = self.entries[PROFILE]["spec"]
        agent["components"].append("other")
        agent["componentVersions"]["other"] = "1"
        add_case(self.entries, "one", PLAN)
        add_case(self.entries, "two", ["other", "write-doc"], False)
        result = plan(self.entries)
        self.assertFalse(result["ready"])
        self.assertIn(CHOICE_REQUIRED, result["gaps"])
