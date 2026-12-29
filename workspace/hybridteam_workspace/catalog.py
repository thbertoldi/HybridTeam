"""Project catalog registration and review using the signed-in downstream identity."""

import re
import secrets
from typing import Annotated, Literal
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from .catalog_runtime import verify
from .obs_studio import observe
from .operation_grants import OperationContext, valid_gateway
from .rancher import VERSION
from .review import component_guard, reviewed
from .task_scope import valid_terms

DNS = r"[a-z0-9](?:[-a-z0-9]*[a-z0-9])?"
NAME = rf"{DNS}(?:\.{DNS})*"
Text = Annotated[str, Field(min_length=1, max_length=160)]
EntryName = Annotated[str, Field(min_length=1, max_length=253, pattern=rf"^{NAME}$")]
Version = Annotated[str, Field(min_length=1, max_length=254)]
MAX_SKILL_BYTES = 256 * 1024


def field(key, label, control="text", *, optional=False, options=(), hint=""):
    return {
        "key": key,
        "label": label,
        "control": control,
        "required": not optional,
        "options": options,
        "hint": hint,
    }


SECRET = field(
    "credentialSecret",
    "Credential Secret name",
    optional=True,
    hint="Name of a Kubernetes Secret in the binding namespace. Configure its value at the destination.",
)
TYPES = {
    "skill": (
        "Skill",
        "Skill",
        [
            field("instructions", "Instructions supplied to the executor", "textarea"),
            field("scopeRequiredTerms", "Required phrases for this skill", optional=True,
                  hint="For a specialist, supply comma-separated phrases such as API contract, review. "
                       "The first must appear in the outcome. Leave both scope fields blank for a general skill."),
            field("scopeExcludedTerms", "Exclude this skill when any phrase occurs", optional=True,
                  hint="For example, preview, deprecated. Checks the brief and supplied material."),
        ],
    ),
    "model": (
        "Model",
        "Model API",
        [
            field(
                "provider",
                "Provider name",
                hint="Use the provider name configured on the runtime’s ModelConfig.",
            ),
            field(
                "api",
                "Inference API",
                options=[
                    "OpenAI-compatible",
                    "Anthropic Messages",
                    "Ollama",
                    "Gemini",
                    "Other",
                ],
            ),
            field("model", "Model identifier"),
            field("endpoint", "API endpoint", "url"),
            field(
                "executorBinding",
                "Runtime ModelConfig",
                optional=True,
                hint="Kubernetes namespace/name for the installed model binding.",
            ),
            SECRET,
        ],
    ),
    "gateway": (
        "Integration",
        "MCP gateway",
        [
            field("endpoint", "MCP endpoint", "url"),
            field("runtimeBinding", "Runtime RemoteMCPServer", optional=True,
                  hint="Kubernetes namespace/name for the installed gateway binding."),
            field("transport", "Transport", options=["Streamable HTTP", "SSE"]),
            SECRET,
        ],
    ),
    "tool": (
        "Tool",
        "MCP operation",
        [
            field("gateway", "Gateway revision", "gateway"),
            field("operation", "Operation name"),
            field("destination", "Destination resource"),
            field("requiredGrant", "Permission revision", "permission"),
        ],
    ),
    "activity": (
        "Integration",
        "Activity source",
        [
            field("site", "Project provider", "site"),
            field("project", "Repository or tracker project"),
            field("ref", "Branch or ref", optional=True),
        ],
    ),
    "knowledge": (
        "KnowledgeSource",
        "Knowledge source",
        [
            field("record", "Record identifier"),
            field("resource", "Destination resource"),
            field("key", "Content key or path"),
        ],
    ),
    "permission": (
        "Permission",
        "Destination permission",
        [
            field("subject", "Destination identity"),
            field("namespace", "Destination namespace"),
            field("resource", "Resource kind"),
            field("resourceName", "Resource name"),
            field("verb", "Allowed verb"),
        ],
    ),
    "agent": (
        "Agent",
        "Executor profile",
        [
            field("namespace", "Runtime namespace"),
            field("briefAgent", "Installed agent name"),
            field("briefTemplate", "Installed template name"),
            field("evidenceSkill", "Evidence skill name", optional=True,
                  hint="Pin a skill with evidence.prepare to include it in every delivery from this profile."),
        ],
    ),
}
AGENT_PARTS = {
    "Model",
    "Harness",
    "Runtime",
    "Skill",
    "KnowledgeSource",
    "Tool",
    "Permission",
}


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Draft(Payload):
    kind: Literal[
        "agent",
        "model",
        "gateway",
        "tool",
        "activity",
        "knowledge",
        "permission",
        "skill",
    ]
    name: EntryName
    displayName: Text
    version: Version
    reference: str = Field(default="", max_length=2048)
    description: str = Field(default="", max_length=4096)
    enabled: bool = True
    capabilities: list[Text] = Field(default_factory=list, max_length=64)
    settings: dict[str, str] = Field(default_factory=dict, max_length=64)
    componentVersions: dict[EntryName, Version] = Field(
        default_factory=dict, max_length=64
    )


