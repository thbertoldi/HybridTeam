"""Resolve published and human-reviewed component revisions in one project."""

GUARD = "component-reviews.hybridteam.local"


def component_guard_current(policy, binding):
    for record in (policy, binding):
        meta = record.get("metadata", {})
        if (meta.get("name") != GUARD or not meta.get("uid") or not meta.get("resourceVersion")
                or not meta.get("generation") or meta.get("deletionTimestamp")):
            return False
    spec = policy.get("spec", {})
    target = binding.get("spec", {})
    match = spec.get("matchConstraints", {})
    return (policy.get("status", {}).get("observedGeneration") == policy["metadata"]["generation"]
            and spec.get("failurePolicy") == "Fail" and target.get("policyName") == GUARD
            and "Deny" in target.get("validationActions", []) and not target.get("matchResources")
            and not any(match.get(k) for k in ("namespaceSelector", "objectSelector", "excludeResourceRules"))
            and any(set(rule.get("resources", [])) >= {"catalogentries", "catalogentries/status"}
                    and "UPDATE" in rule.get("operations", []) and "hybridteam.local" in rule.get("apiGroups", [])
                    and bool(set(rule.get("apiVersions", [])) & {"*", "v1alpha1"})
                    for rule in match.get("resourceRules", [])))


def reviewed(entry):
    meta, decision, spec = entry.get("metadata", {}), entry.get("status", {}), entry.get("spec", {})
    human = decision.get("approvedBy", "")
    return (spec.get("reviewRequired") is True and spec.get("category") != "Case"
            and not meta.get("deletionTimestamp") and bool(meta.get("uid")) and bool(meta.get("generation"))
            and decision.get("decision") == "Approved" and decision.get("observedGeneration") == meta["generation"]
            and isinstance(human, str) and bool(human.strip()) and not human.startswith("system:"))


def normalized_spec(spec):
    # Kubernetes declares these two arrays as sets.
    return {k: sorted(value) if k in ("capabilities", "components") else value for k, value in spec.items()}


def component_catalog(entries, namespace, baseline, guard_active):
    eligible = {}
    for name, entry in entries.items():
        spec, meta = entry.get("spec", {}), entry.get("metadata", {})
        if meta.get("namespace") != namespace or meta.get("name") != name or meta.get("deletionTimestamp"):
            continue
        if spec.get("category") == "Case":
            # Cases have a separate review policy and are selected by the case retriever.
            eligible[name] = entry
        elif spec.get("enabled") is True:
            if spec.get("reviewRequired") is True:
                if guard_active and reviewed(entry):
                    eligible[name] = entry
            elif name in baseline and normalized_spec(spec) == normalized_spec(baseline[name]):
                eligible[name] = entry
    return eligible


CASE_GUARD = "case-reviews.hybridteam.local"


def _filled(value):
    return isinstance(value, str) and bool(value.strip())


def guard_current(policy, binding):
    def current(obj):
        meta = obj.get("metadata", {})
        return (meta.get("name") == CASE_GUARD and meta.get("uid") and meta.get("resourceVersion")
                and meta.get("generation", 0) > 0 and not meta.get("deletionTimestamp"))

    policy_spec, binding_spec = policy.get("spec", {}), binding.get("spec", {})
    return bool(current(policy) and current(binding)
                and policy.get("status", {}).get("observedGeneration") == policy["metadata"]["generation"]
                and policy_spec.get("failurePolicy") == "Fail" and binding_spec.get("policyName") == CASE_GUARD
                and "Deny" in binding_spec.get("validationActions", []) and not binding_spec.get("matchResources"))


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


def plain_case_field(text, limit):
    return (_filled(text) and len(text) <= limit and text == text.strip() and text.isprintable()
            and not any(mark in text for mark in ("<", ">", "://", "](", "```")))


def reviewed_case(name, entry, namespace):
    spec, meta, review = entry["spec"], entry.get("metadata", {}), entry.get("status") or {}
    generation, reviewer = meta.get("generation"), review.get("approvedBy")
    if (spec.get("category") != "Case" or spec.get("enabled", True) is not True
            or meta.get("namespace") != namespace or meta.get("name") != name or meta.get("deletionTimestamp")
            or not _filled(meta.get("uid")) or type(generation) is not int or generation < 1
            or not plain_case_field(spec.get("version"), 254) or not _filled(spec.get("reference"))
            or review.get("decision") != "Approved" or type(review.get("observedGeneration")) is not int
            or review["observedGeneration"] != generation or not _filled(reviewer)
            or reviewer != reviewer.strip() or reviewer.startswith("system:")):
        return None
    return {"name": name, "namespace": namespace, "uid": meta["uid"], "generation": generation,
            "version": spec["version"], "approvedBy": reviewer}
