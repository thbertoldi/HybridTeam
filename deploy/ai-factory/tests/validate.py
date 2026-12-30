#!/usr/bin/env python3
"""Validate the HybridTeam AI Factory deploy inputs.

Checks, in order:
  1. Blueprint objects against the staged SUSE AI Factory Blueprint CRD.
  2. Blueprint naming/labels and chartRepo references.
  3. Pinned chart versions with the real charts (helm show chart).
  4. Actual helm template renders with the values embedded in each Blueprint.
  5. An HTTP Helm repository round trip for hybridteam-catalog.
  6. Optional server-side dry-run on a disposable Kubernetes context.

No cluster is modified. Server-side dry-run only validates admission.
"""

import argparse
import hashlib
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "tools"))
from serve_charts import resources as chart_repository_resources

AI_FACTORY = ROOT / "deploy" / "ai-factory"
STAGED = ROOT / ".upstream-work"
HELM = os.getenv("HELM") or (str(STAGED / "helm3") if (STAGED / "helm3").is_file() else "helm")
CRD_DIR = Path(os.getenv("AIF_CRD_DIR") or STAGED / "aif/charts/aif-operator/crds")
FACTORY_REV = "f018b7618828d4010e16f7a8bc8aef8b503a0e1e"
SCHEMAS = {
    "blueprints": "a0cc63093483649be00a870d259bac83f66c6e10814e969a7fc77d0d7eda8dfe",
    "blueprintcatalogs": "188e6e280d3d5694563b6aa0c489c6fe3abfc50fe0d43cd6da526b1868be844c",
}
EXPECTED = {
    "hybridteam-catalog": "0.3.9",
    "kagent": "1.0.1",
    "kagent-crds": "1.0.1",
    "substrate": "1.0.0",
    "substrate-atelet": "1.0.0",
    "substrate-crds": "1.0.0",
}

failures = []
blocked = []


def fail(message):
    failures.append(message)
    print(f"FAIL: {message}")


def block(message):
    blocked.append(message)
    print(f"BLOCKED: {message}")


def run(cmd, **kwargs):
    return subprocess.run(cmd, text=True, capture_output=True, **kwargs)


def load_documents(path):
    return [doc for doc in yaml.safe_load_all(path.read_text()) if doc]


def release_schema(resource):
    filename = f"ai-factory.suse.com_{resource}.yaml"
    path = CRD_DIR / filename
    if path.is_file():
        data = path.read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/SUSE/aif/{FACTORY_REV}/charts/aif-operator/crds/{filename}"
        with urllib.request.urlopen(url, timeout=20) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != SCHEMAS[resource]:
        raise ValueError(f"Unexpected {filename} digest for AI Factory 2.4.0")
    return yaml.safe_load(data)["spec"]["versions"][0]["schema"]["openAPIV3Schema"]


def check_schema(value, schema, path, errors):
    if not isinstance(schema, dict):
        return
    if schema.get("x-kubernetes-preserve-unknown-fields"):
        return
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            errors.append(f"{path}: expected object")
            return
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required property {key!r}")
        properties = schema.get("properties", {})
        for key, item in value.items():
            if key in properties:
                check_schema(item, properties[key], f"{path}.{key}", errors)
    elif kind == "array":
        if not isinstance(value, list):
            errors.append(f"{path}: expected array")
            return
        if len(value) < schema.get("minItems", 0):
            errors.append(f"{path}: fewer than {schema['minItems']} items")
        if isinstance(schema.get("items"), dict):
            for index, item in enumerate(value):
                check_schema(item, schema["items"], f"{path}[{index}]", errors)
    elif kind == "string":
        if not isinstance(value, str):
            errors.append(f"{path}: expected string")
            return
        if "enum" in schema and value not in schema["enum"]:
            errors.append(f"{path}: {value!r} not in {schema['enum']}")
        if "pattern" in schema and re.fullmatch(schema["pattern"], value) is None:
            errors.append(f"{path}: {value!r} does not match {schema['pattern']}")
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: shorter than {schema['minLength']}")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append(f"{path}: longer than {schema['maxLength']}")
    elif kind == "integer":
        if not isinstance(value, int) or isinstance(value, bool):
            errors.append(f"{path}: expected integer")
    elif kind == "boolean":
        if not isinstance(value, bool):
            errors.append(f"{path}: expected boolean")


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def load_clusterrepos():
    repos = {}
    for path in sorted((AI_FACTORY / "repositories").glob("*.yaml")):
        for doc in load_documents(path):
            if doc.get("kind") == "ClusterRepo":
                repos[doc["metadata"]["name"]] = doc.get("spec", {}).get("url", "")
    return repos