class Snapshot(Payload):
    uid: str = Field(min_length=1, max_length=128)
    revision: str = Field(min_length=1, max_length=128)
    generation: int = Field(ge=1)


class Revision(Snapshot):
    draft: Draft


class ObsPlan(Snapshot):
    model_config = ConfigDict(strict=True)


class ObsRead(ObsPlan):
    planId: str = Field(pattern=r"^[0-9a-f]{64}$")


class Decision(Snapshot):
    decision: Literal["Approved", "Rejected"]


def invalid(text):
    raise HTTPException(422, text)


def registration_kind(spec):
    if spec.get("category") == "Integration":
        purpose = spec.get("settings", {}).get("purpose")
        return {"mcp": "gateway", "activity": "activity"}.get(purpose)
    return next(
        (
            k
            for k, (category, _, _) in TYPES.items()
            if spec.get("category") == category
        ),
        None,
    )


def summarize(entry, guard):
    meta, spec, status = entry["metadata"], entry["spec"], entry.get("status", {})
    governed = spec.get("reviewRequired") is True
    state = ""
    if governed:
        state = "Pending review"
        if reviewed(entry):
            state = "Approved" if guard else "Approval unverified"
        elif (
            status.get("observedGeneration") == meta["generation"]
            and status.get("decision") == "Rejected"
        ):
            state = "Rejected" if guard else "Review unverified"
    return {
        "name": meta["name"],
        "namespace": meta["namespace"],
        "uid": meta["uid"],
        "generation": meta["generation"],
        "revision": meta["resourceVersion"],
        "spec": spec,
        "reviewState": state,
        "registrationKind": registration_kind(spec),
        "status": status,
    }


def validate_url(value, *, endpoint):
    # The runtime records a tagged model and digest, not an HTTP authority.
    if not endpoint and re.fullmatch(r"ollama://[A-Za-z0-9._/-]+(?::[A-Za-z0-9._-]+)?@sha256:[a-f0-9]{64}", value):
        return
    try:
        url = urlsplit(value)
        if url.username is not None or url.password is not None or url.query:
            invalid("Use a public reference without credentials or a query string.")
        if endpoint and (
            url.scheme not in ("http", "https") or not url.hostname or url.fragment
        ):
            invalid("Provide an HTTP or HTTPS endpoint without a query or fragment.")
    except ValueError as exc:
        raise HTTPException(422, "The address is malformed.") from exc


