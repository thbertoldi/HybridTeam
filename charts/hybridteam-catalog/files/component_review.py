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
