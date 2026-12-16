"""Compare Studio's project calls after synthetic credential issuance, entirely in memory."""

import json
import os
import tempfile
import unittest
from functools import partial
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from hybridteam_workspace.app import create_app
from hybridteam_workspace.automation import Scheduler
from hybridteam_workspace.rancher import VERSION, Rancher
from hybridteam_workspace.store import Store

ORIGIN = "https://studio.invalid"
OWNER = "trial-user-17"
LOGIN = {"username": "display-alias", "password": "fixture"}
TASK = {"key": "00000000-0000-4000-8000-000000000001", "request": "Explain cursor pagination"}


class Project:
    """One fixture principal with explicit grants in alpha and none in beta."""

    def __init__(self, route):
        self.route = route
        self.host = route + ".invalid"
        self.prefix = "/k8s/clusters/trial/apis" if route == "proxy" else "/apis"
        self.token = "fixture-" + route
        self.owner = OWNER
        self.grants = {
            ("list", "engineeringtasks", None),
            ("create", "engineeringtasks", None),
            ("list", "catalogentries", None),
            ("patch", "catalogentries", "guide"),
        }
        self.manage_connections = False
        self.tasks = []

    def allowed(self, attrs):
        if attrs["namespace"] != "alpha" or attrs.get("subresource"):
            return False
        operation = attrs["verb"], attrs["resource"], attrs.get("name")
        if attrs["group"] == "workspace.hybridteam.local":
            return self.manage_connections and operation == ("manage", "connections", None)
        return attrs["group"] == "hybridteam.local" and operation in self.grants

    def respond(self, request):
        path = request.url.path
        if request.url.host != self.host or not path.startswith(self.prefix + "/"):
            raise AssertionError(f"Unexpected endpoint: {request.url}")
        if "cookie" in request.headers or request.headers.get("authorization") != "Bearer " + self.token:
            return httpx.Response(401)
        path = path.removeprefix(self.prefix)
        if request.method == "POST" and path == "/authentication.k8s.io/v1/selfsubjectreviews":
            user = {"username": self.owner, "groups": ["system:authenticated"]}
            return httpx.Response(201, json={"status": {"userInfo": user}})
        if request.method == "POST" and path == "/authorization.k8s.io/v1/selfsubjectaccessreviews":
            attrs = json.loads(request.content)["spec"]["resourceAttributes"]
            return httpx.Response(201, json={"status": {"allowed": self.allowed(attrs)}})

        # Enforce grants at the resource too, independently of any earlier Studio capability hint.
        root = "/hybridteam.local/v1alpha1/namespaces/alpha/"
        if path not in (root + "engineeringtasks", root + "catalogentries"):
            raise AssertionError(f"Unexpected resource: {path}")
        resource = path.removeprefix(root)
        verb = {"GET": "list", "POST": "create"}[request.method]
        if (verb, resource, None) not in self.grants:
            return httpx.Response(403)
        if resource == "catalogentries":
            entry = {
                "metadata": {
                    "name": "guide", "namespace": "alpha", "uid": "c1", "generation": 1, "resourceVersion": "2",
                },
                "spec": {"category": "Skill", "version": "1.0.0"},
            }
            return httpx.Response(200, json={"items": [entry]})
        if verb == "list":
            return httpx.Response(200, json={"items": self.tasks})
        task = json.loads(request.content)
        if task["metadata"]["namespace"] != "alpha" or task["spec"]["requestedBy"] != self.owner:
            return httpx.Response(403)
        task["metadata"].update(uid="t1", generation=1, creationTimestamp="2026-01-01T00:00:00Z")
        self.tasks.append(task)
        return httpx.Response(201, json=task)


