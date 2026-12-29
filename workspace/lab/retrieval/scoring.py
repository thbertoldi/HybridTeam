"""A query may have zero, one or two acceptable revisions. Search never selects an agent."""

import csv
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).parent
ARMS = ("current", "text", "vector", "hybrid")
CHALLENGE_ARMS = (*ARMS, "fallback", "rerank")


class Query(NamedTuple):
    split: str
    group: str
    expected: frozenset[str]
    text: str


def read_table(name):
    with (HERE / name).open(encoding="utf-8") as source:
        return list(csv.DictReader(source, delimiter="\t"))


def fixtures():
    library = read_table("library.tsv")
    names = {item["name"] for item in library}
    requests = []
    for row in read_table("queries.tsv"):
        relevant = frozenset(row["expected"].split(",")) - {"-"}
        if not relevant <= names or len(relevant) > 2:
            raise ValueError("Unexpected relevance label")
        requests.append(Query(row["split"], row["group"], relevant, row["request"]))
    if len({row.text for row in requests}) != len(requests) or len(names) != len(
        library
    ):
        raise ValueError("Duplicate request or identifier")
    partitions = {
        name: set().union(*(r.expected for r in requests if r.split == name))
        for name in ("calibration", "evaluation", "regression")
    }
    if set(partitions) != {r.split for r in requests} or not all(partitions.values()):
        raise ValueError(
            "Expected labeled calibration, evaluation and regression splits"
        )
    if sum(map(len, partitions.values())) != len(set.union(*partitions.values())):
        raise ValueError(
            "Separate the target topics for calibration, evaluation and regression"
        )
    return library, requests


def challenge(library, requests):
    """Keep new requests and target revisions separate from all historical labels."""
    additions = read_table("additions.tsv")
    names = {item["name"] for item in additions}
    if len(names) != len(additions) or names.intersection(r["name"] for r in library):
        raise ValueError("Challenge revisions must be new and distinct")
    rows = read_table("challenge.tsv")
    seen = {q.text.casefold() for q in requests}
    sizes = {"direct": 1, "paraphrase": 1, "pair": 2, "exception": 0, "unrelated": 0}
    for row in rows:
        labels = [] if row["expected"] == "-" else row["expected"].split(",")
        key = row["request"].strip().casefold()
        if (
            not key
            or key in seen
            or row["language"] not in ("en", "pt")
            or not set(labels) <= names
            or len(labels) != len(set(labels))
            or len(labels) != sizes.get(row["kind"])
        ):
            raise ValueError("Repeated request or invalid challenge target")
        seen.add(key)
        row["expected"] = sorted(labels)
    return additions, rows


def metrics(pairs):
    pairs = list(pairs)
    relevant = offered = hits = first = unwanted = positives = wrong = 0
    for expected, ranked in pairs:
        if len(ranked) != len(set(ranked)) or len(ranked) > 2:
            raise ValueError("Each arm may suggest at most two distinct references")
        relevant += len(expected)
        offered += len(ranked)
        hits += len(expected.intersection(ranked))
        positives += int(bool(expected))
        first += int(bool(ranked) and ranked[0] in expected)
        unwanted += int(not expected and bool(ranked))
        wrong += int(bool(set(ranked).difference(expected)))
    return {
        "queries": len(pairs),
        "relevant": relevant,
        "offered": offered,
        "hits": hits,
        "positive": positives,
        "correctFirst": first,
        "unwantedOnNegative": unwanted,
        "queriesWithWrongOffer": wrong,
        "precision": hits / offered if offered else None,
        "recall": hits / relevant if relevant else None,
        "f1": 2 * hits / (relevant + offered) if relevant + offered else None,
    }


def accepted(candidates, gate):
    return [name for name, score in candidates if score >= gate]


def calibrate(pairs):
    """Only calibration relevance is visible. Break equal F1 by precision and then a stricter cutoff."""
    pairs = list(pairs)
    thresholds = {s for _, rows in pairs for _, s in rows} | {1.01}

    def objective(cutoff):
        result = metrics(
            (expected, accepted(rows, cutoff)[:2]) for expected, rows in pairs
        )
        return result["f1"] or 0, result["precision"] or 0, cutoff

    return max(thresholds, key=objective)


def fuse(lexical, semantic):
    """Reciprocal rank fusion of the independently gated lists. Break ties by digest."""
    scores = {}
    for items in (lexical, semantic):
        for position, name in enumerate(items, 1):
            scores[name] = scores.get(name, 0) + 1 / (60 + position)
    return sorted(scores, key=lambda name: (-scores[name], name))


def rerank(fused, vector_candidates):
    """Order the same union by raw cosine score, preserving fusion order for ties and absences."""
    scores = dict(vector_candidates)
    return sorted(fused, key=lambda key: -scores.get(key, -2.0))
