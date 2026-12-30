"""Render a cluster-internal Helm repository for the HybridTeam pilot."""

import argparse
import base64
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
NAME = "hybridteam-charts"


def resources(directory, catalog_chart=None, helm="helm", *, legacy_catalogs=()):
    if any(directory.iterdir()):
        raise ValueError("Use an empty directory to avoid publishing stale charts")
    charts = ROOT / "charts"
    # Older Blueprints may need an explicit migration path. Never advertise the
    # entire unscanned archive to new projects.
    for version in legacy_catalogs:
        if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
            raise ValueError("Use a legacy catalog version such as 0.3.8")
        archive = ROOT / "deploy" / "ai-factory" / "releases" / f"hybridteam-catalog-{version}.tgz"
        if archive.is_symlink() or not archive.is_file():
            raise ValueError(f"Legacy catalog {version} is unavailable. Use the full Git checkout for migration.")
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
        # Keep one worker within the memory limit regardless of node CPU count.
        "command": ["/bin/sh", "-ec"],
        "args": [(
            "cat > /run/nginx.conf <<'EOF'\n"
            "worker_processes 1;\n"
            "error_log stderr;\n"
            "events { worker_connections 128; }\n"
            "http {\n"
            "    access_log /dev/stdout;\n"
            "    default_type application/octet-stream;\n"
            "    server { listen 8080; root /usr/share/nginx/html; }\n"
            "}\n"
            "EOF\n"
            "exec nginx -e stderr -c /run/nginx.conf -g 'daemon off;'"
        )],
        "ports": [{"name": "http", "containerPort": 8080}],
        "readinessProbe": {"httpGet": {"path": "/index.yaml", "port": "http"}},
        "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}},
        "resources": {"requests": {"cpu": "5m", "memory": "8Mi"}, "limits": {"memory": "32Mi"}},
        "volumeMounts": [{"name": "charts", "mountPath": "/usr/share/nginx/html", "readOnly": True},
                         {"name": "run", "mountPath": "/run"},
                         {"name": "tmp", "mountPath": "/var/lib/nginx/tmp"}],
    }
    pod = {
        "automountServiceAccountToken": False,
        "securityContext": {"runAsNonRoot": True, "runAsUser": 65532, "runAsGroup": 65532, "fsGroup": 65532,
                            "seccompProfile": {"type": "RuntimeDefault"}},
        "containers": [container],
        "volumes": [{"name": "charts", "configMap": {"name": NAME}},
                    {"name": "run", "emptyDir": {"sizeLimit": "1Mi"}},
                    {"name": "tmp", "emptyDir": {"sizeLimit": "8Mi"}}],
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
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--legacy-catalog", action="append", default=[], metavar="VERSION",
                        help="Include one historical catalog from Git for migration. Repeat for each required version.")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        items = resources(Path(tmp), legacy_catalogs=args.legacy_catalog)
        print(json.dumps({"apiVersion": "v1", "kind": "List", "items": items}, indent=2))
