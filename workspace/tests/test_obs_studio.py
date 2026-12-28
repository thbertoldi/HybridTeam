"""Exercise Studio login, catalog checks and a public read with two in-memory services."""

import os
import tempfile
import unittest
from copy import deepcopy
from functools import partial
from pathlib import Path
from unittest.mock import patch

import httpx
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from hybridteam_workspace import obs_mcp
from hybridteam_workspace.app import create_app
from hybridteam_workspace.component_review import GUARD
from hybridteam_workspace.rancher import Rancher

if __package__:
    from .test_obs_mcp import TARGET, XML, history
    from .test_operation_grants import fixture
else:
    from test_obs_mcp import TARGET, XML, history
    from test_operation_grants import fixture

ORIGIN = "https://studio.invalid"
LOGIN = {"username": "display-name", "password": "unused"}
REGISTRATION = "/api/catalog/registration"
PLAN = "/api/catalog/result/obs-plan"
READ = "/api/catalog/result/obs-read"
SNAPSHOT = {"uid": "fixture-result", "revision": "20", "generation": 1}


class StudioObsTest(unittest.TestCase):
    def setUp(self):
        self.enterContext(
            patch("socket.socket.connect", side_effect=AssertionError("No network"))
        )
        self.enterContext(patch("hybridteam_workspace.app.Scheduler.serve"))
        self.enterContext(
            patch.dict(os.environ, {"KUBECONFIG": os.devnull}, clear=True)
        )
        self.descriptor = obs_mcp.tools_list()["tools"][0]
        self.project = fixture(TARGET, self.descriptor)
        self.records = self.project.entries
        self.principal = self.project.principal
        self.guard = True
        self.catalog_status = 200
        self.fetches = 0
        self.revoke_at = None
        self.destination = []
        self.payload = history()
        adapter = partial(obs_mcp.call_tool, transport=httpx.MockTransport(self.obs))
        self.enterContext(patch.object(obs_mcp, "call_tool", adapter))

    def obs(self, request):
        self.destination.append(request)
        return httpx.Response(200, content=self.payload, headers=XML)

    def rancher(self, request):
        path = request.url.path
        self.assertEqual(request.url.host, "rancher.invalid")
        if path == "/v3-public/localProviders/local":
            return httpx.Response(200, json={"token": "private-fixture-token"})
        self.assertEqual(
            request.headers.get("authorization"), "Bearer private-fixture-token"
        )
        if path.endswith("/selfsubjectreviews"):
            identity = {"username": self.principal, "groups": ["system:authenticated"]}
            return httpx.Response(201, json={"status": {"userInfo": identity}})
        if path.endswith("/selfsubjectaccessreviews"):
            return httpx.Response(201, json={"status": {"allowed": True}})
        self.assertEqual(request.method, "GET")
        meta = {
            "name": GUARD,
            "generation": 1,
            "resourceVersion": "7",
            "uid": "review-guard",
        }
        if path.endswith("/validatingadmissionpolicies/" + GUARD):
            rule = {
                "resources": ["catalogentries", "catalogentries/status"],
                "operations": ["UPDATE"],
                "apiGroups": ["hybridteam.local"],
                "apiVersions": ["v1alpha1"],
            }
            policy = {
                "failurePolicy": "Fail",
                "matchConstraints": {"resourceRules": [rule]},
            }
            return httpx.Response(
                200,
                json={
                    "metadata": meta,
                    "spec": policy,
                    "status": {"observedGeneration": 1},
                },
            )
        if path.endswith("/validatingadmissionpolicybindings/" + GUARD):
            spec = {
                "policyName": GUARD,
                "validationActions": ["Deny"] if self.guard else ["Warn"],
            }
            return httpx.Response(200, json={"metadata": meta, "spec": spec})
        self.assertEqual(
            path,
            "/k8s/clusters/lab/apis/hybridteam.local/v1alpha1/namespaces/engineering/catalogentries",
        )
        self.fetches += 1
        if self.fetches == self.revoke_at:
            self.records["grant"]["spec"]["enabled"] = False
        return httpx.Response(
            self.catalog_status, json={"items": list(self.records.values())}
        )

    def studio(self, gateway="https://gateway.example/mcp"):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (folder / "static").mkdir()
        (folder / "sites.json").write_text('{"sites":[]}')
        env = {
            "HT_CLUSTER": "lab",
            "HT_NAMESPACE": "engineering",
            "HT_ORIGIN": ORIGIN,
            "HT_RANCHER_API": "https://rancher.invalid",
            "HT_DATA": str(folder),
            "HT_STATIC": str(folder / "static"),
            "HT_SOURCES": str(folder / "sites.json"),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
        }
        if gateway is not None:
            env["HT_OBS_MCP_GATEWAY"] = gateway
        transport = httpx.MockTransport(self.rancher)
        with patch.object(httpx, "Client", partial(httpx.Client, transport=transport)):
            rancher = Rancher(env["HT_RANCHER_API"], "lab", "engineering", None)
        with (
            patch.dict(os.environ, env),
            patch("hybridteam_workspace.app.Rancher", return_value=rancher),
        ):
            app = create_app()
        return self.enterContext(
            TestClient(
                app,
                base_url=ORIGIN,
                headers={"Origin": ORIGIN, "X-HybridTeam-Workspace": "1"},
            )
        )

    def login(self, studio):
        login = studio.post("/api/login", json=LOGIN)
        self.assertEqual(login.json(), {"owner": "engineer"})

    def preview(self, studio):
        response = studio.post(PLAN, json=SNAPSHOT)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        record = response.json()
        plan_id = record.pop("planId")
        self.assertRegex(plan_id, "^[0-9a-f]{64}$")
        self.assertEqual(
            record,
            {
                "operation": obs_mcp.NAME,
                "destination": obs_mcp.ORIGIN,
                "target": TARGET,
            },
        )
        return {**SNAPSHOT, "planId": plan_id}

    def test_preview_then_one_anonymous_get(self):
        studio = self.studio()
        self.login(studio)
        self.assertTrue(studio.get(REGISTRATION).json()["obsReadEnabled"])
        read = self.preview(studio)
        self.assertFalse(self.destination)
        self.assertEqual(self.fetches, 1)
        response = studio.post(READ, json=read)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(
            response.json(),
            {
                "status": "succeeded",
                "evidence": "finished_job",
                "target": TARGET,
                "finishedAtUnix": 1795024327,
            },
        )
        self.assertEqual(self.fetches, 3)
        (request,) = self.destination
        self.assertEqual(request.method, "GET")
        self.assertEqual(request.url.host, "api.opensuse.org")
        self.assertFalse(
            {"cookie", "authorization", "proxy-authorization"} & set(request.headers)
        )

    def test_disabled_without_a_trusted_https_gateway(self):
        for gateway in (
            None,
            "http://gateway.example/mcp",
            obs_mcp.ORIGIN,
            "https://u@gateway.example/mcp",
            "https://gateway.example/mcp?x=y",
        ):
            with self.subTest(gateway=gateway):
                studio = self.studio(gateway)
                self.login(studio)
                self.assertFalse(studio.get(REGISTRATION).json()["obsReadEnabled"])
                self.assertEqual(studio.post(PLAN, json=SNAPSHOT).status_code, 404)
                self.assertEqual(
                    studio.post(
                        READ, json={**SNAPSHOT, "planId": "a" * 64}
                    ).status_code,
                    404,
                )
        self.assertFalse(self.fetches)
        self.assertFalse(self.destination)

    def test_session_origin_headers_and_only_snapshot_fields_allowed(self):
        studio = self.studio()
        self.assertEqual(studio.post(PLAN, json=SNAPSHOT).status_code, 401)
        self.login(studio)
        read = self.preview(studio)
        for path, body in ((PLAN, SNAPSHOT), (READ, read)):
            for headers in (
                {"origin": "https://elsewhere.invalid"},
                {"x-hybridteam-workspace": "0"},
            ):
                self.assertEqual(
                    studio.post(path, headers=headers, json=body).status_code, 403
                )
            for field in (
                "target",
                "destination",
                "endpoint",
                "subject",
                "tool",
                "arguments",
            ):
                self.assertEqual(
                    studio.post(path, json={**body, field: "other"}).status_code, 422
                )
        self.assertEqual(studio.post(READ, json=SNAPSHOT).status_code, 422)
        self.assertEqual(
            studio.post(PLAN, json={**SNAPSHOT, "generation": True}).status_code, 422
        )
        self.assertEqual(
            studio.post(READ, json={**read, "planId": "0" * 64}).status_code, 409
        )
        self.login(studio)
        self.assertEqual(studio.post(READ, json=read).status_code, 409)
        self.assertFalse(self.destination)

    def test_revoke_immediately_before_io(self):
        studio = self.studio()
        self.login(studio)
        read = self.preview(studio)
        self.revoke_at = self.fetches + 2
        self.assertEqual(studio.post(READ, json=read).status_code, 403)
        self.assertEqual(self.fetches, self.revoke_at)
        self.assertFalse(self.destination)

    def test_destination_change_blocks_the_handler(self):
        studio = self.studio()
        self.login(studio)
        read = self.preview(studio)
        with patch.object(obs_mcp, "ORIGIN", "https://other.invalid"):
            self.assertEqual(studio.post(READ, json=read).status_code, 409)
        self.assertFalse(self.destination)

    def test_identity_review_guard_and_list_access_are_rechecked(self):
        studio = self.studio()
        self.login(studio)
        read = self.preview(studio)
        self.principal = "another-user"
        self.assertEqual(studio.post(READ, json=read).status_code, 403)
        self.principal = "engineer"
        self.guard = False
        self.assertEqual(studio.post(READ, json=read).status_code, 409)
        self.guard = True
        self.catalog_status = 403
        self.assertEqual(studio.post(READ, json=read).status_code, 403)
        self.catalog_status = 200
        self.records["grant"]["status"]["observedGeneration"] = 2
        self.assertEqual(studio.post(READ, json=read).status_code, 403)
        self.assertFalse(self.destination)

    def test_catalog_replacements_and_descriptor_change_require_fresh_preview(self):
        studio = self.studio()
        self.login(studio)
        read = self.preview(studio)
        original = deepcopy(self.records)
        for name in ("gateway", "grant", "result"):
            self.records = deepcopy(original)
            self.records[name]["metadata"]["uid"] += "-new"
            self.assertEqual(studio.post(READ, json=read).status_code, 409)
        self.records = deepcopy(original)
        self.records["grant"]["spec"]["settings"]["resourceName"] = "not JSON"
        self.assertEqual(studio.post(PLAN, json=SNAPSHOT).status_code, 403)
        self.records = deepcopy(original)
        changed = deepcopy(self.descriptor)
        changed["inputSchema"]["properties"]["package"]["pattern"] = "different"
        with patch.object(obs_mcp, "tools_list", return_value={"tools": [changed]}):
            self.assertEqual(studio.post(READ, json=read).status_code, 403)
            self.records = fixture(TARGET, changed).entries
            self.assertEqual(studio.post(READ, json=read).status_code, 409)
        self.assertFalse(self.destination)

    def test_mismatch_receipt_omits_unverified_details(self):
        studio = self.studio()
        self.login(studio)
        read = self.preview(studio)
        self.payload = history().replace(b"a" * 32, b"b" * 32)
        self.assertEqual(
            studio.post(READ, json=read).json(),
            {"status": "unknown", "reason": "revision_mismatch"},
        )
        self.assertEqual(len(self.destination), 1)
