"""Open one host loopback port to a verified task Pod, independent of personal kubectl settings."""

import base64
import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager
from pathlib import Path

from lab.followup_cluster import NAME, Cluster, ClusterError, require

READY_TIMEOUT = 10
STOP_TIMEOUT = 2


def _config(cluster, path):
    ca = cluster.ca.read_bytes()
    require(hashlib.sha256(ca).hexdigest() == cluster.ca_digest, "tunnel")
    ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT).load_verify_locations(cadata=ca.decode("ascii"))
    # Use exactly the checked bytes, even if the CA file is replaced before kubectl starts.
    data = {
        "apiVersion": "v1", "kind": "Config", "current-context": "task",
        "contexts": [{"name": "task", "context": {
            "cluster": "task", "namespace": cluster.namespace, "user": "dispatcher",
        }}],
        "clusters": [{"name": "task", "cluster": {
            "server": cluster.server, "certificate-authority-data": base64.b64encode(ca).decode("ascii"),
        }}],
        "users": [{"name": "dispatcher", "user": {"tokenFile": str(cluster.token)}}],
    }
    with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as stream:
        json.dump(data, stream)


def _stop(process):
    try:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=STOP_TIMEOUT)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=STOP_TIMEOUT)
    finally:
        process.stdout.close()


def _drain(stream):
    # Discard per-connection output so a full pipe cannot stall forwarding.
    while stream.read(65536):
        pass


def executable():
    kubectl = shutil.which("kubectl", path="/usr/local/bin:/usr/bin:/bin")
    require(kubectl, "tunnel")
    return kubectl


def preflight(api):
    """Check the local client and channel grants before claiming a delivery."""
    executable()
    for verb in ("get", "create"):
        attrs = {"namespace": api.cluster.namespace, "group": "", "resource": "pods",
                 "subresource": "portforward", "verb": verb}
        review = api.request("POST", "/apis/authorization.k8s.io/v1/selfsubjectaccessreviews", {
            "apiVersion": "authorization.k8s.io/v1", "kind": "SelfSubjectAccessReview",
            "spec": {"resourceAttributes": attrs},
        })
        status = review.get("status", {})
        require(status.get("allowed") is True and not status.get("denied"), "permission")


def _start(resources, cluster, pod_name):
    require(NAME.fullmatch(pod_name) and NAME.fullmatch(cluster.namespace)
            and cluster.server.startswith("https://") and cluster.token.is_absolute(), "tunnel")
    kubectl = executable()
    home = resources.enter_context(tempfile.TemporaryDirectory(prefix="cth-tunnel-", dir="/tmp"))
    config = Path(home) / "kubeconfig"
    _config(cluster, config)
    command = [
        kubectl, "--kubeconfig", str(config), "--cache-dir", str(Path(home) / "cache"),
        "--namespace", cluster.namespace, "port-forward", "--address", "127.0.0.1", f"pod/{pod_name}", ":9471",
    ]
    env = {"HOME": home, "TMPDIR": home, "PATH": "", "KUBERC": "off", "KUBECTL_KUBERC": "false"}
    reader = resources.enter_context(ThreadPoolExecutor(max_workers=1))
    process = subprocess.Popen(command, env=env, cwd=home, start_new_session=True,
                               stdin=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdout=subprocess.PIPE)
    # Stop the child before joining the reader, including on a partial line or a timeout.
    resources.callback(_stop, process)
    line = reader.submit(process.stdout.readline, 96).result(timeout=READY_TIMEOUT)
    match = re.fullmatch(rb"Forwarding from 127\.0\.0\.1:([1-9][0-9]{0,4}) -> 9471\n", line)
    require(match and int(match[1]) <= 65535 and process.poll() is None, "tunnel")
    reader.submit(_drain, process.stdout)
    return int(match[1])


@contextmanager
def tunnel(cluster: Cluster, pod_name: str):
    """Yield kubectl's ephemeral port. Preserve errors from the caller's authenticated exchange."""
    resources = ExitStack()
    try:
        try:
            port = _start(resources, cluster, pod_name)
        except (OSError, ValueError, TypeError, RuntimeError, subprocess.SubprocessError):
            raise ClusterError("tunnel") from None
        yield port
    finally:
        try:
            resources.close()
        except (OSError, RuntimeError, subprocess.SubprocessError):
            raise ClusterError("tunnel") from None