def prepare(draft, entries):
    category, _, fields = TYPES[draft.kind]
    if not draft.displayName.strip() or not draft.version.strip():
        invalid("Provide the display name and version.")
    allowed = {f["key"] for f in fields}
    if draft.settings.keys() - allowed:
        invalid("Use only the public configuration fields for this component type.")
    for key, text in draft.settings.items():
        if draft.kind == "skill" and key == "instructions":
            if len(text.encode("utf-8")) > MAX_SKILL_BYTES:
                invalid("Inline skill instructions exceed 256 KiB of UTF-8. No revision was stored.")
        elif len(text) > 4096:
            invalid("Each other setting must fit within 4,096 characters.")
    settings = {
        k: (v if k == "instructions" else v.strip())
        for k, v in draft.settings.items()
        if v.strip()
    }
    for f in fields:
        key, value = f["key"], settings.get(f["key"], "")
        if f["required"] and not value:
            invalid("Provide " + f["label"] + ".")
        if value and f["options"] and value not in f["options"]:
            invalid("Unsupported value for " + f["label"] + ".")
    if (draft.kind == "skill" and settings.keys() & {"scopeRequiredTerms", "scopeExcludedTerms"}
            and not valid_terms(settings.get("scopeRequiredTerms"), settings.get("scopeExcludedTerms"))):
        invalid("Supply two required phrases with at least three distinct words and at least one exclusion. "
                "Use commas and up to five words per phrase.")
    if "endpoint" in settings:
        validate_url(settings["endpoint"], endpoint=True)
    if "credentialSecret" in settings and not re.fullmatch(
        NAME, settings["credentialSecret"]
    ):
        invalid("The credential field accepts only a Kubernetes Secret name.")
    for binding in ("executorBinding", "runtimeBinding"):
        if settings.get(binding) and not re.fullmatch(rf"{DNS}/{NAME}", settings[binding]):
            invalid("Identify the installed runtime binding by namespace/name.")
    if draft.reference:
        validate_url(draft.reference, endpoint=False)
    pins = draft.componentVersions
    parts = []
    for name, version in pins.items():
        entry = entries.get(name)
        if (
            not entry
            or entry["spec"].get("version") != version
            or entry["metadata"].get("deletionTimestamp")
        ):
            raise HTTPException(
                409,
                "A selected component revision changed or is unavailable. Reload the catalog.",
            )
        parts.append(entry["spec"])
    caps = {cap.strip() for cap in draft.capabilities if cap.strip()}
    if draft.kind == "agent":
        included = {p["category"] for p in parts}
        if (
            not {"Model", "Harness", "Runtime", "Skill"} <= included
            or included - AGENT_PARTS
        ):
            invalid(
                "Pin a model, harness, runtime and at least one skill in this executor profile."
            )
        if not re.fullmatch(DNS, settings["namespace"]):
            invalid("Provide a valid Kubernetes runtime namespace.")
        for key in ("briefAgent", "briefTemplate"):
            name = settings[key].removeprefix(settings["namespace"] + "/")
            if not re.fullmatch(NAME, name):
                invalid(
                    "Bind the agent and template to names in the selected runtime namespace."
                )
            settings[key] = settings["namespace"] + "/" + name
        settings["role"] = "Executor"
        if evidence := settings.get("evidenceSkill"):
            skill = entries.get(evidence, {}).get("spec", {})
            if (evidence not in pins or skill.get("category") != "Skill"
                    or "evidence.prepare" not in skill.get("capabilities", [])):
                invalid("Pin a skill with the evidence.prepare capability for this profile.")
        caps |= {
            cap
            for p in parts
            if p["category"] == "Skill"
            for cap in p.get("capabilities", [])
        }
    elif draft.kind == "tool":
        gateway, grant = settings["gateway"], settings["requiredGrant"]
        if (
            set(pins) != {gateway, grant}
            or registration_kind(entries[gateway]["spec"]) != "gateway"
            or entries[grant]["spec"]["category"] != "Permission"
        ):
            invalid("Pin one MCP gateway and its destination permission.")
        settings["protocol"] = "Model Context Protocol"
    elif pins:
        invalid("This component type has no component pins.")
    if draft.kind in ("gateway", "activity"):
        settings["purpose"] = "mcp" if draft.kind == "gateway" else "activity"
    if draft.kind == "model":
        caps.add("text.generate")
    if draft.kind == "skill" and not caps:
        invalid("Declare at least one capability for this skill.")
    if len(caps) > 64:
        invalid("This profile would exceed the 64-capability limit.")
    return {
        "category": category,
        "displayName": draft.displayName.strip(),
        "version": draft.version.strip(),
        "description": draft.description,
        "enabled": draft.enabled,
        "reviewRequired": True,
        "reference": draft.reference
        or f"hybridteam://catalog/{draft.name}/{quote(draft.version, safe='')}",
        "capabilities": sorted(caps),
        "settings": settings,
        "components": sorted(pins),
        "componentVersions": pins,
    }


