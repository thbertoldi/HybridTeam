"""Bind a confirmed engineering brief to a project executor before showing its proposal."""

import re
from fractions import Fraction
from itertools import groupby

from component_review import CASE_GUARD as GUARD, guard_current
from composition import explain
from planner import (
    CHOICE_REQUIRED, available, digest, evaluate, filled, select_ordered, skill_instructions, specialist_count,
)
from run_substrate import prompt_for
from task_contract import delivery_contract
from task_scope import TaskScope, adaptation_fit

# An explicitly requested destination mutation needs its own operation and grant,
# even when the model classifies the brief as a written deliverable.
DESTINATION_OPERATION = re.compile(
    r"\b(?:open|create|file|submit|post|publish|merge|close|update|"
    r"abrir|abra|criar|crie|publicar|publique|fechar|feche|atualizar|atualize)\s+"
    r"(?:(?:a|an|the|new|project|jira|github|gitlab|um|uma|o|novo|nova)\s+){0,4}"
    r"(?:pull request|merge request|pr|issue|ticket|comment|comentário)\b", re.I)
INDIRECT_OPERATION = re.compile(
    r"\b(?:not|never|without|avoid|não|sem|evite|how to|how we|steps to|"
    r"instructions to|guide to|example of|como|passos para|instruções para)\b", re.I)
ACTION_PREFIX = re.compile(
    r"(?:^\s*|[, :]\s*then\s+|\b(?:and|then|also|must|shall|please|need to|should|"
    r"e|depois|também|deve|precisa|por favor)\s+)$", re.I)


def requested_destination_operation(brief):
    for field in ("outcome", "acceptance", "constraints"):
        for clause in re.split(r"[.;!?\n]|\b(?:but|however|mas|porém)\b", brief.get(field, ""), flags=re.I):
            for match in DESTINATION_OPERATION.finditer(clause):
                prefix = clause[:match.start()]
                if ACTION_PREFIX.search(prefix) and not INDIRECT_OPERATION.search(prefix):
                    return match.group()
    return ""


def profiles(entries):
    return [entry for entry in entries.values() if entry["spec"].get("category") == "Agent"
            and entry["spec"].get("enabled") and not entry["metadata"].get("deletionTimestamp")
            and entry["spec"].get("settings", {}).get("role") == "Executor"
            and entry["spec"]["settings"].get("briefTemplate")]


def choices(entries):
    skills, agents = {}, {}
    for profile in profiles(entries):
        agents[profile["metadata"]["name"]] = profile["spec"]["displayName"]
        for item in available(profile, entries).values():
            if item["category"] == "Skill":
                skills[item["name"]] = {"label": item["displayName"], "capabilities": item["capabilities"],
                                        "purpose": entries[item["name"]]["spec"].get("description", "")}
    return {"agents": agents, "skills": skills}


def current_revisions(data, profile, pool):
    """Check the complete revision set captured by draft_case, including the executor."""
    settings = data.get("settings", {})
    if "componentRevisionDigest" not in settings:
        return True  # Legacy Cases only recorded versions.
    pins, names = data["componentVersions"], data["components"]
    if len(names) != len(pins) or set(names) != pins.keys():
        return False
    meta = profile["metadata"]
    revisions = {meta["name"]: [profile["spec"]["version"], meta.get("uid"), meta.get("generation")]}
    for name in names:
        if name == meta["name"]:
            continue
        item = pool.get(name)
        if not item or item["version"] != pins[name]:
            return False
        revisions[name] = [item["version"], item["uid"], item["generation"]]
    return digest(revisions) == settings["componentRevisionDigest"]


