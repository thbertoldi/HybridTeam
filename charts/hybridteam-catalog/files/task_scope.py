"""Literal, bounded applicability rules shared by engineering intake and planning."""

import re
from functools import cached_property


def words(text):
    # Padding makes literal phrase searches respect word boundaries, including identifiers.
    return " " + " ".join(re.findall(r"[^\W_]+", text.casefold())) + " "


def _terms(value):
    """A short comma-separated list of words or phrases, never a catalog-supplied pattern."""
    if not isinstance(value, str) or len(value) > 512:
        return []
    parts = [part.strip() for part in value.split(",")]
    if len(parts) > 20 or any(not re.fullmatch(r"[^\W_]+(?:[ _-][^\W_]+){0,4}", part) for part in parts):
        return []
    return [words(part) for part in parts]


_BREAK = re.compile(
    r"[.!?;\n]|\b(?:but|mas|porém)\b"
    r"|\b(?:and|e)\s+(?=(?:do\s+not|don['’]t|not|never|avoid|não|nao|nunca|evite)\b)", re.I)
_PART = re.compile(r"[:,]|(?=\b(?:without|except|sem|exceto)\b)", re.I)
_NEGATION = re.compile(
    r"\b(?:not|never|cannot|without|avoid|exclude|except|não|nao|nunca|sem|evite|evitar|exceto)\b|n['’]t\b", re.I)
# In Portuguese, “no” can mean “in the”, as in “no guia de migração”.
_PORTUGUESE = re.compile(r"\b(?:o|os|de|da|das|dos|uma|um|para|com|em)\b|[ãõç]", re.I)


def _partition(text):
    """Keep literal phrases inside one clause. Only an assertion can establish scope."""
    positive, negative = [], []
    for sentence in _BREAK.split(text):
        pending = False
        for part in _PART.split(sentence):
            if not part.strip():
                continue
            marker = _NEGATION.search(part)
            if not marker:
                marker = re.search(r"\bno\b", part, re.I)
                if marker and _PORTUGUESE.search(part):
                    marker = None
            # Keep “Do not, under any circumstances, ...” together across commas.
            if marker and not part[marker.end():].strip():
                pending = True
            (negative if pending or marker else positive).append(words(part))
    # words() pads both ends, so a phrase cannot straddle two clauses.
    return "".join(positive), "".join(negative)


def _valid(anchors, vetoes):
    return bool(len(set(anchors)) >= 2 and len(set(" ".join(anchors).split())) >= 3 and vetoes)


def valid_terms(required, excluded):
    return _valid(_terms(required), _terms(excluded))


def adaptation_fit(baseline, selected):
    """Compare name and version pairs with the agent already excluded."""
    before, after = set(baseline.items()), set(selected.items())
    return {
        "changes": len(before.symmetric_difference(after)),
        "total": len(before.union(after)),
        "replaced": sorted(name for name in baseline.keys() & selected.keys()
                           if baseline[name] != selected[name]),
    }


class TaskScope:
    def __init__(self, brief, materials):
        self.outcome = words(brief.get("outcome", ""))
        self.exclusions = (self.outcome + words(brief.get("context", ""))
                           + words(brief.get("constraints", "")) + words(materials))
        self.brief = brief
        self.materials = materials
        self.matches = {}

    @cached_property
    def assertions(self):
        outcome, denied_outcome = _partition(self.brief.get("outcome", ""))
        context, denied_context = _partition(self.brief.get("context", ""))
        return outcome, outcome + context, denied_outcome + denied_context

    @cached_property
    def prohibitions(self):
        # Supporting text can veto an action but never establish one.
        return self.assertions[2] + _partition(self.brief.get("constraints", ""))[1] + _partition(self.materials)[1]

    def applies(self, settings, *, generic=False):
        # A skill without a scope is a general fallback. A Case must opt in.
        explicit = "scopeRequiredTerms" in settings or "scopeExcludedTerms" in settings
        intake = any(k in settings for k in ("intakeRequiredTerms", "intakeExcludedTerms",
                                              "intakeActionPhrases", "intakeOutcomeExclusions"))
        if not explicit and not intake:
            return generic
        key = tuple(settings.get(k) for k in (
            "scopeRequiredTerms", "scopeExcludedTerms", "intakeRequiredTerms", "intakeExcludedTerms",
            "intakeActionPhrases", "intakeOutcomeExclusions"))
        if key not in self.matches:
            self.matches[key] = self._match(settings, explicit, intake)
        return self.matches[key]

    def _match(self, settings, explicit, intake):
        outcome, facts, _ = self.assertions
        for prefix, enabled in (("scope", explicit), ("intake", intake)):
            if not enabled:
                continue
            anchors = _terms(settings.get(prefix + "RequiredTerms"))
            vetoes = _terms(settings.get(prefix + "ExcludedTerms"))
            if not _valid(anchors, vetoes):
                return False
            if (anchors[0] not in outcome or not all(term in facts for term in anchors[1:])
                    or any(term in self.exclusions for term in vetoes)):
                return False
        if "intakeOutcomeExclusions" in settings:
            vetoes = _terms(settings["intakeOutcomeExclusions"])
            if not vetoes or any(term in self.outcome for term in vetoes):
                return False
        if "intakeActionPhrases" not in settings:
            return True
        phrases = _terms(settings["intakeActionPhrases"])
        return (bool(phrases) and all(len(phrase.split()) >= 2 for phrase in phrases)
                and any(phrase in facts for phrase in phrases)
                and not any(phrase in self.prohibitions for phrase in phrases))
