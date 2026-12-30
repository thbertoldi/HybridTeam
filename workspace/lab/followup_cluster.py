"""A project-owned execution destination, independent of the operator's kubectl context."""

import hashlib
import json
import os
import re
import ssl
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from hybridteam_workspace.evidence import fingerprint

SETTING = "HT_CODEX_FOLLOWUP_KUBERNETES"
POLICY = "cth-check-isolation"
IMAGE = "cgr.dev/chainguard/python@sha256:07604424bf6426df2ad2f71f054ffa896a2a3a5a030a90cbcb6e79d1ae787b86"
NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


class ClusterError(RuntimeError):
    """Safe error category. Never carry a Kubernetes response, user input or credential."""


def require(condition, category):
    if not condition:
        raise ClusterError(category)


@dataclass(frozen=True)
class Cluster:
    target: str
    namespace: str
    server: str
    ca: Path
    token: Path
    policy_uid: str
    ca_digest: str
    runtime: str
    deadline: int
    allowed_dependencies: tuple[str, ...] = ()

    @classmethod
    def configured(cls, project, setting=SETTING):
        if setting not in os.environ:
            return None
        try:
            path = Path(os.environ[setting])
            require(path.is_absolute(), "configuration")
            data = json.loads(path.read_text(encoding="utf-8"))
            require(isinstance(data, dict) and data.keys() <= {
                "target", "project", "server", "namespace", "caFile", "tokenFile",
                "networkPolicyUID", "runtimeClassName", "deadlineSeconds", "allowedCheckDependencies",
            } and data["project"] == project and project, "project")
            server = data["server"]
            parsed = urlsplit(server)
            ca, token = Path(data["caFile"]), Path(data["tokenFile"])
            target, namespace = data["target"], data["namespace"]
            deadline = data.get("deadlineSeconds", 120)
            runtime = data.get("runtimeClassName", "")
            dependencies = data.get("allowedCheckDependencies", [])
            require(isinstance(dependencies, list) and all(
                isinstance(entry, str) and entry.endswith(".py") and not Path(entry).is_absolute()
                and ".." not in Path(entry).parts and not any(c in entry for c in "*?[]")
                for entry in dependencies
            ), "dependencies")
            uid = data["networkPolicyUID"]
            require(parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password
                    and parsed.port != 0 and server == "https://" + parsed.netloc and "@" not in server
                    and ca.is_absolute() and token.is_absolute() and token != ca
                    and NAME.fullmatch(target) and NAME.fullmatch(namespace)
                    and namespace != "default" and not namespace.startswith("kube-")
                    and re.fullmatch(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", uid)
                    and type(deadline) is int and 1 <= deadline <= 600
                    and (runtime == "" or NAME.fullmatch(runtime)), "configuration")
            return cls(target, namespace, server, ca, token, uid,
                       hashlib.sha256(ca.read_bytes()).hexdigest(), runtime, deadline, tuple(sorted(dependencies)))
        except (KeyError, TypeError, ValueError, OSError, AttributeError, ClusterError) as exc:
            raise ValueError(f"Invalid {setting} configuration for the current project.") from exc

    def public(self):
        # Binding the API identity and policy revision prevents reuse of a preview across clusters.
        return {"target": self.target, "namespace": self.namespace, "image": IMAGE,
                "deadlineSeconds": self.deadline, "runtimeClassName": self.runtime,
                "destinationSha256": fingerprint([self.server, self.ca_digest, self.policy_uid])}

    @contextmanager
    def connect(self):
        try:
            ca = self.ca.read_bytes()
            require(hashlib.sha256(ca).hexdigest() == self.ca_digest, "identity")
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            context.load_verify_locations(cadata=ca.decode("ascii"))
            with httpx.Client(base_url=self.server, verify=context, trust_env=False,
                              follow_redirects=False, timeout=10.0) as client:
                yield Api(self, client)
        except (httpx.HTTPError, OSError, UnicodeError) as exc:
            raise ClusterError("connection") from exc


class Api:
    def __init__(self, cluster, client):
        self.cluster = cluster
        self.client = client
        self.core = f"/api/v1/namespaces/{cluster.namespace}"
        self.jobs = f"/apis/batch/v1/namespaces/{cluster.namespace}/jobs"
        self.policies = f"/apis/networking.k8s.io/v1/namespaces/{cluster.namespace}/networkpolicies"

    def request(self, method, path, body=None, *, params=None, allow_missing=False, deny_probe=None, log=False):
        # Re-read a projected or rotated token on every request. Its value never enters a manifest.
        try:
            token = self.cluster.token.read_text(encoding="ascii").strip()
            require(token and not any(c.isspace() for c in token), "authentication")
            response = self.client.request(method, path, params=params, json=body,
                                           headers={"Authorization": "Bearer " + token})
            if deny_probe:
                require(response.status_code == 422 and all(code in response.text for code in deny_probe), "admission")
                return None
            if allow_missing and response.status_code == 404:
                return None
            require(response.status_code not in (401, 403), "permission")
            require(response.status_code in (200, 201, 202), "cluster")
            if log:
                return response.content.decode("ascii")
            result = response.json()
            require(isinstance(result, dict), "response")
            return result
        except (httpx.HTTPError, OSError, ValueError, RecursionError):
            raise ClusterError("connection") from None

    def isolation(self):
        listing = self.request("GET", self.policies)
        policies = listing.get("items", [])
        require(listing.get("kind") == "NetworkPolicyList" and not listing.get("metadata", {}).get("continue")
                and len(policies) == 1, "isolation")
        policy = policies[0]
        meta, spec = policy["metadata"], policy["spec"]
        require(meta["name"] == POLICY and meta["namespace"] == self.cluster.namespace
                and meta["uid"] == self.cluster.policy_uid and not meta.get("deletionTimestamp")
                and spec["podSelector"] == {} and set(spec["policyTypes"]) == {"Ingress", "Egress"}
                and not spec.get("ingress") and not spec.get("egress"), "isolation")
