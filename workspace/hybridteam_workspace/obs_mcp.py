"""MCP handlers for a single public openSUSE Factory build-history read."""

import json
import re
from collections.abc import Callable
from xml.etree import ElementTree

import httpx

NAME = "read_obs_build_result"
ORIGIN = "https://api.opensuse.org"
PROJECT = "openSUSE:Factory"
LIMIT = 2
MAX_BYTES = 16_384
SEGMENT = r"^[A-Za-z0-9][A-Za-z0-9_+.-]{0,127}$"
PATTERNS = {
    "package": SEGMENT,
    "repository": SEGMENT,
    "architecture": r"^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$",
    "sourceRevision": r"^[0-9a-f]{32}$",
}
Authorize = Callable[[str, dict[str, str], dict], bool]


def tools_list() -> dict:
    """Return a fresh descriptor so a caller cannot edit later decisions."""
    properties = {"project": {"type": "string", "enum": [PROJECT]}}
    for key, pattern in PATTERNS.items():
        properties[key] = {"type": "string", "pattern": pattern}
    return {
        "tools": [
            {
                "name": NAME,
                "description": (
                    "Read one finished public openSUSE:Factory job from OBS history. "
                    "The most recent returned completion must match sourceRevision (OBS srcmd5). "
                    "This does not establish the current build state or publication."
                ),
                "inputSchema": {
                    "type": "object",
                    "properties": properties,
                    "required": list(properties),
                    "additionalProperties": False,
                },
                "annotations": {
                    "readOnlyHint": True,
                    "destructiveHint": False,
                    "idempotentHint": True,
                    "openWorldHint": True,
                },
            }
        ]
    }


def _result(status: str, **fields) -> dict:
    text = json.dumps(
        {"status": status, **fields}, sort_keys=True, separators=(",", ":")
    )
    return {"content": [{"type": "text", "text": text}], "isError": status == "unknown"}


def _history(target: dict[str, str], transport: httpx.BaseTransport | None) -> bytes:
    path = f"/public/build/{PROJECT}/{target['repository']}/{target['architecture']}/_jobhistory"
    params = {"package": target["package"], "limit": LIMIT}
    headers = {"Accept": "application/xml, text/xml", "Accept-Encoding": "identity"}
    with (
        httpx.Client(
            transport=transport, trust_env=False, follow_redirects=False, timeout=8
        ) as client,
        client.stream("GET", ORIGIN + path, params=params, headers=headers) as response,
    ):
        content_type = (
            response.headers.get("content-type", "").split(";")[0].strip().lower()
        )
        if (
            response.status_code != 200
            or content_type not in {"application/xml", "text/xml"}
            or response.headers.get("content-encoding", "identity").lower()
            != "identity"
        ):
            raise ValueError("Unexpected response")
        body = bytearray()
        for part in response.iter_bytes():
            if len(body) + len(part) > MAX_BYTES:
                raise ValueError("Response too large")
            body.extend(part)
    return bytes(body)


def _scope_matches(node: ElementTree.Element, target: dict[str, str]) -> bool:
    # The requested architecture is part of the URL. OBS hostarch refers to the worker.
    fields = ("project", "package", "repository", "architecture")
    return (
        all(node.get(key, target[key]) == target[key] for key in fields)
        and node.get("arch", target["architecture"]) == target["architecture"]
        and not (node.text or "").strip()
        and not (node.tail or "").strip()
    )


def _job(body: bytes, target: dict[str, str]) -> dict:
    # Only a small UTF-8 list of flat rows is expected. Exclude DTDs and entity declarations.
    if b"<!" in body or b"\0" in body:
        raise ValueError("Unsupported XML")
    root = ElementTree.fromstring(body.decode("utf-8"))
    if (
        root.tag != "jobhistlist"
        or not 1 <= len(root) <= LIMIT
        or not _scope_matches(root, target)
    ):
        raise ValueError("No bounded history")
    jobs = {}
    for row in root:
        end = row.get("endtime", "")
        if (
            row.tag != "jobhist"
            or len(row)
            or not _scope_matches(row, target)
            or row.get("package") != target["package"]
            or not re.fullmatch(PATTERNS["sourceRevision"], row.get("srcmd5", ""))
            or not re.fullmatch(r"[1-9][0-9]{0,10}", end)
            or int(end) in jobs
            or row.get("code") not in {"succeeded", "failed", "unchanged"}
        ):
            raise ValueError("Ambiguous history")
        jobs[int(end)] = row
    finished = max(jobs)
    row = jobs[finished]
    if row.get("srcmd5") != target["sourceRevision"]:
        return _result("unknown", reason="revision_mismatch")
    return _result(
        row.get("code"), target=target, finishedAtUnix=finished, evidence="finished_job"
    )


def call_tool(
    params: dict,
    *,
    authorize: Authorize | None = None,
    transport: httpx.BaseTransport | None = None,
) -> dict:
    """Check the exact grant for this call before the single anonymous GET."""
    if (
        not isinstance(params, dict)
        or params.get("name") != NAME
        or set(params) != {"name", "arguments"}
        or not isinstance(params["arguments"], dict)
    ):
        return _result("unknown", reason="invalid_request")
    target = params["arguments"].copy()
    if (
        set(target) != {"project", *PATTERNS}
        or target["project"] != PROJECT
        or any(
            not isinstance(target[key], str) or not re.fullmatch(pattern, target[key])
            for key, pattern in PATTERNS.items()
        )
    ):
        return _result("unknown", reason="invalid_request")

    try:
        granted = authorize is not None and authorize(
            NAME, target.copy(), tools_list()["tools"][0]
        )
    except Exception:  # noqa: BLE001
        # Grants can fail independently. Do not forward identity or provider exception text.
        granted = False
    if granted is not True:
        return _result("unknown", reason="denied")
    try:
        body = _history(target, transport)
    except (httpx.HTTPError, OSError, ValueError):
        return _result("unknown", reason="unavailable")
    try:
        return _job(body, target)
    except (ValueError, ElementTree.ParseError):
        return _result("unknown", reason="unverified_history")
