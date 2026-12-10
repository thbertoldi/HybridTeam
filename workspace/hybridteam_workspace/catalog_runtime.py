"""Compare a catalog revision to a kagent object through the user's Rancher proxy."""

from urllib.parse import urlsplit

from fastapi import HTTPException

MODEL_ENDPOINTS = {
    "Ollama": ("ollama", "host", "Ollama"),
    "OpenAI": ("openAI", "baseUrl", "OpenAI-compatible"),
    "Anthropic": ("anthropic", "baseUrl", "Anthropic Messages"),
    "AzureOpenAI": ("azureOpenAI", "azureEndpoint", "OpenAI-compatible"),
    "Gemini": ("gemini", "baseUrl", "Gemini"),
}
TRANSPORTS = {"STREAMABLE_HTTP": "Streamable HTTP", "SSE": "SSE"}


def public_endpoint(address):
    """Return only an explicit public address; discard credentials embedded in runtime URLs."""
    if not address:
        return None
    try:
        url = urlsplit(address)
        if (
            url.scheme in ("http", "https")
            and url.hostname
            and url.username is None
            and not url.query
            and not url.fragment
        ):
            return address.rstrip("/")
    except ValueError:
        pass
    return None


def comparison(label, catalog, runtime):
    if runtime is None:
        result = "Unavailable"
    elif catalog is None:
        result = "Undeclared"
    elif catalog == runtime:
        result = "Match"
    else:
        result = "Different"
    return {"field": label, "catalog": catalog, "runtime": runtime, "result": result}


def verify(rancher, token, entry, namespace, name):
    data = entry["spec"]
    settings = data.get("settings", {})
    model = data["category"] == "Model"
    kind, resource = (
        ("ModelConfig", "modelconfigs")
        if model
        else ("RemoteMCPServer", "remotemcpservers")
    )
    # The only network destination is the already configured Rancher proxy.
    path = f"{rancher.apis}/api.kagent.dev/v1alpha3/namespaces/{namespace}/{resource}/{name}"
    runtime = rancher.call("GET", path, token)
    metadata, spec = runtime.get("metadata", {}), runtime.get("spec", {})
    if (
        runtime.get("kind") != kind
        or runtime.get("apiVersion") != "api.kagent.dev/v1alpha3"
        or metadata.get("namespace") != namespace
        or metadata.get("name") != name
        or metadata.get("deletionTimestamp")
        or not all(
            metadata.get(key) for key in ("uid", "generation", "resourceVersion")
        )
    ):
        raise HTTPException(409, "The runtime returned a missing or replaced binding.")
    if model:
        provider = spec.get("provider")
        section, key, protocol = MODEL_ENDPOINTS.get(provider, ("", "", None))
        config = spec.get(section, {})
        address = config.get(key)
        secrets = [spec["apiKeySecret"]] if spec.get("apiKeySecret") else []
        checks = [
            comparison("Provider", settings.get("provider"), provider),
            comparison("Model", settings.get("model"), spec.get("model")),
            comparison("Inference API", settings.get("api"), protocol),
        ]
        if settings.get("apiFormat"):
            checks.append(
                comparison("API format", settings["apiFormat"], config.get("apiFormat"))
            )
    else:
        address = spec.get("url")
        protocol = TRANSPORTS.get(spec.get("protocol"))
        headers = [
            header.get("valueFrom", {}) for header in spec.get("headersFrom", [])
        ]
        secrets = sorted(
            {h["name"] for h in headers if h.get("type") == "Secret" and h.get("name")}
        )
        checks = [comparison("Transport", settings.get("transport"), protocol)]
    checks.extend(
        [
            comparison(
                "Endpoint",
                public_endpoint(settings.get("endpoint")),
                public_endpoint(address),
            ),
            comparison(
                "Credential Secret references",
                [settings["credentialSecret"]]
                if settings.get("credentialSecret")
                else [],
                secrets,
            ),
        ]
    )
    outcomes = {c["result"] for c in checks}
    state = (
        "Different"
        if "Different" in outcomes
        else "Matched"
        if outcomes == {"Match"}
        else "Partially verified"
    )
    return {
        "state": state,
        "checks": checks,
        "kind": kind,
        "binding": {
            k: metadata[k]
            for k in ("namespace", "name", "uid", "generation", "resourceVersion")
        },
        "catalog": {
            k: entry["metadata"][k] for k in ("uid", "generation", "resourceVersion")
        },
    }
