"""Optional, revision-scoped acceptance checks for engineering briefs.

Case settings opt in with intakeRequiredTerms and intakeExcludedTerms. The first
required phrase belongs in the outcome. Others may also come from context.
Optional intakeActionPhrases bind an action to its object in a single clause.
intakeOutcomeExclusions veto competing subjects in the requested outcome.
Only intakeQuestion, intakeReason and intakeAcceptance are public lesson text.
"""

import re

from adaptation import guard_current
from planner import digest, filled


def intake_guard_current(policy, binding):
    """Verify that the live Case guard also covers project entries and status writes."""
    if not guard_current(policy, binding):
        return False
    spec = policy["spec"]
    match = spec.get("matchConstraints", {})
    filters = ("namespaceSelector", "objectSelector", "excludeResourceRules")
    if (not spec.get("validations") or any(match.get(key) for key in filters)
            or any(c.get("expression") != "object.spec.category == 'Case'" for c in spec.get("matchConditions", []))):
        return False
    return any(not rule.get("resourceNames") and rule.get("scope", "*") in ("Namespaced", "*")
               and "UPDATE" in rule.get("operations", []) and "hybridteam.local" in rule.get("apiGroups", [])
               and set(rule.get("apiVersions", [])) & {"*", "v1alpha1"}
               and set(rule.get("resources", [])) >= {"catalogentries", "catalogentries/status"}
               for rule in match.get("resourceRules", []))


def _words(text):
    # Padding makes literal phrase searches respect word boundaries, including identifiers.
    return " " + " ".join(re.findall(r"[^\W_]+", text.casefold())) + " "


def _terms(value):
    """A short comma-separated list of words or phrases, never a catalog-supplied pattern."""
    if not filled(value) or len(value) > 512:
        return []
    parts = [part.strip() for part in value.split(",")]
    if len(parts) > 20 or any(not re.fullmatch(r"[^\W_]+(?:[ _-][^\W_]+){0,4}", part) for part in parts):
        return []
    return [_words(part) for part in parts]


def _action_clauses(brief, materials):
    for key, text in (("outcome", brief.get("outcome", "")), ("context", brief.get("context", "")),
                      ("constraints", brief.get("constraints", "")), ("materials", materials)):
        for sentence in re.split(r"[.!?;\n]", text):
            negated = re.search(r"\b(?:no|not|never|cannot|without|avoid|exclude|except)\b|n['’]t\b",
                                sentence, re.IGNORECASE)
            for part in re.split(r"[:,]", sentence):
                if part.strip():
                    yield key in ("outcome", "context"), bool(negated), _words(part)


def _action_matches(settings, outcome, clauses):
    if "intakeOutcomeExclusions" in settings:
        vetoes = _terms(settings["intakeOutcomeExclusions"])
        if not vetoes or any(term in outcome for term in vetoes):
            return False
    if "intakeActionPhrases" not in settings:
        return True
    phrases = _terms(settings["intakeActionPhrases"])
    if not phrases or any(len(phrase.split()) < 2 for phrase in phrases):
        return False
    found = False
    for fact, negated, clause in clauses:
        if any(phrase in clause for phrase in phrases):
            # A prohibition anywhere can veto an action. Materials alone cannot establish it.
            if negated:
                return False
            found = found or fact
    return found


def _plain(text, limit):
    return (filled(text) and len(text) <= limit and text == text.strip() and text.isprintable()
            and not any(mark in text for mark in ("<", ">", "://", "](", "```")))


def _reviewed_case(name, entry, namespace):
    spec, meta, review = entry["spec"], entry.get("metadata", {}), entry.get("status") or {}
    generation, reviewer = meta.get("generation"), review.get("approvedBy")
    if (spec.get("category") != "Case" or spec.get("enabled", True) is not True
            or meta.get("namespace") != namespace or meta.get("name") != name or meta.get("deletionTimestamp")
            or not filled(meta.get("uid")) or type(generation) is not int or generation < 1
            or not _plain(spec.get("version"), 254) or not filled(spec.get("reference"))
            or review.get("decision") != "Approved" or type(review.get("observedGeneration")) is not int
            or review["observedGeneration"] != generation or not filled(reviewer)
            or reviewer != reviewer.strip() or reviewer.startswith("system:")):
        return None
    return {"name": name, "namespace": namespace, "uid": meta["uid"], "generation": generation,
            "version": spec["version"], "approvedBy": reviewer}


