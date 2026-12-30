"""Read local plans and checked patches through Studio with an in-process client."""

import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from lab import codex_review as review

ORIGIN = "http://127.0.0.5:18473"
CHANGE = "--- a/data.py\n+++ b/data.py\n@@ -1 +1 @@\n-old = 1\n+new = 'λ'\n"


def delivery(name):
    return {
        "metadata": {
            "name": name,
            "namespace": "engineering",
            "uid": name + "-uid",
            "generation": 1,
            "resourceVersion": "2",
            "creationTimestamp": "2026-12-22T12:00:00Z",
        },
        "spec": {
            "requestedBy": "operator",
            "action": "run",
            "request": "Update " + name,
            "brief": {"outcome": "Update a module.", "acceptance": "Check Unicode."},
            "requirements": {"source": "brief"},
        },
        "status": {
            "phase": "Succeeded",
            "observedGeneration": 1,
            "executionId": "run-" + name,
            "classification": "engineering",
            "plan": {
                "agent": "codex-patch-author",
                "ready": True,
                "source": "brief",
                "components": [
                    {
                        "category": "Skill",
                        "name": "revise-code",
                        "version": "1.0",
                        "displayName": "Revise code",
                        "settings": {"instructions": "Keep scope."},
                    }
                ],
            },
            "run": {
                "executionId": "run-" + name,
                "usage": {"inputTokens": 5, "outputTokens": 2},
                "result": "Update the module.\n```diff\n" + CHANGE + "```",
                "codeChange": {
                    "baseCommit": "a" * 40,
                    "changedFiles": ["data.py"],
                    "patchSha256": hashlib.sha256(CHANGE.encode()).hexdigest(),
                },
                "agent": "codex",
                "modelProvider": "test",
                "model": "test",
                "checks": [],
                "toolCalls": [],
            },
        },
    }


