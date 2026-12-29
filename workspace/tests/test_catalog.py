"""Registration, revision and governance contracts for the Task Studio catalog."""

import json
import os
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace.catalog import Draft, catalog_router, prepare, summarize
from hybridteam_workspace.delivery_inputs import delivery_inputs, digest, skill_sent


def record(name, spec):
    return {
        "apiVersion": "hybridteam.local/v1alpha1",
        "kind": "CatalogEntry",
        "metadata": {
            "name": name,
            "namespace": "project",
            "uid": "uid-" + name,
            "generation": 1,
            "resourceVersion": "10",
        },
        "spec": spec,
    }


def skill():
    return {
        "kind": "skill",
        "name": "audience-guide",
        "displayName": "Guide for maintainers",
        "version": "1",
        "capabilities": ["docs.write"],
        "settings": {
            "instructions": "Describe the supported interface.\nUse one minimal example."
        },
    }


def snapshot(e):
    return {k: e[k] for k in ("uid", "revision", "generation")}


class CatalogTests(unittest.TestCase):
    def test_skill_limit_measures_utf8_and_preserves_the_entire_text(self):
        body = skill()
        text = "é\t\n" * 65536
        self.assertEqual(len(text.encode()), 256 * 1024)
        body["settings"]["instructions"] = text
        self.rancher.call.return_value = record(body["name"], prepare(Draft(**body), {}))
        created = self.client.post("/api/catalog", json=body)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(self.rancher.call.call_args.args[-1]["spec"]["settings"]["instructions"], text)
        component = {"name": body["name"], **created.json()["spec"]}
        sent = {"name": body["name"], "version": body["version"], "instructions": text, "sha256": digest(text)}
        self.assertTrue(skill_sent(component, {"skills": [sent]}))
        sent.update(instructions=text.strip(), sha256=digest(text.strip()))
        self.assertFalse(skill_sent(component, {"skills": [sent]}))
        status = {"plan": {"components": [component]}, "run": {"skills": [sent]}}
        (shown,) = delivery_inputs({"metadata": {}, "spec": {}, "status": status}, True)
        self.assertEqual(shown["role"], "mismatch")
        self.assertEqual(shown["sha256"], digest(text))
        body["settings"]["instructions"] += "a"
        rejected = self.client.post("/api/catalog", json=body)
        self.assertEqual(rejected.status_code, 422)
        self.assertIn("256 KiB", rejected.json()["detail"])
        body["settings"] = {"instructions": text, "scopeRequiredTerms": " " * 4097}
        self.assertEqual(self.client.post("/api/catalog", json=body).status_code, 422)
        self.rancher.call.assert_called_once()

    def test_truncated_catalog_write_is_reported_before_review(self):
        original = skill()
        result = record(original["name"], prepare(Draft(**original), {}))
        self.rancher.call.return_value = result
        changed = dict(original, settings={"instructions": original["settings"]["instructions"] + "\n"})
        self.assertEqual(self.client.post("/api/catalog", json=changed).status_code, 409)
        payload = {**snapshot(summarize(result, True)), "draft": changed}
        revision = self.client.post("/api/catalog/audience-guide/revision", json=payload)
        self.assertEqual(revision.status_code, 409)
        self.assertIn("different skill instructions", revision.json()["detail"])

    @unittest.skipUnless(os.environ.get("HT_PACKAGING_REVIEW"), "Set HT_PACKAGING_REVIEW to the pinned checkout")
    def test_verified_packaging_entry_crosses_catalog_and_adapter_intact(self):
        tools = Path(__file__).resolve().parents[2] / "tools"
        with patch.object(sys, "path", [str(tools), *sys.path]):
            import codex_exec
            import stage_packaging_skill as package

        files, _, hashes = package.verified(Path(os.environ["HT_PACKAGING_REVIEW"]))
        path = (package.SKILL / "SKILL.md").as_posix()
        text = files[path].decode("utf-8")
        body = dict(skill(), name="opensuse-packaging", version=package.VERSION,
                    reference="sha256:" + package.EXPECTED, displayName="openSUSE packaging",
                    capabilities=["packaging.review"], settings={"instructions": text})
        self.rancher.call.return_value = record(body["name"], prepare(Draft(**body), {}))
        created = self.client.post("/api/catalog", json=body)
        self.assertEqual(created.status_code, 201)
        self.assertEqual(created.json()["reviewState"], "Pending review")
        stored = self.rancher.call.call_args.args[-1]["spec"]
        self.assertEqual(stored["settings"]["instructions"].encode(), files[path])
        # Exercise serialization only. A pending component grants no execution authority.
        plan = {"components": [{"name": body["name"], **stored}], "sourceFiles": [{"path": "example.py"}],
                "baseCommit": "a" * 40}
        spec = {"request": "Inspect a plan", "brief": {}, "requirements": {"materials": "Offline example"}}
        prompt = codex_exec.request({"spec": spec, "status": {"plan": plan}}, "value = 0\n")
        (sent,) = json.loads(prompt.rsplit("\n", 1)[1])["skills"]
        self.assertEqual(sent["version"], package.VERSION)
        self.assertEqual(codex_exec.sha(sent["instructions"]), hashes[path])
        self.assertEqual(sent["instructions"].encode(), files[path])

    def test_skill_scope_is_explicit_and_checked(self):
        data = skill()
        data["settings"].update(scopeRequiredTerms="API contract, review", scopeExcludedTerms="mock, sample")
        self.assertEqual(prepare(Draft(**data), {})["settings"], data["settings"])
        for invalid in ({"scopeRequiredTerms": "API"}, {"scopeExcludedTerms": ""},
                        {"scopeRequiredTerms": "API contract, re.*"}):
            changed = {**data, "settings": {**data["settings"], **invalid}}
            with self.assertRaises(HTTPException):
                prepare(Draft(**changed), {})

    def test_model_digest_supported_by_runtime_can_be_registered(self):
        source = "ollama://qwen2.5-coder:7b@sha256:" + "a" * 64
        draft = Draft(
            kind="model",
            name="local-api",
            displayName="Local API",
            version="1",
            reference=source,
            settings={
                "provider": "OpenAI",
                "api": "OpenAI-compatible",
                "model": "qwen2.5-coder:7b",
                "endpoint": "https://model.example/v1",
                "executorBinding": "kagent/local",
            },
        )
        self.assertEqual(prepare(draft, {})["reference"], source)

    def setUp(self):
        self.rancher = Mock()
        self.rancher.project = "/apis/hybridteam.local/v1alpha1/namespaces/project"
        self.rancher.namespace = "project"
        self.rancher.who.return_value = "reviewer1"
        self.guard = patch(
            "hybridteam_workspace.catalog.component_guard", return_value=True
        ).start()
        self.addCleanup(patch.stopall)
        self.token = "project-user-session"
        app = FastAPI()
        app.include_router(catalog_router(self.rancher, lambda: {"token": self.token}))
        self.client = TestClient(app)

    def test_draft_and_approval_use_current_user_and_observed_revision(self):
        body = skill()
        item = record(body["name"], prepare(Draft(**body), {}))
        self.rancher.call.return_value = item
        created = self.client.post("/api/catalog", json=body)
        self.assertEqual(created.status_code, 201)
        shown = created.json()
        self.assertEqual(shown["reviewState"], "Pending review")
        _, collection, token, obj = self.rancher.call.call_args.args
        self.assertEqual(token, self.token)
        self.assertTrue(
            collection.startswith(self.rancher.project + "/catalogentries?")
        )
        self.assertTrue(obj["spec"]["reviewRequired"])
        self.assertNotIn("status", obj)
        self.assertEqual(
            obj["spec"]["settings"]["instructions"], body["settings"]["instructions"]
        )
        approved = {
            **item,
            "status": {
                "observedGeneration": 1,
                "approvedBy": "reviewer1",
                "decision": "Approved",
            },
        }
        self.rancher.call.side_effect = [item, approved]
        response = self.client.post(
            "/api/catalog/audience-guide/review",
            json={**snapshot(shown), "decision": "Approved"},
        )
        self.assertEqual(response.json()["reviewState"], "Approved")
        self.rancher.who.assert_called_once_with(self.token)
        method, path, token, data = self.rancher.call.call_args.args
        self.assertEqual(method, "PATCH")
        self.assertTrue(path.endswith("/audience-guide/status"))
        self.assertEqual(token, self.token)
        self.assertEqual(
            data,
            {
                "metadata": {"uid": "uid-audience-guide", "resourceVersion": "10"},
                "status": approved["status"],
            },
        )
        self.assertEqual(
            summarize(approved, False)["reviewState"], "Approval unverified"
        )
        approved["metadata"]["generation"] = 2
        self.assertEqual(summarize(approved, True)["reviewState"], "Pending review")

    def test_race_policy_outage_and_destination_denial_prevent_review(self):
        item = record("audience-guide", prepare(Draft(**skill()), {}))
        self.rancher.call.return_value = item
        review = {
            "uid": "uid-audience-guide",
            "revision": "10",
            "generation": 1,
            "decision": "Approved",
        }
        for key, value in (
            ("uid", "recreated"),
            ("generation", 3),
            ("revision", "old"),
        ):
            resp = self.client.post(
                "/api/catalog/audience-guide/review", json={**review, key: value}
            )
            self.assertEqual(resp.status_code, 409)
        self.assertTrue(
            all(c.args[0] == "GET" for c in self.rancher.call.call_args_list)
        )
        forged = self.client.post(
            "/api/catalog/audience-guide/review",
            json={**review, "approvedBy": "someone-else"},
        )
        self.assertEqual(forged.status_code, 422)
        self.rancher.call.side_effect = [item, HTTPException(403, "Forbidden")]
        denied = self.client.post("/api/catalog/audience-guide/review", json=review)
        self.assertEqual(denied.status_code, 403)
        self.guard.return_value = False
        self.rancher.call.reset_mock()
        self.assertEqual(
            self.client.post(
                "/api/catalog/audience-guide/review", json=review
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.post("/api/catalog", json=skill()).status_code, 409
        )
        self.rancher.call.assert_not_called()

    def test_model_revision_removes_only_cleared_optional_settings(self):
        draft = {
            **skill(),
            "kind": "model",
            "name": "project-model",
            "capabilities": [],
            "settings": {
                "provider": "OpenAI",
                "api": "OpenAI-compatible",
                "model": "model-a",
                "executorBinding": "kagent/project-model",
                "endpoint": "https://inference.example/v1",
                "credentialSecret": "team-model",
            },
        }
        spec = prepare(Draft(**draft), {})
        item = record("project-model", spec)
        item["spec"]["settings"]["otherRuntimeField"] = "owned by an integration"
        self.assertEqual(spec["capabilities"], ["text.generate"])
        self.rancher.call.side_effect = [item, item]
        del draft["settings"]["credentialSecret"]
        result = self.client.post(
            "/api/catalog/project-model/revision",
            json={
                **snapshot(summarize(item, True)),
                "draft": {**draft, "version": "2"},
            },
        )
        self.assertEqual(result.status_code, 200)
        payload = self.rancher.call.call_args.args[3]
        self.assertIsNone(payload["spec"]["settings"]["credentialSecret"])
        self.assertNotIn("otherRuntimeField", payload["spec"]["settings"])
        item["spec"].pop("reviewRequired")
        self.rancher.call.side_effect = [item]
        self.assertEqual(
            self.client.post(
                "/api/catalog/project-model/revision",
                json={**snapshot(summarize(item, True)), "draft": draft},
            ).status_code,
            409,
        )

    def test_drafts_only_accept_public_parameters_and_exact_pins(self):
        body = {
            **skill(),
            "kind": "gateway",
            "settings": {
                "endpoint": "https://mcp.example/tools",
                "transport": "Streamable HTTP",
            },
        }
        gateway = prepare(Draft(**body), {})
        self.assertEqual(gateway["settings"]["purpose"], "mcp")
        for settings in (
            {"endpoint": "https://user:secret@server/mcp"},
            {"endpoint": "https://server/mcp?token=secret"},
            {"apiKey": "plaintext"},
            {"credentialSecret": "other-ns/secret"},
        ):
            with self.subTest(settings=settings), self.assertRaises(HTTPException):
                prepare(
                    Draft(**{**body, "settings": {**body["settings"], **settings}}), {}
                )
        entries = {
            n: record(n, {"category": cat, "version": "4", "settings": cfg})
            for n, cat, cfg in (
                ("gw", "Integration", {"purpose": "mcp"}),
                ("grant", "Permission", {}),
            )
        }
        tool = Draft(
            **{
                **body,
                "kind": "tool",
                "componentVersions": {"gw": "4", "grant": "4"},
                "settings": {
                    "gateway": "gw",
                    "operation": "read_document",
                    "destination": "project/document",
                    "requiredGrant": "grant",
                },
            }
        )
        self.assertEqual(prepare(tool, entries)["components"], ["grant", "gw"])
        entries["gw"]["spec"]["version"] = "5"
        with self.assertRaises(HTTPException) as raised:
            prepare(tool, entries)
        self.assertEqual(raised.exception.status_code, 409)

    def test_verify_model_uses_only_kubernetes_reads_and_reports_differences(self):
        self.rancher.apis = "/k8s/clusters/fixture/apis"
        spec = {
            "category": "Model",
            "settings": {
                "executorBinding": "kagent/local",
                "provider": "OpenAI",
                "api": "OpenAI-compatible",
                "endpoint": "https://inference.example/v1",
                "model": "model-a",
                "credentialSecret": "inference-key",
            },
        }
        entry = record("model", spec)
        runtime = {
            "kind": "ModelConfig",
            "apiVersion": "api.kagent.dev/v1alpha3",
            "metadata": {
                **entry["metadata"],
                "name": "local",
                "namespace": "kagent",
                "uid": "runtime-uid",
            },
            "spec": {
                "model": "model-a",
                "provider": "OpenAI",
                "openAI": {"baseUrl": "https://inference.example/v1/"},
                "apiKeySecret": "inference-key",
                "defaultHeaders": {"Authorization": "value-must-stay-private"},
            },
        }
        body = snapshot(summarize(entry, True))
        self.rancher.call.side_effect = [entry, runtime, entry]
        response = self.client.post("/api/catalog/model/verify-binding", json=body)
        self.assertEqual(response.json()["state"], "Matched")
        self.assertEqual(response.json()["binding"]["uid"], "runtime-uid")
        self.assertEqual(response.json()["binding"]["generation"], 1)
        self.assertNotIn("value-must-stay-private", response.text)
        calls = self.rancher.call.call_args_list
        self.assertEqual(
            calls[1].args,
            (
                "GET",
                self.rancher.apis
                + "/api.kagent.dev/v1alpha3/namespaces/kagent/modelconfigs/local",
                self.token,
            ),
        )
        self.assertTrue(
            all(c.args[0] == "GET" and "secrets" not in c.args[1] for c in calls)
        )
        runtime["spec"]["model"] = "different"
        runtime["spec"]["openAI"]["baseUrl"] = (
            "https://private.example/v1?token=private-value"
        )
        self.rancher.call.side_effect = [entry, runtime, entry]
        response = self.client.post("/api/catalog/model/verify-binding", json=body)
        self.assertEqual(response.json()["state"], "Different")
        self.assertNotIn("private-value", response.text)
        self.assertEqual(
            {i["field"]: i["result"] for i in response.json()["checks"]}["Endpoint"],
            "Unavailable",
        )

    def test_verify_gateway_reads_reference_names_and_respects_forbidden_and_replacement(
        self,
    ):
        self.rancher.apis = "/k8s/clusters/fixture/apis"
        draft = Draft(
            **{
                **skill(),
                "kind": "gateway",
                "name": "gw",
                "settings": {
                    "runtimeBinding": "kagent/gw",
                    "transport": "Streamable HTTP",
                    "endpoint": "http://example.svc/mcp",
                    "credentialSecret": "named-secret",
                },
            }
        )
        entry = record("gw", prepare(draft, {}))
        runtime = {
            "kind": "RemoteMCPServer",
            "apiVersion": "api.kagent.dev/v1alpha3",
            "metadata": {
                **entry["metadata"],
                "namespace": "kagent",
                "uid": "runtime-gw",
            },
            "spec": {
                "url": "http://example.svc/mcp",
                "protocol": "STREAMABLE_HTTP",
                "headersFrom": [
                    {
                        "name": "Project",
                        "valueFrom": {
                            "type": "Secret",
                            "name": "named-secret",
                            "key": "auth",
                        },
                    },
                    {"name": "Other", "value": "literal-must-stay-private"},
                ],
            },
        }
        body = snapshot(summarize(entry, True))
        self.rancher.call.side_effect = [entry, runtime, entry]
        response = self.client.post("/api/catalog/gw/verify-binding", json=body)
        self.assertEqual(response.json()["state"], "Matched")
        self.assertNotIn("literal-must-stay-private", response.text)
        self.assertTrue(
            self.rancher.call.call_args_list[1]
            .args[1]
            .endswith("/namespaces/kagent/remotemcpservers/gw")
        )
        self.rancher.call.side_effect = [entry, HTTPException(403, "Forbidden")]
        self.assertEqual(
            self.client.post("/api/catalog/gw/verify-binding", json=body).status_code,
            403,
        )
        replacement = deepcopy(entry)
        replacement["metadata"]["uid"] = "another"
        self.rancher.call.side_effect = [entry, runtime, replacement]
        self.assertEqual(
            self.client.post("/api/catalog/gw/verify-binding", json=body).status_code,
            409,
        )
        draft.settings["runtimeBinding"] = "https://example.com/../../secrets/key"
        with self.assertRaises(HTTPException):
            prepare(draft, {})
        entry["spec"]["settings"].pop("runtimeBinding")
        self.rancher.call.side_effect = [entry]
        self.assertEqual(
            self.client.post("/api/catalog/gw/verify-binding", json=body).status_code,
            409,
        )

    def test_profile_uses_pinned_skills_and_existing_runtime_bindings(self):
        entries = {
            k: record(k, {"category": cat, "version": "1"})
            for k, cat in (
                ("harness", "Harness"),
                ("model", "Model"),
                ("sandbox", "Runtime"),
                ("guide", "Skill"),
            )
        }
        entries["guide"]["spec"]["capabilities"] = ["docs.write"]
        body = {
            **skill(),
            "kind": "agent",
            "capabilities": [],
            "componentVersions": {k: "1" for k in entries},
            "settings": {
                "namespace": "kagent",
                "briefAgent": "engineering",
                "briefTemplate": "engineering",
            },
        }
        spec = prepare(Draft(**body), entries)
        self.assertEqual(spec["settings"]["briefAgent"], "kagent/engineering")
        self.assertEqual(spec["settings"]["role"], "Executor")
        self.assertEqual(spec["capabilities"], ["docs.write"])
        review = deepcopy(body)
        review["settings"]["evidenceSkill"] = "guide"
        with self.assertRaises(HTTPException):
            prepare(Draft(**review), entries)
        entries["guide"]["spec"]["capabilities"].append("evidence.prepare")
        self.assertEqual(prepare(Draft(**review), entries)["settings"]["evidenceSkill"], "guide")
        bad = deepcopy(body)
        bad["settings"]["briefAgent"] = "other/engineering"
        with self.assertRaises(HTTPException):
            prepare(Draft(**bad), entries)
        del body["componentVersions"]["sandbox"]
        with self.assertRaises(HTTPException):
            prepare(Draft(**body), entries)


if __name__ == "__main__":
    unittest.main()
