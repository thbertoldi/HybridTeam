"""Bind a confirmed engineering brief to a project executor before showing its proposal."""

import re

from planner import available, digest, evaluate, filled, select

GUARD = "case-reviews.hybridteam.local"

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


def guard_current(policy, binding):
    def current(obj):
        meta = obj.get("metadata", {})
        return (meta.get("name") == GUARD and meta.get("uid") and meta.get("resourceVersion")
                and meta.get("generation", 0) > 0 and not meta.get("deletionTimestamp"))

    policy_spec, binding_spec = policy.get("spec", {}), binding.get("spec", {})
    return bool(current(policy) and current(binding)
                and policy.get("status", {}).get("observedGeneration") == policy["metadata"]["generation"]
                and policy_spec.get("failurePolicy") == "Fail" and binding_spec.get("policyName") == GUARD
                and "Deny" in binding_spec.get("validationActions", []) and not binding_spec.get("matchResources"))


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


def matching_cases(entries, profile, required):
    """A reusable baseline names the agent and skill versions from the earlier configuration."""
    found = []
    pool, meta = available(profile, entries), profile["metadata"]
    for entry in entries.values():
        data, case, review = entry["spec"], entry["metadata"], entry.get("status", {})
        pins = data.get("componentVersions", {})
        human = review.get("approvedBy", "")
        if (data.get("category") != "Case" or data.get("enabled") is False or case.get("deletionTimestamp")
                or case.get("namespace") != meta["namespace"] or not case.get("uid") or not case.get("generation")
                or review.get("decision") != "Approved" or review.get("observedGeneration") != case["generation"]
                or not filled(human) or human.startswith("system:") or meta["name"] not in data.get("components", [])
                or pins.get(meta["name"]) != profile["spec"]["version"]):
            continue
        baseline = sorted(n for n in data.get("components", []) if n != meta["name"] and n in pins)
        hints = {n for n in baseline if n in pool and pool[n]["category"] == "Skill"
                 and pins[n] == pool[n]["version"] and required.intersection(pool[n]["capabilities"])}
        if hints:
            found.append((hints, baseline, {"name": case["name"], "version": data["version"], "uid": case["uid"],
                         "generation": case["generation"], "approvedBy": human, "reference": data["reference"],
                         "componentVersions": {n: pins[n] for n in sorted([meta["name"], *baseline])}}))
    return found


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
    forced = sorted(set(inputs.get("requiredSkills", [])))
    preferred = inputs.get("preferredAgent", "")
    eligible = [p for p in profiles(entries) if not preferred or p["metadata"]["name"] == preferred]
    candidates = []
    for p in eligible:
        cases = matching_cases(entries, p, needs) if memory == "enabled" else []
        for hints, baseline, case in [*cases, (set(), [], None)]:
            for rank, plan in evaluate(p, entries, inputs, needs, needs, None, forced, hints):
                selected = {c["name"] for c in plan["components"]}
                kept = sorted(selected.intersection(hints))
                if case and not kept:
                    continue
                retained = {c["name"] for c in plan["components"] if case and c["name"] in baseline
                            and c["version"] == case["componentVersions"][c["name"]]}
                plan["adaptation"] = {
                    "basis": "Approved Case" if case else "Project catalog", "case": case, "memory": memory,
                    "retained": sorted(retained), "added": sorted(selected - retained),
                    "omitted": sorted(set(baseline) - retained), "requestedSkills": forced,
                }
                # Sufficiency and least privilege take precedence over matching history.
                order = (*rank[:3], -len(kept), *rank[3:], case["name"] if case else "")
                candidates.append((order, plan))
    result = {"agent": "", "components": [], "gaps": []}
    if not gaps and candidates:
        result = select(candidates, "brief", False, verify_binding)
    elif not eligible:
        gaps.append("No enabled project executor matches the selected profile and delivery mode.")
    result["gaps"].extend(gaps)
    ready = not result["gaps"]
    summary = ("The proposed executor will return the deliverable in this task using the confirmed brief and supplied materials."
               if ready else "Resolve the missing inputs or capabilities and rebuild the proposal.")
    plan = {**result, "ready": ready, "summary": summary, "source": "brief", "requiredCapabilities": sorted(needs)}
    plan["fingerprint"] = digest({"plan": plan, "brief": brief, "requirements": inputs})
    return plan