def chart_ref(repo_url, chart_name):
    if repo_url.startswith("oci://"):
        return f"{repo_url.rstrip('/')}/{chart_name}"
    return None


def find_catalog_chart(args, version=None):
    if version is not None and version != EXPECTED["hybridteam-catalog"]:
        releases = AI_FACTORY / "releases"
        # Only the distribution omits the archive directory. A missing package
        # in a checkout or a partial archive set must still block validation.
        if not releases.exists() and not (ROOT / ".git").exists():
            return None
        return releases / f"hybridteam-catalog-{version}.tgz"
    if args.catalog_chart:
        return Path(args.catalog_chart).expanduser().resolve()
    return ROOT / "charts" / "hybridteam-catalog"


def validate_blueprints(args):
    try:
        schema = release_schema("blueprints")
        catalog_schema = release_schema("blueprintcatalogs")
    except (OSError, ValueError) as exc:
        block(f"Unable to verify AI Factory release schemas: {exc}")
        return [], {}
    repos = load_clusterrepos()
    blueprints = []

    for path in sorted((AI_FACTORY / "blueprints").glob("*.yaml")):
        docs = load_documents(path)
        if len(docs) != 1 or docs[0].get("kind") != "Blueprint":
            fail(f"{path.name}: expected exactly one Blueprint document")
            continue
        bp = docs[0]
        blueprints.append(bp)

        errors = []
        check_schema(bp, schema, path.name, errors)
        for error in errors:
            fail(error)
        if errors:
            continue

        spec = bp["spec"]
        expected_name = f"{slug(spec['displayName'])}-{spec['version'].replace('.', '-')}"
        labels = bp["metadata"].get("labels", {})
        if bp["metadata"]["name"] != expected_name:
            fail(f"{path.name}: metadata.name {bp['metadata']['name']!r} != {expected_name!r}")
        if labels.get("ai-factory.suse.com/blueprint-name") != slug(spec["displayName"]):
            fail(f"{path.name}: blueprint-name label does not match displayName")
        if labels.get("ai-factory.suse.com/blueprint-version") != spec["version"]:
            fail(f"{path.name}: blueprint-version label does not match spec.version")
        if labels.get("ai-factory.suse.com/catalog") != "hybridteam":
            fail(f"{path.name}: catalog provenance label must be hybridteam")

        for component in spec["components"]:
            chart = component["chartName"]
            version = component["chartVersion"]
            if component["chartRepo"] not in repos:
                fail(f"{path.name}: chartRepo {component['chartRepo']!r} has no ClusterRepo")
            expected = spec["version"] if chart == "hybridteam-catalog" else EXPECTED.get(chart)
            if version != expected:
                fail(f"{path.name}: {chart} pinned to {version}, expected {expected}")

    expected_catalog_url = "http://hybridteam-charts.hybridteam-charts.svc"
    if repos.get("hybridteam-catalog") != expected_catalog_url:
        fail(f"hybridteam-catalog ClusterRepo must default to {expected_catalog_url}")

    if (AI_FACTORY / "catalogs").exists():
        blueprint_names = {
            bp["metadata"]["labels"]["ai-factory.suse.com/blueprint-name"] for bp in blueprints
        }
        for path in sorted((AI_FACTORY / "catalogs").glob("*.yaml")):
            for catalog in load_documents(path):
                if catalog.get("kind") != "BlueprintCatalog":
                    fail(f"{path.name}: expected a BlueprintCatalog document")
                    continue
                errors = []
                check_schema(catalog, catalog_schema, path.name, errors)
                for error in errors:
                    fail(error)
                for member in catalog.get("spec", {}).get("blueprints", []):
                    if member.get("name") not in blueprint_names:
                        fail(f"{path.name}: catalog member {member.get('name')!r} has no Blueprint")

    return blueprints, repos


