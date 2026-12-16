"""Compare two local Factory chart renders. Target identities are synthetic fixtures."""

import os
import subprocess
import sys
import unittest
from collections import Counter
from copy import deepcopy
from pathlib import Path
from typing import NamedTuple

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_release_scope as scope
from check_release_scope import Key

FACTORY = Path(__file__).resolve().parents[1] / "deploy/ai-factory"


class Render(NamedTuple):
    targets: list
    project: str
    keys: set
    crds: list
    specs: dict

    def reader(self):
        entry = self.specs["CatalogEntry", self.project, "ci-summarizer"]
        namespace, name = entry["settings"]["projectAgent"].split("/")
        return Key("api.kagent.dev", "Agent", namespace, name)


def render(workload, component):
    namespace = component["targetNamespace"]
    values = component["values"]
    run = subprocess.run(
        [os.environ.get("HELM", "helm"), "template", component["releaseName"], str(scope.CHART),
         "--namespace", namespace, "--kube-version", "1.37.0", "--include-crds", "-f", "-"],
        input=yaml.safe_dump(values), env={**os.environ, "KUBECONFIG": os.devnull},
        capture_output=True, text=True, timeout=60, check=False,
    )
    if run.returncode:
        raise ValueError("Local Blueprint chart render failed")

    # Factory includes CRDs. Account for those separately without widening the checker's allowlist.
    identities, crds, specs = [], [], {}
    try:
        for doc in yaml.safe_load_all(run.stdout):
            if doc is None:
                continue
            api, kind, meta = doc["apiVersion"], doc["kind"], doc["metadata"]
            if (api, kind) == ("apiextensions.k8s.io/v1", "CustomResourceDefinition"):
                crds.append(meta["name"])
                continue
            identity = {k: meta[k] for k in ("name", "namespace") if k in meta}
            identities.append({"apiVersion": api, "kind": kind, "metadata": identity})
            if kind in {"CatalogEntry", "Deployment", "Agent", "AgentTemplate", "ModelConfig", "RemoteMCPServer"}:
                specs[kind, meta.get("namespace", namespace), meta["name"]] = doc["spec"]
    except yaml.YAMLError:
        raise ValueError("Invalid Helm output") from None
    keys = scope.inventory(yaml.safe_dump_all(identities), namespace)
    return Render(workload["targetClusters"], values["workflow"]["projectNamespace"], keys, crds, specs)


def overlaps(left, right, bindings):
    """Compare only inside the same modeled API resource store. A selector is not proof of identity."""
    def clusters(rendered):
        if not rendered.targets or any(not bindings.get(t) for t in rendered.targets):
            raise ValueError("Unresolved target")
        return {bindings[t] for t in rendered.targets}

    common = clusters(left) & clusters(right)
    return {cluster: scope.compare(left.keys, right.keys)["collisions"] for cluster in common}


class BlueprintIsolationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        workload = yaml.safe_load((FACTORY / "aiworkloads/hybridteam-project.yaml").read_text())
        if workload["kind"] != "AIWorkload" or workload["spec"].get("componentValues"):
            raise ValueError("Expected the project AIWorkload with unmodified Blueprint values")
        cls.workload = workload["spec"]
        ref = cls.workload["source"]["blueprint"]
        path = FACTORY / "blueprints" / f"{ref['name']}-{ref['version']}.yaml"
        cls.blueprint = yaml.safe_load(path.read_text())
        cls.component, = cls.blueprint["spec"]["components"]
        cls.left = render(cls.workload, cls.component)

        # Second installation, in memory only. Keep the component release and namespace fixed.
        other = deepcopy(cls.component)
        other["values"]["workflow"].update(
            projectNamespace="trial-beta",
            ollamaURL="http://model.trial-beta.svc.cluster.local:11435",
            compatibleAPIBase="http://model.trial-beta.svc.cluster.local:11435/v1",
        )
        cls.right = render({**cls.workload, "targetClusters": ["trial-downstream"]}, other)

    def test_factory_path_and_separate_crd_inventory(self):
        chart = yaml.safe_load((scope.CHART / "Chart.yaml").read_text())
        repo = yaml.safe_load((FACTORY / "repositories/hybridteam-catalog-clusterrepo.yaml").read_text())
        ref = self.workload["source"]["blueprint"]
        self.assertEqual(self.workload["source"]["sourceType"], "Blueprint")
        self.assertEqual(self.workload["deployStrategy"], "FleetBundle")
        self.assertEqual(self.left.targets, ["local"])
        self.assertEqual(self.blueprint["kind"], "Blueprint")
        self.assertEqual(self.blueprint["metadata"]["labels"]["ai-factory.suse.com/blueprint-name"], ref["name"])
        self.assertEqual(self.blueprint["spec"]["version"], ref["version"])
        self.assertEqual(self.component["chartRepo"], repo["metadata"]["name"])
        self.assertEqual(self.component["chartName"], chart["name"])
        self.assertEqual(self.component["chartVersion"], chart["version"])
        self.assertEqual(chart["version"], ref["version"])
        self.assertEqual(self.component["targetNamespace"], self.workload["targetNamespace"])
        self.assertEqual((self.component["releaseName"], self.component["targetNamespace"]),
                         ("hybridteam-catalog", "hybridteam-system"))
        for item in (self.left, self.right):
            self.assertEqual(len(item.keys), 85)
            self.assertCountEqual(item.crds, ["catalogentries.hybridteam.local", "engineeringtasks.hybridteam.local"])

    def test_different_targets_require_distinct_cluster_identities(self):
        bindings = {"local": "cluster-a", "trial-downstream": "cluster-b"}
        self.assertEqual(overlaps(self.left, self.right, bindings), {})
        aliases = dict.fromkeys(bindings, "cluster-a")
        self.assertEqual(overlaps(self.left, self.right, aliases), {"cluster-a": 33})
        both = self.right._replace(targets=["trial-downstream", "local"])
        self.assertEqual(overlaps(self.left, both, bindings), {"cluster-a": 33})
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            overlaps(self.left, self.right, {"local": "cluster-a"})
        with self.assertRaisesRegex(ValueError, "Unresolved"):
            overlaps(self.left, self.right._replace(targets=[]), bindings)

    def test_project_only_comparison_misses_33_same_target_overlaps(self):
        a, b = self.left, self.right
        left, right = ({k for k in item.keys if k.namespace == item.project} for item in (a, b))
        self.assertEqual((len(left), len(right)), (52, 52))
        self.assertEqual(scope.compare(left, right)["collisions"], 0)
        self.assertEqual({k._replace(namespace=b.project) for k in left}, right)
        shared = scope.compare(a.keys, b.keys)["shared"]
        self.assertEqual(Counter(k["namespace"] for k in shared), {"": 13, "kagent": 15, "hybridteam-system": 5})

    def test_same_runtime_identity_would_route_to_two_project_services(self):
        for item in (self.left, self.right):
            reader = item.reader()
            self.assertEqual(reader, Key("api.kagent.dev", "Agent", "kagent", "hybridteam-ci-reader"))
            agent = item.specs[reader.kind, reader.namespace, reader.name]
            self.assertEqual(agent["harnessRef"]["name"], "kagent-default")
            template = item.specs["AgentTemplate", reader.namespace, agent["template"]["ref"]["name"]]
            ref = template["tools"][0]["mcp"]["server"]
            self.assertEqual((ref["kind"], ref.get("namespace", reader.namespace), ref["name"]),
                             ("RemoteMCPServer", "kagent", "hybridteam-ci-report"))
            server = item.specs[ref["kind"], reader.namespace, ref["name"]]
            self.assertEqual(server["url"], f"http://hybridteam-ci-connector.{item.project}.svc.cluster.local:8080/mcp")
            self.assertIn(Key("", "Service", item.project, "hybridteam-ci-connector"), item.keys)
            secret = server["headersFrom"][0]["valueFrom"]
            self.assertEqual((secret["type"], secret["name"]), ("Secret", "hybridteam-ci-access"))
            self.assertIn(Key("", secret["type"], reader.namespace, secret["name"]), item.keys)

    def test_renaming_only_colliding_metadata_leaves_a_cross_project_reference(self):
        a, b = self.left, self.right
        renamed = {k._replace(name="beta-" + k.name) if k in a.keys else k for k in b.keys}
        self.assertEqual(len(renamed), len(b.keys))
        self.assertEqual(scope.compare(a.keys, renamed)["collisions"], 0)
        self.assertNotIn(b.reader(), renamed)
        self.assertIn(b.reader(), a.keys)

    def test_model_routes_can_change_but_dependencies_are_still_external(self):
        for item, service, namespace in ((self.left, "hybridteam-ollama", "kagent"),
                                         (self.right, "model", "trial-beta")):
            base = f"http://{service}.{namespace}.svc.cluster.local:11435"
            controller = item.specs["Deployment", "hybridteam-system", "hybridteam-catalog-workflow"]
            env = {v["name"]: v["value"] for v in controller["template"]["spec"]["containers"][0]["env"]}
            self.assertEqual(env["PROJECT_NAMESPACE"], item.project)
            self.assertEqual(env["ORGANIZATIONAL_MEMORY"], "true")
            self.assertEqual(env["OLLAMA_URL"], base)
            model = item.specs["ModelConfig", "kagent", "hybridteam-engineering-compatible"]
            self.assertEqual(model["openAI"]["baseUrl"], base + "/v1")
            self.assertNotIn(Key("", "Service", namespace, service), item.keys)
            supplied = item.specs["AgentTemplate", "kagent", "hybridteam-ci-supplied"]
            self.assertEqual(supplied["modelConfig"]["name"], "default-model-config")
            self.assertNotIn(Key("api.kagent.dev", "ModelConfig", "kagent", "default-model-config"), item.keys)
            harness = item.specs["CatalogEntry", item.project, "kagent-default"]["settings"]
            self.assertEqual((harness["harnessRef"], harness["workerPool"]), ("kagent/kagent-default",) * 2)


if __name__ == "__main__":
    unittest.main()
