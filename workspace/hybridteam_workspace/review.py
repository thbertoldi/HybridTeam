"""Check the downstream review policy using the project user's Rancher session."""

from fastapi import HTTPException

from .component_review import GUARD, component_guard_current, reviewed

__all__ = ["component_guard", "reviewed"]


def component_guard(rancher, token):
    base = rancher.apis + "/admissionregistration.k8s.io/v1/"
    try:
        policy = rancher.call("GET", base + "validatingadmissionpolicies/" + GUARD, token)
        binding = rancher.call("GET", base + "validatingadmissionpolicybindings/" + GUARD, token)
    except HTTPException as exc:
        if exc.status_code in (403, 404, 503):
            return False
        raise
    return component_guard_current(policy, binding)
