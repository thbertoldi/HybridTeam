"""Select a sufficient pinned executor in a project's live catalog."""

import hashlib
import json
from functools import lru_cache
from itertools import combinations, product
from math import comb
from urllib.error import HTTPError, URLError

REASONS = {
    "Model": "Generate the analysis with the model bound to the executor.",
    "Harness": "Run the agent template on its configured worker pool.",
    "Runtime": "Isolate the executor on the harness's worker pool.",
    "KnowledgeSource": "The confirmed task names this project record.",
    "Tool": "Retrieve the named record from its bound destination.",
    "Permission": "Use the connector identity authorized to read the named record.",
}
REQUIRED_SETTINGS = {
    "Model": ("model", "provider", "executorBinding"),
    "Harness": ("harnessRef", "workerPool"),
    "Runtime": ("workerPool", "sandboxClass", "workerImage"),
    "Skill": ("instructions",),
    "KnowledgeSource": ("record", "resource", "key"),
    "Tool": ("operation", "destination", "requiredGrant"),
    "Permission": ("subject", "namespace", "resource", "resourceName", "verb"),
}
SUMMARY = "ci.summarize"
MARKER = "ci.cite-marker"


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def filled(value):
    return isinstance(value, str) and bool(value.strip())


def qualified(value, namespace):
    """Expand a reference local to a namespace and reject cross-namespace bindings."""
    if not filled(value) or not filled(namespace):
        return ""
    if "/" not in value:
        return namespace + "/" + value
    prefix, name = value.split("/", 1)
    return value if prefix == namespace and name and "/" not in name else ""


def available(profile, entries):
    spec = profile["spec"]
    result = {}
    for name in sorted(set(spec.get("components", []))):
        entry = entries.get(name, {})
        data, meta = entry.get("spec", {}), entry.get("metadata", {})
        category, version = data.get("category"), data.get("version")
        if category not in REQUIRED_SETTINGS or not data.get("enabled") or not filled(version):
            continue
        if (spec.get("componentVersions", {}).get(name) != version or not meta.get("uid")
                or not meta.get("generation") or not filled(data.get("reference"))
                or meta.get("namespace") != profile["metadata"].get("namespace")):
            continue
        settings = data.get("settings", {})
        if all(filled(settings.get(k)) for k in REQUIRED_SETTINGS[category]):
            result[name] = {"name": name, "category": category, "version": version,
                            "uid": meta["uid"], "generation": meta["generation"],
                            "displayName": data.get("displayName", name), "reference": data["reference"],
                            "settings": settings, "capabilities": sorted(set(data.get("capabilities", [])))}
    return result


def matching(pool, category, capability):
    return [item for item in pool.values() if item["category"] == category and capability in item["capabilities"]]


def rank_group(group, needed):
    capabilities = {cap for item in group for cap in item["capabilities"]}
    return len(group), len(capabilities - needed), tuple(item["name"] for item in group)


CHOICE_REQUIRED = ("Several skills fit with different instructions. Which skill should this task use? "
                   "Select a required skill or clarify the outcome.")
MAX_SKILL_COMBINATIONS = 20000


class SkillChoiceRequired(ValueError):
    pass


def skill_instructions(components):
    return sorted((tuple(i["capabilities"]), i["settings"]["instructions"].strip())
                  for i in components if i["category"] == "Skill")


def specialist_count(components):
    return sum(i["category"] == "Skill" and "scopeRequiredTerms" in i["settings"] for i in components)


def skill_set(pool, required, forced=(), preferred=(), *, engineering=False):
    fixed = [pool[n] for n in sorted(set(forced)) if n in pool and pool[n]["category"] == "Skill"]
    remaining = required - {c for item in fixed for c in item["capabilities"]}
    if not remaining:
        return fixed
    choices = [v for v in pool.values() if v["category"] == "Skill" and remaining.intersection(v["capabilities"])]

    def score(group):
        scoped = specialist_count(group) if engineering else 0
        return (*rank_group(group, required)[:2], -scoped, -sum(i["name"] in preferred for i in group))

    if not remaining.issubset(c for i in choices for c in i["capabilities"]):
        return []
    budget = MAX_SKILL_COMBINATIONS
    for size in range(1, min(len(choices), len(remaining)) + 1):
        # Never choose from a partially examined size tier.
        budget -= comb(len(choices), size)
        if budget < 0:
            raise SkillChoiceRequired("This profile has too many skill combinations. "
                                      "Select required skills or narrow the requested capabilities.")
        covers = (group for group in combinations(choices, size)
                  if remaining <= {cap for item in group for cap in item["capabilities"]})
        best = best_key = None
        ambiguous = False
        for group in covers:
            key = score(group)
            if best is None or key < best_key:
                best, best_key, ambiguous = group, key, False
            elif engineering and key == best_key:
                # Renaming a skill must not silently switch to different instructions.
                if skill_instructions(group) != skill_instructions(best):
                    ambiguous = True
        if ambiguous:
            raise SkillChoiceRequired(CHOICE_REQUIRED)
        if best:
            return fixed + list(best)
    return []


