# /// script
# requires-python = ">=3.10"
# dependencies = ["PyYAML>=6,<7", "jsonschema>=4.18,<5"]
# ///
"""Inspect HybridTeam packages and render the supported subset for a local kagent lab."""

import argparse
import hashlib
import re
import sys
from pathlib import Path

import jsonschema
import yaml

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = ROOT / "schemas/agent-package-v1alpha1.json"
KUBE_NAME = r"[a-z0-9](?:[-a-z0-9]*[a-z0-9])?"


def asset_text(directory, asset):
    relative = Path(asset["path"])
    if relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"Expected a relative asset path: {relative}")
    path = (directory / relative).resolve()
    if not path.is_relative_to(directory.resolve()):
        raise ValueError(f"Asset outside package: {relative}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != asset["sha256"]:
        raise ValueError(f"Digest mismatch: {relative}")
    return data.decode("utf-8")


def read_package(manifest):
    manifest_bytes = manifest.read_bytes()
    package = yaml.safe_load(manifest_bytes)
    jsonschema.validate(package, yaml.safe_load(SCHEMA.read_text()))
    directory = manifest.parent
    if (directory.parent.name, directory.name) != (package["name"], package["version"]):
        raise ValueError(f"Package identity disagrees with directory: {manifest}")
    agent = yaml.safe_load(asset_text(directory, package["definition"]))
    if not isinstance(agent, dict) or agent.get("component_type") != "Agent" or agent.get("id") != package["name"]:
        raise ValueError("Expected an Agent definition with the package name as its id")
    skills = []
    for skill in package["skills"]:
        content = asset_text(directory, skill)
        first, delimiter, remainder = content.partition("---\n")
        header, end, body = remainder.partition("\n---\n")
        if first or not delimiter or not end:
            raise ValueError(f"Missing skill front matter: {skill['path']}")
        meta = yaml.safe_load(header)
        if (not isinstance(meta, dict) or meta.get("name") != Path(skill["path"]).parent.name
                or not meta.get("description") or not body.strip()):
            raise ValueError(f"Invalid skill metadata or instructions: {skill['path']}")
        skills.append((meta["name"], body.strip()))
    return package, agent, skills, hashlib.sha256(manifest_bytes).hexdigest()


def render(package, agent, skills, manifest_digest, args):
    allowed = {"agentspec_version", "component_type", "id", "name", "description", "llm_config", "system_prompt", "tools"}
    if (agent.keys() - allowed or agent.get("agentspec_version") != "25.4.1"
            or agent.get("tools") != [] or agent.get("llm_config") != {"$component_ref": "team-model"}):
        raise ValueError("The lab adapter supports Agent Spec 25.4.1, team-model, and an empty tool list")
    for field in ("name", "description", "system_prompt"):
        if not isinstance(agent.get(field), str) or not agent[field].strip():
            raise ValueError(f"Missing agent text: {field}")
    for name in (args.namespace, args.model_config, args.harness):
        if not re.fullmatch(KUBE_NAME, name) or len(name) > 63:
            raise ValueError(f"Expected a Kubernetes DNS label: {name}")
    prompt = "\n\n".join([agent["system_prompt"], *(f"{name}\n{body}" for name, body in skills)])
    name = package["name"] + "-v" + package["version"].replace(".", "-")
    metadata = {
        "name": name,
        "namespace": args.namespace,
        "labels": {"app.kubernetes.io/part-of": "hybridteam", "app.kubernetes.io/version": package["version"]},
        "annotations": {
            "hybridteam.local/package-sha256": manifest_digest,
            "hybridteam.local/definition-sha256": package["definition"]["sha256"],
        },
    }
    def resource(kind, spec):
        return {"apiVersion": "api.kagent.dev/v1alpha3", "kind": kind, "metadata": metadata, "spec": spec}
    return yaml.safe_dump_all([
        resource("AgentTemplate", {"description": agent["description"], "modelConfig": {"name": args.model_config},
                                   "systemPrompt": prompt}),
        resource("Agent", {"template": {"ref": {"name": name}}, "harnessRef": {"name": args.harness}}),
    ], sort_keys=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=ROOT / "catalog")
    commands = parser.add_subparsers(dest="command", required=True)
    listing = commands.add_parser("list")
    listing.add_argument("--task")
    commands.add_parser("verify")
    deployment = commands.add_parser("render-kagent", help="Render manifests for a development sandbox")
    deployment.add_argument("package", help="name@version")
    deployment.add_argument("--namespace", default="kagent")
    deployment.add_argument("--model-config", default="default-model-config")
    deployment.add_argument("--harness", default="kagent-default")
    args = parser.parse_args()
    manifests = sorted(args.catalog.glob("*/*/package.yaml"))
    if args.catalog != ROOT / "catalog" and not args.catalog.is_dir():
        parser.error(f"Catalog directory does not exist: {args.catalog}")
    if not manifests and args.command == "verify":
        print("0 packages")
        return
    try:
        for path in manifests:
            package, agent, skills, manifest_digest = read_package(path)
            label = f"{package['name']}@{package['version']}"
            if args.command == "render-kagent":
                if args.package == label:
                    print(render(package, agent, skills, manifest_digest, args), end="")
                    return
            elif args.command == "verify":
                print(f"Verified {label}")
            elif args.task is None or args.task in package["tasks"]:
                print(f"{label}\t{package['stage']}\t{package['owner']}\t{', '.join(package['tasks'])}")
        if args.command == "render-kagent":
            parser.error(f"Unknown package: {args.package}")
    except (ValueError, OSError, yaml.YAMLError, jsonschema.ValidationError) as exc:
        parser.exit(1, f"Catalog error: {exc}\n")


if __name__ == "__main__":
    main()
