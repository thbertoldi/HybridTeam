"""Bounded kubectl transport for the dedicated local trial cluster."""

import json
import os
from pathlib import Path
import re
import subprocess

CONTEXT = "kind-hw26-agents"
NODE = "hw26-agents-control-plane"
CONFIG = Path.home() / ".local/share/hackweek-26-agents/kubeconfig"
TRIAL_NAME = r"ht-trial-[0-9a-f]{32}"


class TrialError(RuntimeError):
    """A safe, credential-free reason to stop the trial."""


def local_server(view):
    """Accept only the fixed kind identity, inline certificates and an IPv4 loopback endpoint."""
    try:
        context, = view["contexts"]
        cluster, = view["clusters"]
        user, = view["users"]
        config = cluster["cluster"]
        server = config["server"]
        match = re.fullmatch(r"https://127\.0\.0\.1:([1-9][0-9]{0,4})", server)
        if (view["current-context"] == context["name"] == cluster["name"] == user["name"] == CONTEXT
                and context["context"]["cluster"] == context["context"]["user"] == CONTEXT
                and set(config) == {"server", "certificate-authority-data"} and config["certificate-authority-data"]
                and set(user["user"]) == {"client-certificate-data", "client-key-data"}
                and all(user["user"].values()) and match and int(match[1]) <= 65535):
            return server
    except (KeyError, TypeError, ValueError):
        pass
    raise TrialError("Expected the dedicated local kind context with its loopback HTTPS server.")


class LocalKind:
    def __init__(self, cache):
        self.cache = cache
        self.server = None

    @staticmethod
    def _stamp():
        info = CONFIG.stat()
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns

    def _command(self, *args, body=None):
        if self._stamp() != self.config_stat:
            raise TrialError("The dedicated kubeconfig changed during the trial.")
        command = ["kubectl", "--kubeconfig", str(CONFIG), "--cache-dir", self.cache, "--request-timeout=5s"]
        if self.server:
            command.extend(["--context", CONTEXT, "--server", self.server])
        result = subprocess.run([*command, *args], input=json.dumps(body) if body is not None else "",
                                text=True, capture_output=True, start_new_session=True, timeout=15,
                                env={"PATH": os.environ["PATH"], "HOME": self.cache, "KUBECTL_KUBERC": "false"})
        if result.returncode:
            # Do not forward kubectl diagnostics, config contents or object data into task receipts.
            reason = next((code for code in ("Conflict", "AlreadyExists", "Forbidden", "NotFound")
                           if f"({code})" in result.stderr), "request failed")
            raise TrialError(f"kubectl {args[0]} stopped ({reason}).")
        return result.stdout

    def connect(self, image):
        self.config_stat = self._stamp()
        view = json.loads(self._command("config", "view", "--minify", "-o", "json"))
        self.server = local_server(view)
        nodes = self.request("/api/v1/nodes")["items"]
        if len(nodes) != 1 or nodes[0]["metadata"]["name"] != NODE:
            raise TrialError("Unexpected node inventory for the local trial cluster.")
        node = nodes[0]
        status = node["status"]
        if (node["metadata"]["labels"].get("kubernetes.io/hostname") != NODE
                or node["spec"].get("unschedulable") or node["metadata"].get("deletionTimestamp")
                or not any(c["type"] == "Ready" and c["status"] == "True" for c in status["conditions"])):
            raise TrialError("The dedicated trial node is unavailable.")
        if not any(image in item["names"] for item in status.get("images", [])):
            raise TrialError("The pinned smoke image is absent from the node cache.")
        return {"context": CONTEXT, "server": self.server, "node": NODE, "imageCached": True}

    def request(self, path, method="get", body=None):
        if not self.server or method not in ("get", "create", "delete"):
            raise TrialError("The local target must be verified before use.")
        if method == "create":
            meta = body["metadata"]
            if not ((path == "/api/v1/namespaces" and body["kind"] == "Namespace"
                     and re.fullmatch(TRIAL_NAME, meta["name"]))
                    or (body["kind"] == "Job" and re.fullmatch(TRIAL_NAME, meta["namespace"])
                        and path == "/apis/batch/v1/namespaces/" + meta["namespace"] + "/jobs")):
                raise TrialError("Only trial namespaces and their smoke Jobs can be created.")
        if method == "delete":
            conditions = (body or {}).get("preconditions", {})
            if (not re.fullmatch("/api/v1/namespaces/" + TRIAL_NAME, path)
                    or not conditions.get("uid") or not conditions.get("resourceVersion")):
                raise TrialError("Only a conditional delete of a trial namespace is allowed.")
        args = ["-f", "-"] if body is not None else []
        return json.loads(self._command(method, "--raw=" + path, *args, body=body))

    def check_inventory(self, namespace):
        """Refuse a cascading delete if anything outside the trial appeared in this namespace."""
        kinds = set(self._command("api-resources", "--namespaced", "--verbs=list", "-o", "name").split())
        # The lifecycle checks Jobs and Pods separately by UID. Kubernetes creates events.
        if not {"pods", "jobs.batch", "secrets", "configmaps", "serviceaccounts"} <= kinds:
            raise TrialError("Incomplete discovery of namespaced resources.")
        kinds -= {"pods", "jobs.batch", "events", "events.events.k8s.io"}
        names = self._command("get", ",".join(sorted(kinds)), "--namespace", namespace, "-o", "name")
        unexpected = set(names.split()) - {"serviceaccount/default", "configmap/kube-root-ca.crt"}
        if unexpected:
            raise TrialError("Unexpected resources in the trial namespace. Inspect before cleanup.")