def execution_stacks(pool, namespace):
    required = {"text.generate", "agent.execute", "execution.isolate"}
    models = matching(pool, "Model", "text.generate")
    harnesses = matching(pool, "Harness", "agent.execute")
    runtimes = matching(pool, "Runtime", "execution.isolate")

    def compatible(group):
        model, harness, runtime = (item["settings"] for item in group)
        return (qualified(model["executorBinding"], namespace) == model["executorBinding"]
                and qualified(harness["harnessRef"], namespace) == harness["harnessRef"]
                and qualified(harness["workerPool"], namespace) == harness["workerPool"]
                and harness["workerPool"] == runtime["workerPool"])

    stacks = filter(compatible, product(models, harnesses, runtimes))
    return sorted(stacks, key=lambda g: rank_group(g, required))


def record_access(pool, record, namespace, check):
    """Bind the source, connector and grant to one record before querying the destination."""
    denied = {}
    reasons = []
    required = {"ci.source-report", "ci.read-report", "ci.authorize-read"}
    sources = matching(pool, "KnowledgeSource", "ci.source-report")
    tools = matching(pool, "Tool", "ci.read-report")
    grants = {g["name"]: g for g in matching(pool, "Permission", "ci.authorize-read")}
    valid = []
    for source, tool in product(sources, tools):
        src, connector = source["settings"], tool["settings"]
        grant = grants.get(connector["requiredGrant"])
        if src["record"] != record or src["resource"] != connector["destination"] or not grant:
            continue
        binding = grant["settings"]
        if (binding["namespace"] != namespace or binding["resource"] != "configmaps" or binding["verb"] != "get"
                or src["resource"] != namespace + "/" + binding["resourceName"]):
            continue
        subject, name = binding["subject"], binding["resourceName"]
        read = check(subject, name, "get")
        writes = {verb: check(subject, name, verb) for verb in ("patch", "update", "delete")}
        unverified = [verb.upper() for verb, allowed in writes.items() if allowed is not False]
        access = {"subject": subject, "resource": name, "read": read, "write": any(writes.values()),
                  "method": "LocalSubjectAccessReview", "verbs": {"get": read, **writes}}
        if read is True and not unverified:
            valid.append(((source, tool, grant), access))
        else:
            denied = access
            if read is not True:
                reasons.append("Destination did not authorize GET for " + subject + " on " + src["resource"] + ".")
            if unverified:
                reasons.append("Destination must deny " + ", ".join(unverified) + " on " + src["resource"] + ".")
    if valid:
        return sorted(valid, key=lambda pair: rank_group(pair[0], required)), []
    problems = sorted(set(reasons)) or ["No pinned source, connector and named GET grant match project record " + record + "."]
    return [((), denied)], problems


def evaluate(profile, entries, requirements, skill_caps, agent_caps, check, forced=(), preferred=()):
    meta, data = profile["metadata"], profile["spec"]
    settings, source = data.get("settings", {}), requirements["source"]
    namespace = settings.get("namespace")
    template = qualified(settings.get(source + "Template"), namespace)
    agent_ref = qualified(settings.get(source + "Agent"), namespace)
    gaps = []
    if not (template and agent_ref and filled(data.get("version")) and meta.get("uid") and meta.get("generation")):
        gaps.append("The executor needs a versioned profile and a bound agent and template for this input source.")
    missing = agent_caps - set(data.get("capabilities", []))
    if missing:
        gaps.append("The executor lacks " + ", ".join(sorted(missing)) + ".")
    pool = available(profile, entries)
    if source == "brief" and (evidence := settings.get("evidenceSkill")):
        pinned = pool.get(evidence, {})
        if pinned.get("category") != "Skill" or "evidence.prepare" not in pinned.get("capabilities", []):
            gaps.append("The profile requires a current pinned evidence preparation skill: " + evidence + ".")
        else:
            forced = sorted({*forced, evidence})
    stacks = execution_stacks(pool, namespace)
    if not stacks:
        gaps.append("No enabled pinned model, harness and isolated runtime share compatible execution bindings.")
    for name in forced:
        if name not in pool or pool[name]["category"] != "Skill":
            gaps.append("The requested skill is unavailable at the pinned version on this profile: " + name + ".")
    try:
        skills = skill_set(pool, skill_caps, forced, preferred, engineering=source == "brief")
    except SkillChoiceRequired as exc:
        gaps.append(str(exc))
        skills = []
    else:
        if not skills:
            gaps.append("No enabled pinned instruction set covers " + ", ".join(sorted(skill_caps)) + ".")
    sources = [((), {})]
    required = skill_caps | {"text.generate", "agent.execute", "execution.isolate"}
    if source == "project":
        sources, problems = record_access(pool, requirements["record"].strip(), meta.get("namespace", ""), check)
        gaps.extend(problems)
        required |= {"ci.source-report", "ci.read-report", "ci.authorize-read"}
    for stack, (external, access) in product(stacks or [()], sources):
        components = []
        for item in [*stack, *skills, *external]:
            reason = REASONS.get(item["category"])
            if source == "brief" and item["category"] == "Skill":
                reason = entries[item["name"]]["spec"].get("description") or "Apply the selected engineering skill."
            elif item["category"] == "Skill":
                covered = skill_caps.intersection(item["capabilities"])
                reason = "Extract the check and its outcome." if SUMMARY in covered else ""
                if MARKER in covered:
                    reason = (reason + " Preserve the exact evidence marker required by the owner.").strip()
            components.append({**item, "reason": reason})
        size, extra, names = rank_group(components, required)
        rank = (len(gaps), size, extra, len(set(data.get("capabilities", [])) - agent_caps), meta["name"], names)
        yield rank, {"agent": meta["name"], "agentVersion": data.get("version", ""), "agentUID": meta.get("uid", ""),
                     "agentGeneration": meta.get("generation"), "agentSettings": settings, "templateRef": template,
                     "components": components, "gaps": list(gaps), "destinationAccess": access}


