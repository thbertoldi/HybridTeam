"""Optional, revision-scoped acceptance checks for engineering briefs.

Case settings opt in with intakeRequiredTerms and intakeExcludedTerms. The first
required phrase belongs in the outcome. Others may also come from context.
Optional intakeActionPhrases bind an action to its object in a single clause.
intakeOutcomeExclusions veto competing subjects in the requested outcome.
Only intakeQuestion, intakeReason and intakeAcceptance are public lesson text.
"""

from component_review import intake_guard_current, plain_case_field as _plain, reviewed_case as _reviewed_case
from planner import digest, filled
from task_scope import TaskScope
from task_scope import words as _words


def _match(entries, namespace, brief, materials):
    if not namespace:
        return None
    scope = TaskScope(brief, materials)
    match = None
    for name, entry in entries.items():
        settings = entry["spec"].get("settings") or {}
        if not isinstance(settings, dict) or "intakeRequiredTerms" not in settings:
            continue
        source = _reviewed_case(name, entry, namespace)
        if not source:
            continue
        if not scope.applies(settings):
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
