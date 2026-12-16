"""Compare two local HybridTeam catalog renders without a cluster or a values file."""

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import NamedTuple

import yaml

CHART = Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog"
RBAC = "rbac.authorization.k8s.io"
ADMISSION = "admissionregistration.k8s.io"
CLUSTER = {
    RBAC: {"ClusterRole", "ClusterRoleBinding"},
    ADMISSION: {"ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding"},
}
NAMESPACED = {
    "": {"ConfigMap", "Secret", "Service", "ServiceAccount"},
    "apps": {"Deployment"},
    RBAC: {"Role", "RoleBinding"},
    "api.kagent.dev": {"Agent", "AgentTemplate", "ModelConfig", "RemoteMCPServer"},
    "hybridteam.local": {"CatalogEntry"},
    "networking.k8s.io": {"NetworkPolicy"},
}


class Key(NamedTuple):
    group: str
    kind: str
    namespace: str
    name: str


def inventory(manifest, release_namespace):
    """Index metadata only. Reject new kinds until their scope has been checked."""
    result = set()
    try:
        for doc in yaml.safe_load_all(manifest):
            if doc is None:
                continue
            api, kind, meta = doc["apiVersion"], doc["kind"], doc["metadata"]
            name, namespace = meta["name"], meta.get("namespace", "")
            if not all(isinstance(s, str) and s.strip() for s in (api, kind, name)):
                raise ValueError("Invalid API version, kind or name")
            if not isinstance(namespace, str):
                raise TypeError("Invalid namespace")
            group, _, version = api.rpartition("/")
            if not version or (not group and api != "v1"):
                raise ValueError("Invalid API version")
            if kind in NAMESPACED.get(group, ()):
                namespace = namespace or release_namespace
            elif kind not in CLUSTER.get(group, ()) or namespace:
                raise ValueError("Unverified resource scope")
            key = Key(group, kind, namespace, name)
            if key in result:
                raise ValueError("Duplicate identity within a release")
            result.add(key)
    except (yaml.YAMLError, KeyError, TypeError, AttributeError):
        raise ValueError("Cannot read resource metadata") from None
    if not result:
        raise ValueError("Empty release inventory")
    return result


def render(chart, release, enabled):
    namespace = f"system-{release}"
    values = f"workflow.enabled={str(enabled).lower()},workflow.projectNamespace=project-{release}"
    run = subprocess.run(
        [os.environ.get("HELM", "helm"), "template", release, str(chart),
         "--namespace", namespace, "--kube-version", "1.30.0", "--set", values],
        env={**os.environ, "KUBECONFIG": os.devnull}, capture_output=True, text=True, timeout=60, check=False,
    )
    if run.returncode:
        raise ValueError("Local Helm render failed")
    return inventory(run.stdout, namespace)


def compare(left, right):
    if not left or not right:
        raise ValueError("Both inventories must be nonempty")
    shared = sorted(left & right)
    return {
        "alpha": len(left), "beta": len(right), "collisions": len(shared),
        "shared": [key._asdict() for key in shared],
    }


def check(chart):
    if not (chart.is_dir() or chart.is_file() and chart.suffix == ".tgz"):
        raise ValueError("Specify a local chart directory or .tgz")
    alpha, beta = (render(chart, name, True) for name in ("alpha", "beta"))
    left = {k for k in alpha if k.namespace == "project-alpha"}
    right = {k for k in beta if k.namespace == "project-beta"}
    project = compare(left, right)
    # Prove the control exercises real same-name resources in distinct namespaces.
    project["sameNamePairs"] = len({k._replace(namespace="project-beta") for k in left} & right)
    if not project["sameNamePairs"]:
        raise ValueError("Negative control lacks a same-name project pair")
    return {
        "workflow": compare(alpha, beta),
        "workflowOff": compare(render(chart, "alpha", False), render(chart, "beta", False)),
        "projectControl": project,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chart", type=Path, default=CHART)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--require-disjoint", action="store_true", help="Exit 1 on shared identities in either mode")
    args = parser.parse_args(argv)
    try:
        result = check(args.chart.resolve())
    except (ValueError, OSError, subprocess.SubprocessError):
        # Template output and parser diagnostics may include Secret data.
        print("Check local chart, Helm and resource identities. No valid comparison.", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2, sort_keys=True))
    else:
        for mode, pair in result.items():
            print(f"{mode}  alpha={pair['alpha']}  beta={pair['beta']}  shared={pair['collisions']}")
            if "sameNamePairs" in pair:
                print(f"   Same group, kind and name in separate project namespaces: {pair['sameNamePairs']}")
            for key in sorted(pair["shared"], key=lambda x: (x["namespace"], x["kind"], x["name"])):
                print("  ", key["namespace"] or "(cluster)", key["group"] or "(core)", key["kind"], key["name"])
    shared = any(pair["collisions"] for pair in result.values())
    if shared and not args.json:
        print("Shared-cluster installation blocked by overlapping release ownership.")
    return int(args.require_disjoint and shared)


if __name__ == "__main__":
    raise SystemExit(main())
