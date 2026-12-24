"""Explainable intake suggestions over the current, authorized local reference set."""

import json
import re
from collections.abc import Iterable, Iterator

# A project name or an action like "test" cannot establish applicability by itself.
COMMON_WORDS = """
    about add after again against also and any are before being between both can change check code
    confirm could create data deliver does each edit ensure example existing file find first fix for
    from function have help how hybridteam implement include into issue just keep make need new one
    only original our please project regression report review run should show studio support task
    test that the then these this through update use user using validate verify want what when where
    which will with would write your
    """
COMMON = frozenset(COMMON_WORDS.split())
NEGATED = re.compile(
    r"\b(?:avoid|exclude|except|ignore|never|not|skip|without|don['’]t)\b"
)
FILE = re.compile(r"(?<![\w.-])[\w-]+\.[a-z][a-z0-9]{0,9}(?![\w-])")


def terms(text: str) -> dict[str, str]:
    tokens = {}
    for word in re.findall(r"[^\W_]+", text.casefold()):
        if len(word) < 3 or word.isdigit():
            continue
        key = (
            word[:-1]
            if len(word) > 3
            and word.endswith("s")
            and not word.endswith(("ss", "us", "is"))
            else word
        )
        if key not in COMMON:
            tokens[key] = word
    return tokens


def rank(text: str, rows: Iterable) -> Iterator[tuple[str, list[str]]]:
    """Return candidate digests only. The caller must verify each revision before use."""
    query = text.casefold()
    if NEGATED.search(query):
        return
    requested = set(terms(query))
    files = set(FILE.findall(query))
    ranked = []
    for entry in rows:
        doc = json.loads(entry["doc"])
        scope = (doc["title"] + " " + doc["applies"]).casefold()
        topics = terms(scope)
        matches = sorted(requested.intersection(topics))
        paths = sorted(files.intersection(FILE.findall(scope)))
        if not paths and len(matches) < 2:
            continue
        # Keep a manual choice available, but avoid recommending work specifically outside the scope.
        exclusions = set(terms(doc["exception"])).difference(topics)
        if requested.intersection(exclusions):
            continue
        reason = paths or [topics[t] for t in matches[:4]]
        ranked.append(
            (not paths, -len(matches), doc["title"].casefold(), entry["digest"], reason)
        )
    for _, _, _, digest, reason in sorted(ranked):
        yield digest, reason