def validate_pins(repos, args):
    seen = set()
    for path in sorted((AI_FACTORY / "blueprints").glob("*.yaml")):
        for bp in load_documents(path):
            for component in bp["spec"]["components"]:
                key = (component["chartRepo"], component["chartName"], component["chartVersion"])
                if key in seen:
                    continue
                seen.add(key)
                repo, chart, version = key
                if repo == "hybridteam-catalog":
                    catalog = find_catalog_chart(args, version)
                    if catalog is None:
                        print(f"SKIP: historical {chart} {version} pin omitted from distribution")
                        continue
                    if not catalog.exists():
                        block(f"catalog chart missing at {catalog}")
                        continue
                    result = run([HELM, "show", "chart", str(catalog)])
                else:
                    ref = chart_ref(repos[repo], chart)
                    if ref is None:
                        fail(f"{chart}: unsupported non-OCI repo {repo!r} for version check")
                        continue
                    result = run([HELM, "show", "chart", ref, "--version", version])
                if result.returncode != 0:
                    fail(f"{chart} {version}: helm show chart failed: {result.stderr.strip()}")
                    continue
                found = re.search(r"^version:\s*(\S+)\s*$", result.stdout, re.MULTILINE)
                if not found or found.group(1) != version:
                    fail(f"{chart}: chart reports {found.group(1) if found else 'no version'}, expected {version}")
                else:
                    print(f"PASS: {chart} chart version {version}")


def render_component(component, repos, args):
    chart = component["chartName"]
    version = component["chartVersion"]
    namespace = component["targetNamespace"]
    release = component.get("releaseName", chart)
    values = component.get("values") or {}

    if component["chartRepo"] == "hybridteam-catalog":
        catalog = find_catalog_chart(args, version)
        if catalog is None:
            print(f"SKIP: historical {chart} {version} render omitted from distribution")
            return
        if not catalog.exists():
            block(f"{chart}: catalog chart missing at {catalog}")
            return
        chart_source = str(catalog)
        version_args = []
    else:
        ref = chart_ref(repos[component["chartRepo"]], chart)
        if ref is None:
            fail(f"{chart}: unsupported non-OCI repo {component['chartRepo']!r}")
            return
        chart_source = ref
        version_args = ["--version", version]

    with tempfile.TemporaryDirectory() as tmp:
        values_path = Path(tmp) / "values.yaml"
        values_path.write_text(yaml.safe_dump(values, sort_keys=True))
        result = run(
            [
                HELM,
                "template",
                release,
                chart_source,
                "--namespace",
                namespace,
                "--kube-version",
                "1.37.0",
                "--include-crds",
                "-f",
                str(values_path),
                *version_args,
            ]
        )
    if result.returncode != 0:
        fail(f"{chart}: helm template failed: {result.stderr.strip()}")
        return
    resources = len(re.findall(r"^kind:\s+", result.stdout, re.MULTILINE))
    print(f"PASS: {chart} {version} rendered {resources} resources in {namespace}")


def validate_renders(repos, args):
    for path in sorted((AI_FACTORY / "blueprints").glob("*.yaml")):
        for bp in load_documents(path):
            for component in bp["spec"]["components"]:
                render_component(component, repos, args)


def validate_lint(args):
    charts = [find_catalog_chart(args), ROOT / "charts" / "hybridteam-rancher"]
    for chart in charts:
        if not (chart / "Chart.yaml").exists():
            block(f"chart missing at {chart}; cannot lint")
            continue
        result = run([HELM, "lint", "--strict", str(chart)])
        if result.returncode != 0:
            fail(f"helm lint --strict {chart.name} failed: {(result.stdout + result.stderr).strip()}")
        else:
            print(f"PASS: helm lint --strict {chart.relative_to(ROOT)}")


