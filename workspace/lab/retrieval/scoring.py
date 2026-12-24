"""A query may have zero, one or two acceptable revisions. Search never selects an agent."""

import csv
from pathlib import Path
from typing import NamedTuple

HERE = Path(__file__).parent
ARMS = ("current", "text", "vector", "hybrid")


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
