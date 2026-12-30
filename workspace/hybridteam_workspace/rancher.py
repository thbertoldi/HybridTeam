"""Narrow client for the existing Rancher user and downstream project APIs."""

import ssl
from datetime import datetime
from urllib.parse import quote

import httpx
from fastapi import HTTPException

GROUP = "hybridteam.local"
VERSION = GROUP + "/v1alpha1"
SOURCE_KEYS = {"hybridteam.local/source", "hybridteam.local/connection", "hybridteam.local/source-revision"}


def same_submission(task, owner, request, annotations) -> bool:
    """An idempotent retry can neither attach nor drop an existing source revision."""
    previous = task["metadata"].get("annotations") or {}
    return (
        task["spec"]["requestedBy"] == owner
        and task["spec"]["request"] == request
        and all(previous.get(key) == annotations.get(key) for key in SOURCE_KEYS.union(annotations))
    )


class Rancher:
    def __init__(self, url, cluster, namespace, ca_file):
        if not url.startswith("https://"):
            raise ValueError("The Rancher URL must use HTTPS.")
        self.http = httpx.Client(
            base_url=url,
            verify=ssl.create_default_context(cafile=ca_file),
            trust_env=False,
            timeout=15,
            event_hooks={"request": [self.clear_cookies]},
        )
        self.cluster = cluster
        self.namespace = namespace
        self.apis = "/k8s/clusters/" + quote(cluster, safe="") + "/apis"
        self.project = self.apis + "/" + VERSION + "/namespaces/" + quote(namespace, safe="")

    @staticmethod
    def clear_cookies(request):
        # Each operation sends the named project user's bearer credential.
        request.headers.pop("Cookie", None)

    def logout(self, token):
        self.call("POST", "/v3/tokens?action=logout", token, {})

    def call(self, method, path, token=None, data=None, patch=False):
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        if patch:
            headers["Content-Type"] = "application/merge-patch+json"
        try:
            reply = self.http.request(method, path, headers=headers, json=data)
        except httpx.RequestError as exc:
            raise HTTPException(503, "Rancher is unavailable. Check the project connection.") from exc
        if not reply.is_success:
            messages = {
                401: "Rancher authentication expired or the credentials were rejected.",
                403: "The signed-in account does not have permission for this operation.",
                404: "The requested project resource was not found.",
                409: "This record changed. Reload the current revision before continuing.",
                422: "The project API rejected the proposed record.",
            }
            raise HTTPException(
                reply.status_code,
                messages.get(reply.status_code, "Rancher could not complete the request."),
            )
        return reply.json() if reply.content else {}

    def login(self, username, password):
        result = self.call(
            "POST",
            "/v3-public/localProviders/local?action=login",
            data={"username": username, "password": password, "responseType": "json"},
        )
        if not result.get("token"):
            raise HTTPException(401, "Rancher did not return a session.")
        return result["token"]

    def who(self, token):
        result = self.call(
            "POST",
            self.apis + "/authentication.k8s.io/v1/selfsubjectreviews",
            token,
            {"apiVersion": "authentication.k8s.io/v1", "kind": "SelfSubjectReview"},
        )
        info = result.get("status", {}).get("userInfo", {})
        owner = info.get("username", "")
        if (
            not owner
            or owner.startswith("system:")
            or "system:authenticated" not in info.get("groups", [])
        ):
            raise HTTPException(403, "A signed-in project user is required.")
        return owner

    def permitted(self, token, verb, resource, name=None, group=GROUP, *, subresource=None):
        attrs = {"namespace": self.namespace, "verb": verb, "group": group, "resource": resource}
        if name:
            attrs["name"] = name
        if subresource:
            attrs["subresource"] = subresource
        result = self.call(
            "POST",
            self.apis + "/authorization.k8s.io/v1/selfsubjectaccessreviews",
            token,
            {
                "apiVersion": "authorization.k8s.io/v1",
                "kind": "SelfSubjectAccessReview",
                "spec": {"resourceAttributes": attrs},
            },
        )
        return result.get("status", {}).get("allowed") is True

    def manages_sources(self, token):
        return self.permitted(token, "manage", "connections", group="workspace.hybridteam.local")

    def require_source_manager(self, token):
        if not self.manages_sources(token):
            raise HTTPException(403, "Project connection-manager permission is required.")

    def require(self, token, verb, resource):
        if not self.permitted(token, verb, resource):
            raise HTTPException(403, "Project permission required: " + verb + " " + resource + ".")

    def items(self, token, kind):
        return self.call("GET", self.project + "/" + kind, token)["items"]

    def task(self, token, name):
        return self.call("GET", self.project + "/engineeringtasks/" + quote(name, safe=""), token)

    def create(self, token, owner, name, request, annotations=None, *, on_created=None):
        metadata = {"name": name, "namespace": self.namespace, "annotations": annotations or {}}
        body = {
            "apiVersion": VERSION,
            "kind": "EngineeringTask",
            "metadata": metadata,
            "spec": {"requestedBy": owner, "request": request, "action": "elicit", "answers": []},
        }
        try:
            task = self.call("POST", self.project + "/engineeringtasks", token, body)
        except HTTPException as exc:
            if exc.status_code != 409:
                raise
            previous = self.task(token, name)
            if not same_submission(previous, owner, request, metadata["annotations"]):
                raise HTTPException(409, "This task key was already used with different text or origin.") from exc
            return previous
        # A conflict can be a replay of a task created outside Studio. Never certify its source.
        if on_created is not None:
            on_created(task)
        return task

    def patch(self, token, task, fields, *, annotations=None):
        meta = task["metadata"]
        body = {
            "metadata": {"uid": meta["uid"], "resourceVersion": meta["resourceVersion"]},
            "spec": fields,
        }
        if annotations:
            body["metadata"]["annotations"] = annotations
        return self.call(
            "PATCH", self.project + "/engineeringtasks/" + quote(meta["name"], safe=""), token, body, True
        )

    def delegate(self, token, description, ttl):
        result = self.call(
            "POST",
            "/v3/tokens",
            token,
            {"type": "token", "description": description, "clusterId": self.cluster, "ttl": ttl * 1000},
        )
        granted_ttl = int(result.get("ttl") or 0)
        if (
            not result.get("token")
            or result.get("clusterId") != self.cluster
            or not 0 < granted_ttl <= ttl * 1000
        ):
            self.revoke(token, result.get("id"))
            raise HTTPException(
                502, "Rancher did not issue the requested expiring cluster-scoped credential."
            )
        created = datetime.fromisoformat(result["created"].replace("Z", "+00:00")).timestamp()
        expires = int(created + granted_ttl / 1000)
        if result.get("expiresAt"):
            expires = min(
                expires,
                int(datetime.fromisoformat(result["expiresAt"].replace("Z", "+00:00")).timestamp()),
            )
        return result["id"], result["token"], expires

    def revoke(self, token, key_id):
        if key_id:
            self.call("DELETE", "/v3/tokens/" + quote(key_id, safe=""), token)