def validate_local_repo(args):
    catalog = find_catalog_chart(args)
    if not (catalog / "Chart.yaml").exists():
        block(f"catalog chart missing at {catalog}; cannot exercise the HTTP chart repository")
        return

    rancher = ROOT / "charts" / "hybridteam-rancher"
    if not (rancher / "Chart.yaml").exists():
        block(f"optional Rancher chart missing at {rancher}")
        return
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp) / "repo"
        repo.mkdir()
        try:
            chart_repository_resources(repo, catalog_chart=catalog, helm=HELM)
        except (ValueError, OSError, subprocess.CalledProcessError) as exc:
            fail(f"packaging the cluster chart repository failed: {exc}")
            return

        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        server = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(port), "--bind", "127.0.0.1"],
            cwd=repo,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            url = f"http://127.0.0.1:{port}"
            for _ in range(50):
                try:
                    urllib.request.urlopen(f"{url}/index.yaml", timeout=1).read()
                    break
                except Exception:
                    time.sleep(0.1)
            else:
                fail("local HTTP chart repository did not start")
                return
            pull_dir = Path(tmp) / "pull"
            pull_dir.mkdir()
            index = load_documents(repo / "index.yaml")[0]["entries"]
            for chart, entry in ((name, release) for name, releases in index.items() for release in releases):
                version = entry["version"]
                namespace = "cattle-ui-plugin-system" if chart == rancher.name else "hybridteam-system"
                result = run([HELM, "pull", chart, "--repo", url, "--version", version, "-d", str(pull_dir)])
                if result.returncode != 0:
                    fail(f"helm pull {chart} from local HTTP repo failed: {result.stderr.strip()}")
                    return
                package = pull_dir / f"{chart}-{version}.tgz"
                if not package.is_file():
                    fail(f"local HTTP repo did not return {package.name}")
                    return
                if hashlib.sha256(package.read_bytes()).hexdigest() != entry["digest"]:
                    fail(f"digest mismatch for {package.name}")
                    return
                result = run([HELM, "template", chart, str(package), "--namespace", namespace, "--include-crds"])
                if result.returncode != 0:
                    fail(f"rendering pulled {package.name} failed: {result.stderr.strip()}")
                    return
            print(f"PASS: local HTTP chart repository served and rendered both product charts ({url})")
        finally:
            server.terminate()
            server.wait(timeout=5)


def validate_server_dry_run(args):
    if not args.kube_context:
        print("SKIP: server-side dry-run (pass --kube-context to enable)")
        return
    objects = sorted((AI_FACTORY / "blueprints").glob("*.yaml")) + sorted(
        (AI_FACTORY / "aiworkloads").glob("*.yaml")
    )
    cmd = ["kubectl", "--context", args.kube_context, "apply", "--dry-run=server"]
    for path in objects:
        cmd.extend(["-f", str(path)])
    result = run(cmd)
    if result.returncode != 0:
        fail(f"server-side dry-run failed: {result.stderr.strip()}")
    else:
        print(f"PASS: server-side dry-run accepted {len(objects)} objects on {args.kube_context}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog-chart", help="path to the hybridteam-catalog chart (default: charts/hybridteam-catalog)")
    parser.add_argument("--kube-context", help="disposable context for server-side dry-run")
    parser.add_argument("--skip-render", action="store_true")
    parser.add_argument("--skip-local-repo", action="store_true")
    parser.add_argument("--skip-lint", action="store_true")
    parser.add_argument("--skip-pins", action="store_true")
    parser.add_argument("--skip-schema", action="store_true")
    args = parser.parse_args()

    if not args.skip_schema:
        _, repos = validate_blueprints(args)
        if repos:
            if not args.skip_pins:
                validate_pins(repos, args)
            if not args.skip_render:
                validate_renders(repos, args)
    if not args.skip_lint:
        validate_lint(args)
    if not args.skip_local_repo:
        validate_local_repo(args)
    validate_server_dry_run(args)

    if failures:
        print(f"\n{len(failures)} failure(s)")
        return 1
    if blocked:
        print(f"\n{len(blocked)} blocked check(s); see BLOCKED lines")
        return 2
    print("\nPASS: all checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