def _match(entries, namespace, brief, materials):
    if not namespace:
        return None
    outcome = _words(brief.get("outcome", ""))
    facts = outcome + _words(brief.get("context", ""))
    exclusions = facts + _words(brief.get("constraints", "")) + _words(materials)
    clauses = None
    match = None
    for name, entry in entries.items():
        settings = entry["spec"].get("settings") or {}
        if not isinstance(settings, dict) or "intakeRequiredTerms" not in settings:
            continue
        source = _reviewed_case(name, entry, namespace)
        if not source:
            continue
        required = _terms(settings.get("intakeRequiredTerms"))
        excluded = _terms(settings.get("intakeExcludedTerms"))
        # Anchor the first phrase in the requested outcome. Supporting text can veto a match.
        if (len(set(required)) < 2 or len(set(" ".join(required).split())) < 3 or not excluded
                or required[0] not in outcome or not all(term in facts for term in required[1:])
                or any(term in exclusions for term in excluded)):
            continue
        if clauses is None and "intakeActionPhrases" in settings:
            clauses = list(_action_clauses(brief, materials))
        if not _action_matches(settings, outcome, clauses):
            continue
        question, reason, check = (settings.get(k) for k in ("intakeQuestion", "intakeReason", "intakeAcceptance"))
        if not (_plain(question, 200) and _plain(reason, 300) and _plain(check, 300)):
            continue
        if match:
            return None
        # Only publish these three reviewed fields. Narrative, raw evidence and pins stay in the catalog.
        match = {"case": source, "question": question, "reason": reason, "acceptance": check}
    return match


def _check_digest(text):
    return digest(" ".join(text.split()))


def suggest_case(entries, namespace, brief, materials, proposal):
    baseline = brief.get("acceptance") or proposal
    offer = _match(entries, namespace, brief, materials + "\n" + baseline)
    if (not offer or _words(offer["acceptance"]) in _words(baseline)
            or len(baseline.rstrip()) + 1 + len(offer["acceptance"]) > 3000):
        return None
    offer["baselineDigest"] = _check_digest(baseline)
    return {"id": digest(offer), **offer}


def case_decision(spec, status, entries, namespace):
    """Record an explicit choice without changing the owner's text or the plan."""
    offer, choice = status.get("caseSuggestion"), spec.get("caseDecision")
    if not offer or not choice or choice.get("suggestionId") != offer["id"]:
        return None
    decision = choice.get("decision")
    brief, inputs = spec["brief"], spec["requirements"]
    text = brief["acceptance"].strip()
    if decision == "dismissed":
        return {"suggestionId": offer["id"], "decision": decision, "used": False}
    if decision not in ("accepted", "edited") or not text:
        return None
    lines = text.splitlines()
    exact = lines[-1].strip() == offer["acceptance"]
    if exact != (decision == "accepted"):
        return None
    # Credit only the reviewed text, never a change to an unrelated part of the brief.
    # A paraphrase stays in the brief even when literal retention cannot be demonstrated.
    edited = choice.get("editedCheck")
    retained = exact and edited is None
    owner_text = "\n".join(lines[:-1]) if exact else text
    if decision == "edited" and filled(edited):
        edited = edited.strip()
        check = offer["acceptance"]
        attached = text == edited or text.endswith("\n" + edited)
        if attached and edited.startswith(check) and edited[len(check):len(check) + 1].isspace():
            retained = True
            # Additional instructions in the edit can still make the Case inapplicable.
            owner_text = text[:-len(edited)] + edited[len(check):]
    current = _match(entries, namespace, brief, inputs.get("materials", "") + "\n" + owner_text)
    used = (retained and inputs.get("source") == "brief" and _check_digest(text) != offer["baselineDigest"]
            and current is not None and digest({**current, "baselineDigest": offer["baselineDigest"]}) == offer["id"])
    return {"suggestionId": offer["id"], "decision": decision, "used": used}