class CodexReview(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.batch, self.dist = self.root / "batch", self.root / "dist"
        self.batch.mkdir(mode=0o700)
        self.dist.mkdir()
        (self.dist / "index.html").write_text("<html><head></head><body>Studio</body></html>")

    def write(self, task):
        folder = self.batch / task["metadata"]["name"]
        folder.mkdir(exist_ok=True)
        (folder / "task.json").write_text(json.dumps(task))
        if task["status"]["phase"] == "Succeeded":
            (folder / "change.patch").write_bytes(CHANGE.encode())
        return folder

    def client(self, *, signed_in=True):
        app, login = self.enterContext(review.review_app(self.batch, self.dist, ORIGIN))
        self.login = json.loads(login.read_text())
        client = self.enterContext(TestClient(app, base_url=ORIGIN))
        client.headers.update({"Origin": ORIGIN, "X-HybridTeam-Workspace": "1"})
        if signed_in:
            self.assertEqual(client.post("/api/login", json=self.login).status_code, 200)
        return client

    def test_cli_announces_only_the_isolated_origin_on_stdout(self):
        login = self.root / "login.json"
        args = ["codex_review.py", "--batch", str(self.batch), "--credentials", str(login), "--port", "18473"]
        with (
            patch.object(review, "socket") as network,
            patch.object(review.uvicorn, "Server") as server,
            patch.object(review.signal, "signal"),
            patch.dict(os.environ, {"HT_STUDIO_DIST": str(self.dist)}),
            patch("sys.argv", args),
            patch("sys.stdout", new_callable=io.StringIO) as out,
            patch("sys.stderr", new_callable=io.StringIO) as err,
        ):
            listener = network.socket.return_value.__enter__.return_value
            listener.getsockname.return_value = ("127.0.0.5", 18473)
            review.main()
            listener.bind.assert_called_once_with(("127.0.0.5", 18473))
            server.return_value.run.assert_called_once_with(sockets=[listener])
            self.assertEqual(out.getvalue(), ORIGIN + "\n")
            self.assertIn(str(login), err.getvalue())
        self.assertFalse(login.exists())

    def test_isolated_login_only_and_no_provider_or_cluster_access(self):
        self.assertNotIn("hybridteam-codex-review", (self.dist / "index.html").read_text())
        client = self.client(signed_in=False)
        page = client.get("/").text
        self.assertIn('name="hybridteam-codex-review" content="local"', page)
        self.assertNotIn(self.login["password"], page)
        self.assertNotIn("hybridteam-codex-review", (self.dist / "index.html").read_text())
        self.assertEqual(os.environ["KUBECONFIG"], os.devnull)
        self.assertEqual(client.get("/operator.json").status_code, 404)
        self.assertEqual(client.get("/api/tasks").status_code, 401)
        self.assertEqual(client.get("/api/tasks", headers={"Host": "other.test"}).status_code, 403)
        self.assertEqual(
            client.post("/api/login", json={"username": "fixture", "password": "fixture"}).status_code, 401
        )
        self.assertEqual(
            client.post("/api/login", json=self.login, headers={"Origin": "http://other.test"}).status_code,
            403,
        )
        self.assertEqual(client.post("/api/login", json=self.login).json(), {"owner": "operator"})
        session = client.get("/api/session").json()
        self.assertTrue(session["readTasks"])
        self.assertEqual(session["cluster"], "codex-local")
        for key in ("author", "editTasks", "proposeCases", "curate"):
            self.assertFalse(session[key])
        self.assertEqual(
            client.get("/api/connections").json(), {"sites": [], "integrations": [], "connections": []}
        )
        self.assertEqual(client.post("/api/logout", json={}).status_code, 200)
        self.assertEqual(client.get("/api/tasks").status_code, 401)

    def test_rereads_parallel_tasks_and_receipts_without_inventing_a_review(self):
        client = self.client()
        self.assertEqual(client.get("/api/tasks").json(), [])
        running = delivery("first")
        running["status"]["phase"] = "Running"
        del running["status"]["run"]
        self.write(running)
        self.assertEqual(client.get("/api/tasks/first").json(), {**running, "provenance": {"state": "direct"}})
        completed = delivery("first")
        failed = delivery("second")
        failed["status"]["phase"] = "Failed"
        del failed["status"]["run"]
        self.write(completed)
        self.write(failed)
        tasks = client.get("/api/tasks").json()
        self.assertEqual({t["name"]: t["phase"] for t in tasks}, {"first": "Succeeded", "second": "Failed"})
        self.assertTrue(all(t["accepted"] is None for t in tasks))
        task = client.get("/api/tasks/first").json()
        self.assertEqual(task.pop("provenance"), {"state": "direct"})
        self.assertTrue(task.pop("deliveryReview")["digest"])
        self.assertEqual(task, completed)
        self.assertEqual(client.get("/api/tasks/missing").status_code, 404)
        (receipt,) = client.get("/api/usage").json()["receipts"]
        self.assertEqual(
            (receipt["inputTokens"], receipt["outputTokens"], receipt["evaluation"]), (5, 2, None)
        )
        catalog = {entry["name"]: entry for entry in client.get("/api/catalog").json()}
        self.assertEqual(catalog["codex-patch-author"]["spec"]["componentVersions"], {"revise-code": "1.0"})
        self.assertEqual(catalog["revise-code"]["spec"]["settings"], {"instructions": "Keep scope."})
        self.assertTrue(all(not item["status"] and not item["reviewState"] for item in catalog.values()))
        self.assertFalse(client.get("/api/catalog/registration").json()["guard"])

    def test_all_writes_except_session_changes_are_forbidden(self):
        folder = self.write(delivery("one"))
        original = (folder / "task.json").read_bytes()
        client = self.client()
        for path in (
            "tasks",
            "tasks/one/actions",
            "tasks/one/evidence",
            "tasks/one/case-draft",
            "connections",
            "automations",
            "catalog/revise-code/review",
            "catalog/one/verify-binding",
            "access/reader",
        ):
            with self.subTest(path=path):
                self.assertEqual(client.post("/api/" + path, json={}).status_code, 403)
        self.assertEqual(client.delete("/api/tasks/one").status_code, 403)
        self.assertEqual((folder / "task.json").read_bytes(), original)
        self.assertEqual(set(folder.iterdir()), {folder / "task.json", folder / "change.patch"})

    def test_catalog_rejects_conflicting_or_incomplete_component_names(self):
        self.write(delivery("first"))
        second = delivery("second")
        components = second["status"]["plan"]["components"]
        client = self.client()
        components[0]["settings"]["instructions"] = "Other scope."
        self.write(second)
        self.assertEqual(client.get("/api/catalog").status_code, 422)
        components.append(components[0])
        self.write(second)
        self.assertEqual(client.get("/api/catalog").status_code, 422)
        del components[0]["name"]
        self.write(second)
        self.assertEqual(client.get("/api/catalog").status_code, 422)

    def test_changed_missing_and_unrelated_patches_fail_closed(self):
        client = self.client()
        folder = self.write(delivery("one"))
        patch_file = folder / "change.patch"
        self.assertEqual(client.get("/api/tasks/one").status_code, 200)
        patch_file.write_bytes(CHANGE.replace("\n", "\r\n").encode())
        self.assertEqual(client.get("/api/tasks").status_code, 422)
        patch_file.unlink()
        self.assertEqual(client.get("/api/tasks/one").status_code, 422)
        outside = self.root / "unrelated"
        outside.write_bytes(CHANGE.encode())
        patch_file.symlink_to(outside)
        self.assertEqual(client.get("/api/tasks/one").status_code, 422)
        patch_file.unlink()
        for key in ("result", "executionId"):
            task = delivery("one")
            task["status"]["run"][key] = "different"
            self.write(task)
            self.assertEqual(client.get("/api/tasks/one").status_code, 422)
        task = delivery("one")
        task["status"]["evaluation"] = {"verdict": "accepted"}
        self.write(task)
        self.assertEqual(client.get("/api/tasks").status_code, 422)

    def test_failed_check_can_have_a_patch_receipt_but_only_display_an_error(self):
        task = delivery("one")
        folder = self.write(task)
        task["status"]["phase"] = "Failed"
        task["status"]["run"]["result"] = "Candidate check failed."
        self.write(task)
        client = self.client()
        self.assertEqual(client.get("/api/tasks/one").json()["status"], task["status"])
        (folder / "change.patch").write_bytes(b"tampered")
        self.assertEqual(client.get("/api/tasks/one").status_code, 422)

    def test_credentials_are_exclusive_private_temporary_and_outside_the_batch(self):
        login = self.root / "operator.json"
        for location in (self.batch / "login", self.dist / "login"):
            with self.assertRaises(ValueError), review.review_app(self.batch, self.dist, ORIGIN, location):
                self.fail("The login would be exposed.")
            self.assertFalse(location.exists())
        login.write_text("existing")
        with self.assertRaises(FileExistsError), review.review_app(self.batch, self.dist, ORIGIN, login):
            self.fail("Existing credentials were replaced.")
        self.assertEqual(login.read_text(), "existing")
        login.unlink()
        with review.review_app(self.batch, self.dist, ORIGIN, login):
            self.assertEqual(login.stat().st_mode & 0o777, 0o600)
            first = json.loads(login.read_text())
        self.assertFalse(login.exists())
        with review.review_app(self.batch, self.dist, ORIGIN) as (_, other):
            self.assertNotEqual(json.loads(other.read_text())["password"], first["password"])
        self.assertFalse(other.exists())