def select(candidates, source, marker, verify_binding):
    ranked = sorted(candidates, key=lambda c: c[0])
    return select_ordered((candidate for _, candidate in ranked), source, marker, verify_binding)


def select_ordered(candidates, source, marker, verify_binding):
    """Try catalog configurations in sufficiency order, including alternatives on the same profile."""
    first_failed = None
    for candidate in candidates:
        if candidate["gaps"]:
            if CHOICE_REQUIRED in candidate["gaps"]:
                return candidate
            return first_failed or candidate
        if verify_binding is None:
            return candidate
        try:
            binding = verify_binding({**candidate, "ready": True, "source": source, "includeMarker": marker})
            if not binding:
                raise ValueError("The runtime returned no binding evidence.")
            candidate["runtimeBinding"] = binding
            return candidate
        except (ValueError, KeyError, URLError, TimeoutError) as exc:
            detail = "HTTP " + str(exc.code) if isinstance(exc, HTTPError) else str(exc)
            candidate["gaps"].append("The runtime could not verify this configuration: " + detail[:240])
            if first_failed is None:
                first_failed = candidate
    return first_failed


def plan_task(spec, classification, entries, destination_access, verify_binding=None):
    """Resolve task requirements against pinned components and current destination grants."""
    brief, requirements = spec.get("brief") or {}, spec.get("requirements") or {}
    source, marker = requirements.get("source"), requirements.get("includeMarker") is True
    gaps = []
    if classification != "ci-report":
        gaps.append("This project workflow can analyze CI reports. No execution rule covers the requested type of task.")
    if any(not filled(brief.get(k)) for k in ("outcome", "context", "constraints", "acceptance")):
        gaps.append("Confirm the outcome, context, constraints and acceptance criterion.")
    if source not in ("project", "supplied"):
        gaps.append("Choose where the executor can obtain the CI report.")
    elif source == "supplied" and not filled(requirements.get("report")):
        gaps.append("Attach the report text or choose an enabled project record.")
    elif source == "project" and not filled(requirements.get("record")):
        gaps.append("Name the project report the executor should retrieve.")
    skill_caps = {SUMMARY, MARKER} if marker else {SUMMARY}
    agent_caps = skill_caps | ({"ci.read-report"} if source == "project" else set())
    result = {"agent": "", "agentVersion": "", "agentUID": "", "agentGeneration": None, "agentSettings": {},
              "templateRef": "", "components": [], "destinationAccess": {}, "gaps": gaps}
    if not gaps:
        check = lru_cache(maxsize=None)(destination_access)
        profiles = [p for p in entries.values() if p.get("spec", {}).get("category") == "Agent" and p["spec"].get("settings", {}).get(source + "Template")
                    and p["spec"].get("enabled") and p["spec"].get("settings", {}).get("role") == "Executor"]
        if profiles:
            candidates = (candidate for profile in profiles
                          for candidate in evaluate(profile, entries, requirements, skill_caps, agent_caps, check))
            result = select(candidates, source, marker, verify_binding)
        else:
            gaps.append("No enabled executor profile is registered in this project.")
    ready = not result["gaps"]
    if ready:
        detail = ("The task supplies the report directly. It requires no external tool or grant." if source == "supplied"
                  else "The destination authorized GET and denied PATCH, UPDATE and DELETE on the named record in its access reviews.")
        summary = f"{result['agent']} covers the task with {len(result['components'])} enabled pinned components. {detail}"
    else:
        summary = "The confirmed requirements do not have a runnable configuration. " + " ".join(result["gaps"])
    plan = {**result, "ready": ready, "summary": summary, "source": source, "includeMarker": marker,
            "requiredCapabilities": sorted(agent_caps)}
    plan["fingerprint"] = digest({"plan": plan, "brief": brief, "requirements": requirements, "classification": classification})
    return plan