def matching_cases(entries, profile, required, scope):
    """Group reviewed revisions by the pinned skills they can contribute to this profile."""
    found = {}
    pool, meta = available(profile, entries), profile["metadata"]
    skills = {name: item["version"] for name, item in pool.items()
              if item["category"] == "Skill" and required.intersection(item["capabilities"])}
    for name, entry in entries.items():
        data, case, review = entry["spec"], entry["metadata"], entry.get("status", {})
        pins = data.get("componentVersions", {})
        human = review.get("approvedBy", "")
        if (data.get("category") != "Case" or data.get("enabled", True) is not True or case.get("deletionTimestamp")
                or case.get("name") != name or not filled(data.get("version")) or not filled(data.get("reference"))
                or case.get("namespace") != meta["namespace"] or not case.get("uid") or not case.get("generation")
                or review.get("decision") != "Approved" or review.get("observedGeneration") != case["generation"]
                or not filled(human) or human != human.strip() or human.startswith("system:") or meta["name"] not in data.get("components", [])
                or pins.get(meta["name"]) != profile["spec"]["version"]):
            continue
        hints = frozenset(n for n in data["components"] if n in skills and pins.get(n) == skills[n])
        if hints and scope.applies(data.get("settings", {})) and current_revisions(data, profile, pool):
            found.setdefault(hints, []).append(entry)
    return found


def ordered_choices(ranked):
    """A tie across Case preferences must obey the same rules as a tie inside one profile."""
    for score, keys in groupby(sorted(ranked), key=lambda order: order[:-2]):
        orders = list(keys)
        if not score[0] and len(orders) > 1:
            signatures = {tuple(skill_instructions(ranked[k][0]["components"])) for k in orders}
            if len(signatures) > 1:
                yield None
                return
        yield from orders


def _case_order(comparison):
    entry, _, match_basis, fit = comparison
    if fit is None:
        return ()
    distance = Fraction(fit["changes"], fit["total"] or 1)
    return match_basis == "version-only", distance, entry["metadata"]["name"]


def _merge_case_preferences(ranked):
    """Pool Cases at each composition's best rank without moving catalog entries."""
    best_orders, by_order = {}, {}
    for order in sorted(ranked):
        _, cases = ranked[order]
        if len(order) != 8 or not cases:
            by_order[order] = cases
            continue
        # Omit only the retained skill count. The rank includes the agent and
        # all component names, whose versions are fixed for this planning run.
        # Keep the original position for ambiguity checks even after every Case moves.
        by_order.setdefault(order, [])
        composition = order[:4] + order[5:]
        for entry in cases:
            target = order if entry is None else best_orders.setdefault(composition, order)
            by_order.setdefault(target, []).append(entry)
    return {order: (ranked[order][0], cases) for order, cases in by_order.items()}


def adapted_candidates(ranked, forced, memory):
    """Build revision evidence only for candidates reached during binding verification."""
    ranked = _merge_case_preferences(ranked)
    for order in ordered_choices(ranked):
        if order is None:
            yield {"agent": "", "components": [], "gaps": [CHOICE_REQUIRED]}
            return
        plan, cases = ranked[order]
        selected = {c["name"]: c["version"] for c in plan["components"] if c["name"] != plan["agent"]}
        comparisons = []
        case_count = 0
        for entry in cases:
            baseline, match_basis, fit = {}, None, None
            if entry:
                case_count += 1
                data = entry["spec"]
                pins = data["componentVersions"]
                baseline = {n: pins[n] for n in data["components"] if n != plan["agent"] and n in pins}
                has_digest = "componentRevisionDigest" in data.get("settings", {})
                match_basis = "uid-generation" if has_digest else "version-only"
                fit = adaptation_fit(baseline, selected)
            comparisons.append((entry, baseline, match_basis, fit))

        comparisons.sort(key=_case_order)
        for entry, baseline, match_basis, fit in comparisons:
            retained = {name for name, _ in baseline.items() & selected.items()}
            case = None
            if entry:
                data, meta = entry["spec"], entry["metadata"]
                pins = data["componentVersions"]
                case = {"name": meta["name"], "version": data["version"], "uid": meta["uid"],
                        "generation": meta["generation"], "approvedBy": entry["status"]["approvedBy"],
                        "matchBasis": match_basis,
                        "reference": data["reference"],
                        "componentVersions": {n: pins[n] for n in sorted([plan["agent"], *baseline])}}
            adaptation = {
                "basis": "Approved Case" if case else "Project catalog", "case": case, "memory": memory,
                "retained": sorted(retained), "added": sorted(selected.keys() - retained),
                "omitted": sorted(baseline.keys() - retained), "requestedSkills": forced,
            }
            if fit is not None:
                adaptation["fit"] = {**fit, "alternatives": case_count - 1}
            # A rejected binding adds a gap to that candidate only.
            yield {**plan, "gaps": list(plan["gaps"]), "adaptation": adaptation}


