"""Render a cluster-internal Helm repository for the HybridTeam pilot."""

import base64
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

import yaml


ROOT = Path(__file__).resolve().parents[1]
NAME = "hybridteam-charts"


def resources(directory, catalog_chart=None, helm="helm"):
    charts = ROOT / "charts"
    # Previous Blueprint versions still resolve the chart named in their spec.
    for archive in (ROOT / "deploy" / "ai-factory" / "releases").glob("*.tgz"):
        shutil.copyfile(archive, directory / archive.name)
    for chart in (catalog_chart or charts / "hybridteam-catalog", charts / "hybridteam-rancher"):
        subprocess.run([helm, "package", str(chart), "-d", str(directory)], check=True, stdout=subprocess.DEVNULL)
    subprocess.run([helm, "repo", "index", str(directory)], check=True)
    blobs = {f.name: base64.b64encode(f.read_bytes()).decode() for f in sorted(directory.iterdir())}
    if sum(map(len, blobs.values())) > 900_000:
        raise ValueError("Charts have outgrown the pilot ConfigMap. Use a private Helm repository.")
    digest = hashlib.sha256(json.dumps(blobs, sort_keys=True).encode()).hexdigest()
    meta = {"name": NAME, "namespace": NAME}
    labels = {"app.kubernetes.io/name": NAME}
    image = yaml.safe_load((charts / "hybridteam-rancher" / "values.yaml").read_text())["image"]
    container = {
        "name": "repository", "image": image,
        "command": ["nginx", "-g", "daemon off;"],
        "ports": [{"name": "http", "containerPort": 8080}],
        "readinessProbe": {"httpGet": {"path": "/index.yaml", "port": "http"}},
        "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}},
        "resources": {"requests": {"cpu": "5m", "memory": "8Mi"}, "limits": {"memory": "32Mi"}},
        "volumeMounts": [{"name": "charts", "mountPath": "/usr/share/nginx/html", "readOnly": True},
                         {"name": "tmp", "mountPath": "/tmp"}],
    }
    pod = {
        "automountServiceAccountToken": False,
        "securityContext": {"runAsNonRoot": True, "runAsUser": 101, "runAsGroup": 101, "fsGroup": 101,
                            "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [container],
        "volumes": [{"name": "charts", "configMap": {"name": NAME}}, {"name": "tmp", "emptyDir": {"sizeLimit": "8Mi"}}],
    }
    return [
        {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": NAME}},
        {"apiVersion": "v1", "kind": "ConfigMap", "metadata": meta, "binaryData": blobs},
        {"apiVersion": "apps/v1", "kind": "Deployment", "metadata": meta,
         "spec": {"selector": {"matchLabels": labels}, "template": {
             "metadata": {"labels": labels, "annotations": {"hybridteam.local/chart-digest": digest}}, "spec": pod}}},
        {"apiVersion": "v1", "kind": "Service", "metadata": meta,
         "spec": {"selector": labels, "ports": [{"name": "http", "port": 80, "targetPort": "http"}]}},
    ]


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps({"apiVersion": "v1", "kind": "List", "items": resources(Path(tmp))}, indent=2))
