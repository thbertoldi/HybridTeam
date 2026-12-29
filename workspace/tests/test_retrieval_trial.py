"""Guard the labeled trial without adding database or ML dependencies to Studio."""

import hashlib
import unittest
from collections import Counter
from itertools import product

from lab.retrieval.scoring import (
    HERE,
    accepted,
    calibrate,
    challenge,
    fixtures,
    fuse,
    metrics,
    rerank,
)


class RetrievalTest(unittest.TestCase):
    def test_frozen_inputs(self):
        for name, expected in (
            (
                "library.tsv",
                "0880ec664d76ee367ae068dd33dd9ca255a69cf628cb7a92b2ba43dafe5640c7",
            ),
            (
                "queries.tsv",
                "af1f34450d2bddf03c83792e61e19b03a5e2d97f4272f9f2fdf15046e6193d10",
            ),
            (
                "additions.tsv",
                "90b0ec6d8e4eda6faa4108ce844615e75ab133a551164afe29842363d6250a45",
            ),
            (
                "challenge.tsv",
                "5041c455483a8394a726194be0d007d929f8b520579ed8eaca73ebf20270478d",
            ),
        ):
            self.assertEqual(
                hashlib.sha256((HERE / name).read_bytes()).hexdigest(), expected
            )
        corpus, requests = fixtures()
        self.assertEqual(len(corpus), 26)
        self.assertEqual(
            Counter(q.split for q in requests),
            {"calibration": 24, "evaluation": 63, "regression": 5},
        )
        held_out = [q for q in requests if q.split == "evaluation"]
        self.assertEqual(sum(len(q.expected) for q in held_out), 51)
        self.assertEqual(sum(not q.expected for q in held_out), 16)

    def test_bilingual_challenge_uses_fresh_targets_and_balanced_controls(self):
        corpus, requests = fixtures()
        additions, rows = challenge(corpus, requests)
        self.assertEqual(len(additions), 8)
        names = {item["name"] for item in additions}
        self.assertTrue(names.isdisjoint(item["name"] for item in corpus))
        self.assertTrue(
            {q.text for q in requests}.isdisjoint(r["request"] for r in rows)
        )
        self.assertEqual(
            Counter((r["language"], r["family"], r["kind"]) for r in rows),
            Counter(
                product(
                    ("en", "pt"),
                    (
                        "api-review",
                        "test-proposal",
                        "migration-guide",
                        "architecture-decision",
                    ),
                    ("direct", "paraphrase", "pair", "exception", "unrelated"),
                )
            ),
        )
        self.assertEqual(sum(not r["expected"] for r in rows), 16)
        for language in ("pt", "en"):
            targets = Counter(
                name
                for r in rows
                if r["language"] == language
                for name in r["expected"]
            )
            self.assertEqual(targets, {name: 2 for name in names})

    def test_cosine_reranking_keeps_the_union_and_preserves_ties(self):
        fused = ["x", "a", "p", "b", "q"]
        vectors = [("outside", 0.97), ("b", 0.88), ("a", 0.81), ("x", 0.81)]
        self.assertEqual(rerank(fused, vectors), ["b", "x", "a", "p", "q"])
        self.assertEqual(rerank(fused, []), fused)
        self.assertEqual(rerank([], vectors), [])

    def test_measures_pairs_and_first_choice_separately(self):
        seen = metrics(
            [
                ({"a", "b"}, ["b", "a"]),
                ({"c"}, ["a", "c"]),
                ({"d"}, []),
                (set(), ["d"]),
                (set(), []),
            ]
        )
        self.assertEqual(seen["hits"], 3)
        self.assertEqual(seen["precision"], 3 / 5)
        self.assertEqual(seen["recall"], 3 / 4)
        self.assertEqual(seen["f1"], 6 / 9)
        self.assertEqual(seen["correctFirst"], 1)
        self.assertEqual(seen["positive"], 3)
        self.assertEqual(seen["queriesWithWrongOffer"], 2)
        self.assertEqual(seen["unwantedOnNegative"], 1)

    def test_empty_sets_and_invalid_suggestions(self):
        empty = metrics([(set(), [])])
        for field in ("precision", "recall", "f1"):
            self.assertIsNone(empty[field])
        self.assertEqual(metrics([({"a"}, [])])["recall"], 0)
        for invalid in (["a", "a"], ["a", "b", "c"]):
            with self.assertRaises(ValueError):
                metrics([({"a"}, invalid)])

    def test_thresholds_are_inclusive_and_prefer_precision_on_a_tie(self):
        rows = [
            ({"a"}, [("a", 0.9)]),
            ({"b"}, [("b", 0.6)]),
            (set(), [("x", 0.7), ("y", 0.7)]),
        ]
        self.assertEqual(calibrate(rows), 0.9)
        self.assertEqual(accepted(rows[0][1], 0.9), ["a"])
        self.assertGreater(calibrate([(set(), [("wrong", 1.0)])]), 1.0)

    def test_fusion_rewards_agreement_and_breaks_ties_by_digest(self):
        first, second = ["b", "z"], ["a", "z"]
        self.assertEqual(fuse(first, second), ["z", "a", "b"])
        self.assertEqual(fuse(first, second), fuse(second, first))
        self.assertEqual(fuse([], first), first)
        self.assertEqual(fuse([], []), [])
