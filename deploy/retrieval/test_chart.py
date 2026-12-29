"""Render project retrieval locally with Helm and synthetic resource names."""

import json
import os
import subprocess
import unittest
from pathlib import Path

import yaml

CHART = Path(__file__).resolve().parent / "chart"
IMAGE = "registry.example.org:5000/team/retrieval@sha256:" + "a" * 64
BASE = {"enabled": True, "image": IMAGE, "existingSecret": "project-access"}
PVC = {"claimName": "encoder-weights"}
REMOTE = {"url": "http://bge.models.svc:8080/v1/embeddings", "revision": "model-r1"}
PREFIX = "HYBRIDTEAM_RETRIEVAL_"


class RetrievalChartTest(unittest.TestCase):
    def render(self, values, namespace="project-a", *, invalid=False):
        output = subprocess.run(
            ["helm", "template", "preview", str(CHART), "--namespace", namespace,
             "--kube-version", "1.30.0", "--values", "-"],
            input=json.dumps(values), text=True, capture_output=True, check=False,
            env={"PATH": os.environ["PATH"], "HOME": "/nonexistent", "KUBECONFIG": os.devnull},
        )
        if invalid:
            self.assertNotEqual(output.returncode, 0, output.stdout)
            return
        self.assertEqual(output.returncode, 0, output.stderr)
        return [doc for doc in yaml.safe_load_all(output.stdout) if doc]

    def workload(self, values, namespace="project-a"):
        docs = self.render({**BASE, **values}, namespace)
        self.assertCountEqual([d["kind"] for d in docs], ["Service", "Deployment"])
        for doc in docs:
            self.assertEqual(doc["metadata"]["namespace"], namespace)
            self.assertEqual(doc["metadata"]["name"], "hybridteam-retrieval")
        specs = {doc["kind"]: doc["spec"] for doc in docs}
        service, deployment = specs["Service"], specs["Deployment"]
        template = deployment["template"]
        self.assertEqual(service["type"], "ClusterIP")
        self.assertEqual(service["ports"], [{"name": "http", "port": 8080, "targetPort": "http"}])
        self.assertEqual(service["selector"], deployment["selector"]["matchLabels"])
        self.assertEqual(service["selector"], template["metadata"]["labels"])
        self.assertEqual(deployment["replicas"], 1)
        pod = template["spec"]
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertTrue(pod["securityContext"]["runAsNonRoot"])
        self.assertNotIn("initContainers", pod)
        container, = pod["containers"]
        self.assertEqual(container["image"], IMAGE)
        self.assertEqual(container["ports"], [{"name": "http", "containerPort": 8080}])
        self.assertTrue(container["securityContext"]["readOnlyRootFilesystem"])
        self.assertFalse(container["securityContext"]["allowPrivilegeEscalation"])
        self.assertEqual(container["securityContext"]["capabilities"]["drop"], ["ALL"])
        for probe in ("startupProbe", "readinessProbe", "livenessProbe"):
            self.assertEqual(container[probe]["httpGet"], {"path": "/healthz", "port": "http"})
        env = {v["name"].removeprefix(PREFIX): v for v in container["env"]}
        self.assertEqual(env["PROJECT"]["valueFrom"], {"fieldRef": {"fieldPath": "metadata.namespace"}})
        self.assertEqual(env["TOKEN"]["valueFrom"]["secretKeyRef"], {"name": "project-access", "key": "token"})
        self.assertNotIn("value", env["TOKEN"])
        return pod, container, env

    def test_opt_in(self):
        self.assertEqual(self.render({}), [])

    def test_local_mount_and_resource_overrides(self):
        resources = {"limits": {"cpu": "2500m", "memory": "6Gi"}, "requests": {"cpu": "1", "memory": "2Gi"}}
        for model in ("intfloat/multilingual-e5-small", "BAAI/bge-m3"):
            with self.subTest(model=model):
                pod, container, env = self.workload({"local": {**PVC, "model": model}, "resources": resources})
                self.assertEqual(container["resources"], resources)
                self.assertEqual(set(env), {"TOKEN", "PROJECT", "MODEL", "MODEL_DIR"})
                self.assertEqual(env["MODEL"]["value"], model)
                self.assertEqual(env["MODEL_DIR"]["value"], "/models")
                self.assertEqual(container["volumeMounts"], [{"name": "model", "mountPath": "/models", "readOnly": True}])
                self.assertEqual(pod["volumes"], [{"name": "model", "persistentVolumeClaim": {**PVC, "readOnly": True}}])

    def test_internal_embedding_endpoint_with_optional_distinct_token(self):
        for config in (REMOTE, {**REMOTE, "url": "https://bge.models.svc.cluster.local/v1/embeddings",
                                "existingSecret": "provider-access"}):
            with self.subTest(config=config):
                pod, container, env = self.workload({"embeddings": config}, "project-b")
                self.assertNotIn("volumes", pod)
                self.assertNotIn("volumeMounts", container)
                self.assertNotIn("MODEL_DIR", env)
                self.assertEqual(env["MODEL"]["value"], "BAAI/bge-m3")
                self.assertEqual(env["EMBEDDINGS_URL"]["value"], config["url"])
                self.assertEqual(env["MODEL_REVISION"]["value"], config["revision"])
                if "existingSecret" in config:
                    token = env["EMBEDDINGS_TOKEN"]
                    self.assertNotIn("value", token)
                    self.assertEqual(token["valueFrom"]["secretKeyRef"], {"name": "provider-access", "key": "token"})
                else:
                    self.assertNotIn("EMBEDDINGS_TOKEN", env)

    def test_rejects_unsafe_or_incomplete_configuration(self):
        for override in (
            {"image": ""}, {"image": "registry.example.org/team/retrieval:latest"}, {"image": IMAGE[:-1]},
            {"existingSecret": ""}, {"token": "forbidden"}, {"project": "different"},
            {"local": {}}, {"local": {**PVC, "model": "unknown"}}, {"embeddings": REMOTE},
            {"embeddings": {"existingSecret": "unused"}}, {"resources": {"limits": {"memory": None}}},
        ):
            with self.subTest(override=override):
                self.render({**BASE, "local": PVC, **override}, invalid=True)

    def test_rejects_invalid_provider(self):
        for override in (
            {"revision": ""}, {"revision": "latest"}, {"existingSecret": "project-access"},
            {"url": "http://models.example.org/v1/embeddings"}, {"url": "http://bge.ml.svc.external/v1/embeddings"},
            {"url": "http://user@bge.ml.svc/v1/embeddings"}, {"url": "http://bge.ml.svc:65536/v1/embeddings"},
            {"url": REMOTE["url"] + "?extra=1"}, {"url": "http://bge.ml.svc/v1/chat"},
        ):
            with self.subTest(override=override):
                self.render({**BASE, "embeddings": {**REMOTE, **override}}, invalid=True)


if __name__ == "__main__":
    unittest.main()
