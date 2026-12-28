"""In-process authorization for one reviewed public OBS read in one project."""

import hashlib
import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urlsplit

from .component_review import component_catalog

OPERATION = "read_obs_build_result"
DESTINATION = "https://api.opensuse.org"
FIELDS = {"project", "repository", "architecture", "package", "sourceRevision"}


@dataclass(frozen=True)
class OperationContext:
    """Current trusted identity, MCP endpoint and raw namespaced catalog by name."""

    principal: str
    namespace: str
    gateway_endpoint: str
    guard_active: bool
    entries: dict[str, dict]


def _require(value):
    if not value:
        raise PermissionError("No matching current OBS grant.")


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value):
    return "sha256:" + hashlib.sha256(_canonical(value).encode()).hexdigest()


def _identity(name):
    return (
        isinstance(name, str)
        and name.isprintable()
        and name == name.strip()
        and bool(name)
        and not name.startswith("system:")
    )


def permission_settings(principal: str, namespace: str, arguments: dict) -> dict:
    """Produce the exact target to review, never a wildcard or project-wide grant."""
    _require(_identity(principal))
    _require(re.fullmatch(r"[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?", namespace))
    _require(isinstance(arguments, dict) and arguments.keys() == FIELDS)
    _require(all(isinstance(value, str) for value in arguments.values()))
    _require(arguments["project"] == "openSUSE:Factory")
    for key in ("repository", "package"):
        _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_+.-]{0,127}", arguments[key]))
    _require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,31}", arguments["architecture"]))
    _require(re.fullmatch(r"[0-9a-f]{32}", arguments["sourceRevision"]))
    return {
        "subject": principal,
        "namespace": namespace,
        "resource": "obs-build-result",
        "resourceName": _canonical(arguments),
        "verb": "get",
    }


def tool_reference(tool: dict) -> str:
    """Pin the full descriptor from tools/list, including its input schema."""
    _require(tool["name"] == OPERATION)
    schema = tool["inputSchema"]
    _require(schema["type"] == "object" and schema["additionalProperties"] is False)
    _require(
        isinstance(schema["required"], list)
        and sorted(schema["required"]) == sorted(FIELDS)
    )
    _require(schema["properties"].keys() == FIELDS)
    _require(all(prop["type"] == "string" for prop in schema["properties"].values()))
    return _digest(tool)


def valid_gateway(address: str) -> bool:
    """The application endpoint and the public OBS origin are distinct."""
    try:
        endpoint = urlsplit(address)
        port = endpoint.port
    except ValueError:
        return False
    return bool(
        address.isprintable()
        and not re.search(r"[\s?#\\]", address)
        and endpoint.scheme == "https"
        and endpoint.hostname
        and port != 0
        and endpoint.hostname.rstrip(".") != "api.opensuse.org"
        and endpoint.username is None
    )


def _snapshot(
    current: OperationContext, tool_entry: str, arguments: dict, tool: dict
) -> str:
    _require(current.guard_active is True and valid_gateway(current.gateway_endpoint))
    scope = permission_settings(current.principal, current.namespace, arguments)
    operation = current.entries[tool_entry]["spec"]
    settings = operation["settings"]
    gateway, grant = settings["gateway"], settings["requiredGrant"]
    selected = {key: current.entries[key] for key in (gateway, grant, tool_entry)}
    entries = component_catalog(selected, current.namespace, {}, current.guard_active)
    _require(len(entries) == 3)
    for entry in entries.values():
        meta, status, spec = entry["metadata"], entry["status"], entry["spec"]
        _require(isinstance(meta["uid"], str) and meta["uid"].strip())
        _require(
            isinstance(meta["resourceVersion"], str) and meta["resourceVersion"].strip()
        )
        _require(type(meta["generation"]) is int and meta["generation"] > 0)
        _require(
            type(status["observedGeneration"]) is int
            and _identity(status["approvedBy"])
        )
        _require(isinstance(spec["version"], str) and spec["version"].strip())
    _require(len({entry["metadata"]["uid"] for entry in entries.values()}) == 3)

    permission = entries[grant]["spec"]
    server = entries[gateway]["spec"]
    _require(permission["category"] == "Permission" and permission["settings"] == scope)
    _require(server["category"] == "Integration")
    _require(
        server["settings"]
        == {
            "purpose": "mcp",
            "transport": "Streamable HTTP",
            "endpoint": current.gateway_endpoint,
        }
    )
    _require(
        operation["category"] == "Tool"
        and operation["reference"] == tool_reference(tool)
    )
    _require(
        settings
        == {
            "gateway": gateway,
            "requiredGrant": grant,
            "destination": DESTINATION,
            "operation": OPERATION,
            "protocol": "Model Context Protocol",
        }
    )
    _require(sorted(operation["components"]) == sorted([gateway, grant]))
    _require(
        operation["componentVersions"]
        == {gateway: server["version"], grant: permission["version"]}
    )
    # Pin bytes from the authorized records, never references to mutable dictionaries.
    return _digest(entries)


@dataclass(frozen=True)
class OperationGrant:
    fingerprint: str
    tool_entry: str
    read_current: Callable[[], OperationContext] = field(repr=False)

    def __call__(self, name: str, arguments: dict, tool: dict) -> bool:
        if name != OPERATION:
            return False
        try:
            return (
                _snapshot(self.read_current(), self.tool_entry, arguments, tool)
                == self.fingerprint
            )
        except Exception:  # noqa: BLE001
            # Fail closed for arbitrary provider failures without relaying sensitive details.
            return False


def make_authorizer(
    read_current: Callable[[], OperationContext],
    *,
    tool_entry: str,
    arguments: dict,
    tool: dict,
    initial: OperationContext | None = None,
) -> OperationGrant:
    """Plan in trusted code. Re-read identity and all three reviews before each call."""
    try:
        context = read_current() if initial is None else initial
        return OperationGrant(
            _snapshot(context, tool_entry, arguments, tool), tool_entry, read_current
        )
    except Exception:  # noqa: BLE001
        raise PermissionError("Cannot establish a current OBS grant.") from None