def phase(task):
    status, meta = task.get("status", {}), task["metadata"]
    generation, observed = meta.get("generation"), status.get("observedGeneration")
    if type(generation) is not int or generation < 1 or type(observed) is not int or observed != generation:
        return "Processing"
    return status.get("phase", "Processing")


def task_summary(task):
    spec, meta, status = task["spec"], task["metadata"], task.get("status", {})
    current = phase(task)
    run, plan = status.get("run"), status.get("plan") or {}
    return {
        "name": meta["name"],
        "uid": meta["uid"],
        "request": spec["request"],
        "owner": spec["requestedBy"],
        "created": meta["creationTimestamp"],
        "phase": current,
        "hasRun": isinstance(run, dict) and bool(run) and current in ("Succeeded", "Failed"),
        "planReady": current == "Planned" and plan.get("ready") is True,
        "agent": plan.get("agent"),
        "executionId": status.get("executionId"),
        "runtimeAgent": (status.get("run") or {}).get("agent"),
        "workType": status.get("reviewType") or status.get("classification"),
        "accepted": (status.get("evaluation") or {}).get("verdict") if current != "Processing" else None,
        "scheduled": meta.get("annotations", {}).get("hybridteam.local/automation"),
        "origin": meta.get("annotations", {}).get("hybridteam.local/source"),
        "originRevision": meta.get("annotations", {}).get("hybridteam.local/source-revision"),
    }