def check_snapshot(entry, snapshot):
    meta = entry["metadata"]
    if (
        meta["uid"] != snapshot.uid
        or meta["resourceVersion"] != snapshot.revision
        or meta["generation"] != snapshot.generation
        or meta.get("deletionTimestamp")
    ):
        raise HTTPException(
            409,
            "The catalog entry changed. Reload it and inspect the current revision.",
        )


def current(entry, snapshot):
    check_snapshot(entry, snapshot)
    if entry["spec"].get("reviewRequired") is not True:
        raise HTTPException(409, "This entry is managed outside Studio registration.")


def catalog_router(rancher, session, *, obs_gateway=""):
    router = APIRouter(prefix="/api/catalog")
    collection = rancher.project + "/catalogentries"
    user_session = Depends(session)
    obs_enabled = valid_gateway(obs_gateway)
    obs_key = secrets.token_bytes(32) if obs_enabled else None

    def get_item(token, name):
        return rancher.call("GET", collection + "/" + quote(name, safe=""), token)

    def require_guard(token):
        if not component_guard(rancher, token):
            raise HTTPException(
                409,
                "The project component review policy is unavailable. Reload after it is current.",
            )

    def pins(token, draft):
        if not draft.componentVersions:
            return {}
        return {
            e["metadata"]["name"]: e for e in rancher.items(token, "catalogentries")
        }

    def saved_revision(entry, draft):
        if draft.kind == "skill" and (
            entry["spec"].get("settings", {}).get("instructions") != draft.settings["instructions"]
        ):
            raise HTTPException(409, "The catalog returned different skill instructions. Reload before review.")
        return summarize(entry, True)

    @router.get("")
    def catalog(user=user_session, view: Literal["full", "agents", "labels"] = "full"):
        entries = rancher.items(user["token"], "catalogentries")
        if view != "full":
            # A task page needs labels and agent identity, never the whole skill or Case text.
            concise = []
            for entry in entries:
                spec = entry["spec"]
                projection = {"displayName": spec.get("displayName")}
                if view == "agents":
                    if spec.get("category") != "Agent":
                        continue
                    projection.update({k: spec.get(k) for k in ("category", "enabled", "version", "capabilities")})
                    projection["settings"] = {"role": (spec.get("settings") or {}).get("role")}
                concise.append({"name": entry["metadata"]["name"], "spec": projection})
            return concise
        guard = any(
            e["spec"].get("reviewRequired") for e in entries
        ) and component_guard(rancher, user["token"])
        return [summarize(e, guard) for e in entries]

    @router.get("/registration")
    def registration(user=user_session):
        token = user["token"]
        return {
            "obsReadEnabled": obs_enabled,
            "canCreate": rancher.permitted(token, "create", "catalogentries"),
            "guard": component_guard(rancher, token),
            "types": {
                k: {"category": c, "label": label, "fields": fields}
                for k, (c, label, fields) in TYPES.items()
            },
        }

    def obs(name, body, user, plan_id=None):
        if not obs_enabled:
            raise HTTPException(404, "Public OBS reads are disabled.")

        def read_current():
            token = user["token"]
            owner = rancher.who(token)
            if owner != user["owner"]:
                raise HTTPException(403, "The project identity changed. Sign in again.")
            require_guard(token)
            rows = rancher.items(token, "catalogentries")
            entries = {e["metadata"]["name"]: e for e in rows}
            if name not in entries or len(rows) != len(entries):
                raise HTTPException(409, "Reload the current project catalog.")
            check_snapshot(entries[name], body)
            return OperationContext(owner, rancher.namespace, obs_gateway, True, entries)

        return observe(read_current, name=name, session_id=user["id"], key=obs_key, plan_id=plan_id)

    @router.post("/{name}/obs-plan")
    def obs_plan(name: EntryName, body: ObsPlan, user=user_session):
        return obs(name, body, user)

    @router.post("/{name}/obs-read")
    def obs_read(name: EntryName, body: ObsRead, user=user_session):
        return obs(name, body, user, body.planId)

    @router.get("/{name}/access")
    def access(name: EntryName, user=user_session):
        token = user["token"]
        return {
            "canEdit": rancher.permitted(token, "patch", "catalogentries", name),
            "canReview": rancher.permitted(
                token, "patch", "catalogentries", name, subresource="status"
            ),
        }

    @router.post("", status_code=201)
    def register(body: Draft, user=user_session):
        token = user["token"]
        require_guard(token)
        spec = prepare(body, pins(token, body))
        entry = rancher.call(
            "POST",
            collection + "?fieldValidation=Strict",
            token,
            {
                "apiVersion": VERSION,
                "kind": "CatalogEntry",
                "metadata": {"name": body.name, "namespace": rancher.namespace},
                "spec": spec,
            },
        )
        return saved_revision(entry, body)

    @router.post("/{name}/verify-binding")
    def verify_binding(name: EntryName, body: Snapshot, user=user_session):
        token = user["token"]
        entry = get_item(token, name)
        check_snapshot(entry, body)
        kind = registration_kind(entry["spec"])
        if kind not in ("model", "gateway"):
            invalid("Select a model or MCP gateway to verify a runtime binding.")
        key = "executorBinding" if kind == "model" else "runtimeBinding"
        binding = entry["spec"].get("settings", {}).get(key, "")
        if not re.fullmatch(rf"{DNS}/{NAME}", binding):
            raise HTTPException(409, "This revision needs the namespace/name of its runtime binding.")
        namespace, runtime_name = binding.split("/")
        result = verify(rancher, token, entry, namespace, runtime_name)
        check_snapshot(get_item(token, name), body)
        return result

    @router.post("/{name}/revision")
    def revise(name: EntryName, body: Revision, user=user_session):
        token = user["token"]
        require_guard(token)
        item = get_item(token, name)
        current(item, body)
        if (
            body.draft.name != name
            or registration_kind(item["spec"]) != body.draft.kind
        ):
            invalid("The entry identifier and type must match the inspected revision.")
        spec = prepare(body.draft, pins(token, body.draft))
        # Merge-patch preserves fields contributed by other clients. Explicitly remove obsolete pins and optional settings.
        for field_name, owned in (
            ("componentVersions", item["spec"].get("componentVersions", {})),
            ("settings", [f["key"] for f in TYPES[body.draft.kind][2]]),
        ):
            for key in owned:
                if (
                    key in item["spec"].get(field_name, {})
                    and key not in spec[field_name]
                ):
                    spec[field_name][key] = None
        saved = rancher.call(
            "PATCH",
            collection + "/" + name + "?fieldValidation=Strict",
            token,
            {
                "metadata": {"uid": body.uid, "resourceVersion": body.revision},
                "spec": spec,
            },
            patch=True,
        )
        return saved_revision(saved, body.draft)

    @router.post("/{name}/review")
    def review(name: EntryName, body: Decision, user=user_session):
        token = user["token"]
        require_guard(token)
        item = get_item(token, name)
        current(item, body)
        reviewer = rancher.who(token)
        saved = rancher.call(
            "PATCH",
            collection + "/" + name + "/status",
            token,
            {
                "metadata": {"uid": body.uid, "resourceVersion": body.revision},
                "status": {
                    "decision": body.decision,
                    "approvedBy": reviewer,
                    "observedGeneration": body.generation,
                },
            },
            patch=True,
        )
        return summarize(saved, True)

    return router
