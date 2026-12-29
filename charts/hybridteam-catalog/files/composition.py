"""Explain single-component removals from a resolved engineering plan."""

from planner import REQUIRED_SETTINGS, matching

BINDINGS = {
    "Model": ("text.generate", "The executor template would lose its model binding."),
    "Harness": ("agent.execute", "The agent would lose the harness bound to its worker pool."),
    "Runtime": ("execution.isolate", "The harness would lose its isolated worker environment."),
}


def explain(plan, requirements):
    """Keep the other pins fixed. A removal never substitutes another catalog entry."""
    if not plan.get("ready") or plan.get("source") != "brief" or requirements.get("source") != "brief":
        raise ValueError("Composition requires a ready engineering brief plan.")

    components = plan["components"]
    requested = set(requirements.get("requiredSkills", ()))
    evidence = plan["agentSettings"].get("evidenceSkill")
    required = set(plan["requiredCapabilities"])
    if evidence:
        required.add("evidence.prepare")

    removals = []
    for item in components:
        name, category = item["name"], item["category"]
        remaining = {other["name"]: other for other in components if other["name"] != name}
        missing, reasons = [], []
        if category in BINDINGS:
            capability, reason = BINDINGS[category]
            if not matching(remaining, category, capability):
                missing.append(capability)
                reasons.append(reason)
        elif category == "Skill":
            missing = sorted(cap for cap in required.intersection(item["capabilities"])
                             if not matching(remaining, "Skill", cap))
            if missing:
                reasons.append("No remaining skill supplies " + ", ".join(missing) + ".")
            if name in requested:
                reasons.append("The owner explicitly requested this skill.")
            if name == evidence:
                reasons.append("The executor profile requires this specific evidence preparation skill.")
        else:
            raise ValueError("The brief executor requires a tool-free composition.")

        removals.append({
            "name": name, "necessary": bool(reasons), "missingCapabilities": missing,
            "requiredSettings": list(REQUIRED_SETTINGS[category]),
            "reasons": reasons or ["The remaining components cover every declared requirement."],
        })

    return {
        "version": "1", "evaluation": "candidate", "estimatedCost": None,
        "costReason": "The plan has no bound prices or projected usage.",
        "removals": removals,
        "redundant": [row["name"] for row in removals if not row["necessary"]],
    }
