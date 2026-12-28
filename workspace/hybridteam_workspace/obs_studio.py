"""Bind the Studio preview to one session and one in-process public OBS read."""

import hmac
import json

from fastapi import HTTPException

from . import obs_mcp
from .operation_grants import DESTINATION, OPERATION, make_authorizer


def observe(read_current, *, name, session_id, key, plan_id):
    """Use only the target stored in the project's reviewed permission."""
    if obs_mcp.ORIGIN != DESTINATION:
        raise HTTPException(409, "Check the configured OBS destination.")
    try:
        current = read_current()
        permission = current.entries[name]["spec"]["settings"]["requiredGrant"]
        settings = current.entries[permission]["spec"]["settings"]
        target = json.loads(settings["resourceName"])
        (descriptor,) = obs_mcp.tools_list()["tools"]
        grant = make_authorizer(
            read_current,
            tool_entry=name,
            arguments=target,
            tool=descriptor,
            initial=current,
        )
    except (KeyError, ValueError, TypeError, RecursionError, PermissionError):
        raise HTTPException(
            403, "No current reviewed OBS read grant for this identity."
        ) from None

    binding = json.dumps([session_id, name, grant.fingerprint]).encode()
    expected = hmac.digest(key, binding, "sha256").hex()
    if plan_id is None:
        return {
            "planId": expected,
            "target": target,
            "operation": OPERATION,
            "destination": DESTINATION,
        }

    if not hmac.compare_digest(plan_id, expected):
        raise HTTPException(
            409, "Review the current build target again before reading."
        )

    # The local adapter invokes the grant again immediately before the anonymous GET.
    result = obs_mcp.call_tool(
        {"name": OPERATION, "arguments": target}, authorize=grant
    )
    receipt = json.loads(result["content"][0]["text"])
    if result["isError"]:
        reason = receipt.get("reason")
        if reason == "denied":
            raise HTTPException(403, "The project no longer permits this OBS read.")
        if reason in ("revision_mismatch", "unavailable", "unverified_history"):
            return {"status": "unknown", "reason": reason}
    elif (
        receipt.get("status") in ("succeeded", "failed", "unchanged")
        and receipt.get("target") == target
        and receipt.get("evidence") == "finished_job"
        and type(receipt.get("finishedAtUnix")) is int
    ):
        return {
            k: receipt[k] for k in ("status", "target", "finishedAtUnix", "evidence")
        }
    return {"status": "unknown", "reason": "unverified_history"}