class StandaloneTrial(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Network forbidden")))
        self.enterContext(patch.dict(os.environ, {"KUBECONFIG": os.devnull, "TMPDIR": "/tmp"}, clear=True))
        self.enterContext(patch("hybridteam_workspace.app.Scheduler.serve"))

    def project_client(self, project, namespace):
        transport = httpx.MockTransport(project.respond)
        with patch.object(httpx, "Client", partial(httpx.Client, transport=transport)):
            client = Rancher("https://" + project.host, "trial", namespace, None)
        self.addCleanup(client.http.close)
        if project.route == "direct":
            # Test-only seam. Keep the real identity, RBAC, request and error handling methods.
            client.apis = "/apis"
            client.project = f"/apis/{VERSION}/namespaces/{namespace}"
        return client

    def studio(self, project, namespace="alpha"):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "static").mkdir()
        sites = folder / "sites.json"
        sites.write_text('{"sites":[]}')
        env = {
            "HT_CLUSTER": "trial", "HT_NAMESPACE": namespace, "HT_ORIGIN": ORIGIN,
            "HT_RANCHER_API": "https://" + project.host, "HT_DATA": str(folder),
            "HT_STATIC": str(folder / "static"), "HT_SOURCES": str(sites),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
        }
        client = self.project_client(project, namespace)
        # Both paths start with a distinct pre-issued fixture credential. No provider is simulated.
        self.enterContext(patch.object(client, "login", return_value=project.token))
        with patch.dict(os.environ, env), patch("hybridteam_workspace.app.Rancher", return_value=client):
            app = create_app()
        return self.enterContext(TestClient(
            app, base_url=ORIGIN, headers={"Origin": ORIGIN, "X-HybridTeam-Workspace": "1"}
        ))

    def exercise(self, route):
        project = Project(route)
        studio = self.studio(project)
        self.assertEqual(studio.get("/api/tasks").status_code, 401)
        self.assertEqual(studio.post("/api/login", json=LOGIN).json(), {"owner": OWNER})
        session = studio.get("/api/session").json()
        self.assertEqual(
            (session["namespace"], session["owner"], session["display"]),
            ("alpha", OWNER, LOGIN["username"]),
        )
        self.assertTrue(session["author"])
        access = studio.get("/api/access").json()
        self.assertFalse(access["effective"]["Review catalog revisions"])
        catalog = studio.get("/api/catalog").json()
        self.assertEqual([item["name"] for item in catalog], ["guide"])
        self.assertEqual(studio.get("/api/catalog/guide/access").json(), {"canEdit": True, "canReview": False})
        created = studio.post("/api/tasks", json=TASK)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["spec"]["requestedBy"], OWNER)
        self.assertEqual(created.json()["spec"]["action"], "elicit")

        # Supply a retained receipt. No controller, model or executor runs.
        project.tasks[0]["status"] = {
            "phase": "Succeeded", "observedGeneration": 1,
            "run": {"taskId": "trial", "usage": {"inputTokens": 7}},
        }
        tasks = studio.get("/api/tasks").json()
        receipts = studio.get("/api/usage").json()["receipts"]
        self.assertEqual((tasks[0]["owner"], tasks[0]["hasRun"]), (OWNER, True))
        self.assertEqual((receipts[0]["task"], receipts[0]["inputTokens"]), ("studio-" + TASK["key"], 7))

        project.grants.remove(("create", "engineeringtasks", None))
        another = {**TASK, "key": "00000000-0000-4000-8000-000000000002"}
        self.assertEqual(studio.post("/api/tasks", json=another).status_code, 403)
        self.assertEqual(len(project.tasks), 1)
        self.assertFalse(studio.get("/api/session").json()["author"])
        project.grants.remove(("list", "engineeringtasks", None))
        self.assertEqual(studio.get("/api/tasks").status_code, 403)
        self.assertFalse(studio.get("/api/session").json()["readTasks"])
        self.assertEqual(studio.get("/api/catalog").json(), catalog)
        project.grants.clear()
        self.assertEqual(studio.get("/api/session").status_code, 403)
        project.token = "rotated"
        self.assertEqual(studio.get("/api/session").status_code, 401)
        return access, catalog, tasks, receipts

    def test_same_project_results_and_denials_after_grant_changes(self):
        self.assertEqual(self.exercise("proxy"), self.exercise("direct"))

    def test_unrelated_namespace_and_system_identity_are_denied(self):
        for route in ("proxy", "direct"):
            with self.subTest(route=route):
                project = Project(route)
                other = self.studio(project, "beta")
                self.assertEqual(other.post("/api/login", json=LOGIN).status_code, 403)
                self.assertEqual(other.get("/api/session").status_code, 401)
                project.owner = "system:serviceaccount:alpha:runner"
                self.assertEqual(self.studio(project).post("/api/login", json=LOGIN).status_code, 403)

    def test_existing_proxy_schedule_stops_after_loss_of_connection_rights(self):
        project = Project("proxy")
        project.token = "fixture-delegation"
        project.manage_connections = True
        client = self.project_client(project, "alpha")
        self.assertTrue(client.manages_sources(project.token))
        folder = self.enterContext(tempfile.TemporaryDirectory())
        store = Store(folder, Fernet.generate_key(), "trial/alpha")
        sources = Mock()
        scheduler = Scheduler(store, client, sources)
        with store.db(write=True) as db:
            db.execute(
                """INSERT INTO automations(id,name,owner,kind,target,minutes,snapshot,enabled,next_due,credential,expires)
                   VALUES('rule','Sync',?,'sync','tracker',1,'{}',1,9999999999,?,9999999999)""",
                (OWNER, store.encrypt(project.token)),
            )
        scheduler.queue_now("rule", OWNER)
        project.manage_connections = False
        scheduler.step()
        sources.sync.assert_not_called()
        rule = scheduler.rule("rule", OWNER)
        self.assertEqual((rule["enabled"], rule["credential"]), (0, None))
        self.assertEqual(store.one("SELECT state FROM occurrences")["state"], "Needs authorization")