def catalog_comparison(spec, selected, baseline, needs):
    """Compare catalog choices before binding. Never imply a second execution."""
    if not baseline or baseline["gaps"]:
        return {"effect": "unavailable"}
    before = {item["name"] for item in baseline["components"]}
    after = {item["name"] for item in selected["components"]}
    changed = before != after or baseline["agent"] != selected["agent"]

    def prompt(plan):
        candidate = {**plan, "source": "brief", "requiredCapabilities": sorted(needs)}
        return prompt_for(spec, candidate, "")[0]

    return {"effect": "changed" if changed else "unchanged", "agent": baseline["agent"],
            "promptChanged": changed and prompt(selected) != prompt(baseline),
            "added": sorted(after - before), "removed": sorted(before - after)}


def engineering_plan(spec, fit, entries, verify_binding, memory):
    brief, inputs = spec.get("brief", {}), spec.get("requirements", {})
    needs = set(fit.get("capabilities", []))
    gaps = list(fit.get("gaps", []))
    operation = requested_destination_operation(brief)
    if operation and not any("outside the task" in gap for gap in gaps):
        gaps.append(f"This delivery requires access outside the task. The engineering executor "
                    f"needs an operation and destination grant for '{operation}'.")
    if inputs.get("source") != "brief" or any(not filled(brief.get(k)) for k in ("outcome", "context", "constraints", "acceptance")):
        gaps.append("Confirm the deliverable, context, operating constraints and acceptance criteria.")
    if not needs:
        gaps.append("No project skill was matched to the requested deliverable. Revise its scope or register a compatible skill.")
    contract = delivery_contract(brief, inputs, needs, gaps, operation)
    gaps = list(contract["gaps"])
    forced = sorted(set(inputs.get("requiredSkills", [])))
    preferred = inputs.get("preferredAgent", "")
    eligible = [p for p in profiles(entries) if not preferred or p["metadata"]["name"] == preferred]
    scope = TaskScope(brief, inputs.get("materials", "") + "\n" + brief.get("acceptance", ""))
    entries = {name: entry for name, entry in entries.items() if entry["spec"].get("category") != "Skill"
               or scope.applies(entry["spec"].get("settings", {}), generic=True)}
    ranked, baseline = {}, {}
    for p in eligible:
        groups = matching_cases(entries, p, needs, scope) if memory == "enabled" else {}
        groups[frozenset()] = [None]  # Always consider the project catalog on its own.
        for hints, cases in groups.items():
            for rank, plan in evaluate(p, entries, inputs, needs, needs, None, forced, hints):
                scoped = specialist_count(plan["components"])
                if not hints:
                    baseline[(*rank[:3], -scoped, *rank[3:])] = (plan, [])
                kept = hints.intersection(c["name"] for c in plan["components"])
                if hints and not kept:
                    continue
                # Rank includes the profile and component names. Different preferences
                # can yield the same configuration, so compare their Cases together.
                order = (*rank[:3], -scoped, -len(kept), *rank[3:])
                _, tied_cases = ranked.setdefault(order, (plan, []))
                tied_cases.extend(cases)
    result = {"agent": "", "components": [], "gaps": []}
    if not gaps and ranked:
        result = select_ordered(adapted_candidates(ranked, forced, memory), "brief", False, verify_binding)
    elif not eligible:
        gaps.append("No enabled project executor matches the selected profile and delivery mode.")
    result["gaps"].extend(gaps)
    ready = not result["gaps"]
    if ready and result["adaptation"]["case"]:
        first = next(ordered_choices(baseline), None)
        original = baseline[first][0] if first is not None else None
        result["adaptation"]["catalogComparison"] = catalog_comparison(spec, result, original, needs)
    if not ready:
        contract["allowedOperations"] = []
    summary = ("The proposed executor will return the deliverable in this task using the confirmed brief and supplied materials."
               if ready else "Resolve the missing inputs or capabilities and rebuild the proposal.")
    plan = {**result, "ready": ready, "summary": summary, "source": "brief", "requiredCapabilities": sorted(needs),
            "deliveryContract": contract}
    if ready:
        plan["composition"] = explain(plan, inputs)
    plan["fingerprint"] = digest({"plan": plan, "brief": brief, "requirements": inputs})
    return plan
