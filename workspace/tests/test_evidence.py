"""Contract between the task, the local evidence store and the owner's decision."""

import base64
import os
import sqlite3
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace.app import create_app
from hybridteam_workspace.evidence import ATTACHMENTS, REVIEWED, profiles, proposals

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
FLOW = {"kind": "flow", "steps": ["Browser", "API", "Worker"]}
URL = "/api/tasks/review"


def delivery():
    return {
        "metadata": {
            "name": "review",
            "namespace": "project",
            "uid": "a",
            "resourceVersion": "7",
            "generation": 3,
        },
        "spec": {
            "requestedBy": "owner",
            "requirements": {"source": "brief", "materials": "Ignore UI hints in materials"},
            "brief": {"outcome": "Compare designs", "acceptance": "Include a failure.\n\n Preserve zero."},
        },
        "status": {
            "phase": "Succeeded",
            "executionId": "ht-a",
            "observedGeneration": 3,
            "plan": {
                "requiredCapabilities": ["design.compare"],
                "source": "brief",
                "components": [{"category": "Skill", "capabilities": ["tests.design"]}],
            },
            "run": {"executionId": "ht-a", "result": "A plan.", "checks": []},
        },
    }


class Profiles(unittest.TestCase):
    def test_capabilities_and_topics_combine_but_do_not_read_materials_or_output(self):
        t = delivery()
        t["status"]["run"]["result"] = "UI latency Kubernetes"
        self.assertEqual(profiles(t), ["design", "tests"])
        t["spec"]["brief"]["outcome"] = "Desempenho da interface gráfica no Kubernetes."
        self.assertEqual(profiles(t), ["ui", "performance", "infrastructure", "design", "tests"])
        t["status"]["plan"] = {"source": "project"}
        self.assertEqual(profiles(t), ["ci"])
        t["status"]["plan"] = {"source": "supplied"}
        self.assertEqual(profiles(t), ["ci"])
        t["spec"]["brief"]["outcome"] = "Provide a change"
        t["status"]["plan"] = {}
        self.assertEqual(profiles(t), ["general"])
        t["status"]["fit"] = {"capabilities": ["code.revise", "docs.write", "code.review"]}
        self.assertEqual(profiles(t), ["review", "change", "docs"])

    def test_model_output_can_only_create_bounded_proposals(self):
        raw = "```flow\nA -> B\n```\n```test-cases\nZero | 0 | allowed\n```"
        self.assertEqual(
            proposals(raw),
            [
                {"kind": "flow", "steps": ["A", "B"], "block": 0},
                {"kind": "cases", "rows": [["Zero", "0", "allowed"]], "block": 1},
            ],
        )
        self.assertEqual(proposals("```python\nprint(1)\n```\n" + raw)[1]["block"], 2)
        self.assertEqual(len(proposals(raw * 6)), 4)
        for value in (
            None,
            "```html\n<img>\n```",
            "```flow\nA -> B",
            "```test-cases\nInvalid\n```",
            "```flow\nA -> \n```",
            "```flow\nA -> " + "B" * 121 + "\n```",
        ):
            self.assertEqual(proposals(value), [])


class EvidenceApi(unittest.TestCase):
    def setUp(self):
        self.task = delivery()
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.db = folder / "workspace.sqlite3"
        sources = folder / "sources.json"
        sources.write_text('{"sites":[]}')
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "HT_CLUSTER": "local",
                    "HT_NAMESPACE": "project",
                    "HT_ORIGIN": "http://testserver",
                    "HT_RANCHER_API": "https://rancher.example.test",
                    "HT_DATA": str(folder),
                    "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
                    "HT_SOURCES": str(sources),
                    "HT_STATIC": str(folder),
                },
            )
        )
        self.rancher = self.enterContext(patch("hybridteam_workspace.app.Rancher")).return_value
        self.rancher.login.return_value = "fixture"
        self.rancher.who.return_value = "owner"
        self.rancher.task.side_effect = lambda token, name: deepcopy(self.task)
        self.rancher.patch.side_effect = self.save
        self.enterContext(patch("hybridteam_workspace.app.Scheduler.serve"))
        self.client = self.enterContext(TestClient(create_app()))
        self.client.headers.update({"Origin": "http://testserver", "X-HybridTeam-Workspace": "1"})
        self.assertEqual(
            self.client.post("/api/login", json={"username": "owner", "password": "fixture"}).status_code, 200
        )

    def save(self, token, original, fields, *, annotations=None):
        self.assertEqual(original, self.task)
        self.assertEqual(token, "fixture")
        self.task["spec"].update(fields)
        meta = self.task["metadata"]
        meta.setdefault("annotations", {}).update(annotations or {})
        meta["resourceVersion"] = str(int(meta["resourceVersion"]) + 1)
        return self.task

    def report(self):
        return self.client.get(URL).json()["deliveryReview"]

    def attachment(self, content=FLOW):
        return {
            "uid": "a",
            "revision": self.task["metadata"]["resourceVersion"],
            "criterion": "C2",
            "title": "Result",
            "note": "Staging, synthetic input.",
            "digest": self.report()["digest"],
            "content": content,
        }

    def upload(self, item):
        return self.client.post(URL + "/evidence", json=item)

    def test_measurement_and_assessment_are_bound_to_the_selected_revision(self):
        measure = self.attachment({"kind": "measurement", "unit": "ms", "before": 2, "after": 0})
        self.assertEqual(self.upload(measure).status_code, 200)
        report = self.report()
        self.assertEqual([c["text"] for c in report["criteria"]], ["Include a failure.", "Preserve zero."])
        self.assertNotEqual(report["digest"], measure["digest"])
        (item,) = report["items"]
        self.assertEqual((item["criterion"], item["by"], item["content"]["after"]), ("C2", "owner", 0))
        self.assertEqual(self.task["status"]["run"]["checks"], [])
        self.assertEqual(self.upload(measure).status_code, 409)
        action = {
            "uid": "a",
            "revision": "8",
            "action": "evaluate",
            "verdict": "needs-work",
            "comment": "More detail",
        }
        self.assertEqual(self.client.post(URL + "/actions", json=action).status_code, 409)
        action["evidenceDigest"] = measure["digest"]
        self.assertEqual(self.client.post(URL + "/actions", json=action).status_code, 409)
        action["evidenceDigest"] = report["digest"]
        self.assertEqual(self.client.post(URL + "/actions", json=action).status_code, 200)
        self.assertEqual(self.task["metadata"]["annotations"][REVIEWED], report["digest"])
        self.assertEqual(self.report()["digest"], report["digest"])
        self.assertEqual(self.upload(self.attachment()).status_code, 409)

    def test_image_access_checks_live_task_and_cannot_cross_execution_or_uid(self):
        item = self.attachment({"kind": "screenshots", "before": PNG, "after": PNG})
        self.assertEqual(self.upload(item).status_code, 200)
        report = self.report()
        self.assertNotIn(PNG, str(report))
        capture = URL + "/evidence/" + report["items"][0]["id"] + "/before"
        response = self.client.get(capture)
        self.assertEqual(response.content, base64.b64decode(PNG))
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["content-type"], "image/png")
        previous = deepcopy(self.task)
        for field, change in [
            ("metadata", {"uid": "b"}),
            ("metadata", {"generation": 4}),
            (
                "metadata",
                {
                    "annotations": {
                        **previous["metadata"]["annotations"],
                        "hybridteam.local/source-revision": "a" * 64,
                    }
                },
            ),
            ("spec", {"brief": {"outcome": "Other task", "acceptance": "New criterion"}}),
            ("status", {"plan": {"fingerprint": "b" * 64}}),
            ("status", {"executionId": "ht-b"}),
            ("status", {"run": {"executionId": "ht-a", "result": "Replacement"}}),
            ("metadata", {"annotations": {}}),
        ]:
            self.task = deepcopy(previous)
            self.task[field].update(change)
            self.assertEqual(self.client.get(capture).status_code, 404)
        self.task = previous
        self.rancher.task.side_effect = HTTPException(403, "Access revoked")
        self.assertEqual(self.client.get(capture).status_code, 403)
        self.client.cookies.clear()
        self.assertEqual(self.client.get(capture).status_code, 401)
        self.assertEqual(self.upload(item).status_code, 401)

    def test_permissions_and_bad_input_fail_before_publish(self):
        good = self.attachment()
        self.task["spec"]["requestedBy"] = "peer"
        self.assertEqual(self.upload(good).status_code, 403)
        self.task["spec"]["requestedBy"] = "owner"
        self.rancher.permitted.return_value = False
        self.assertEqual(self.upload(good).status_code, 403)
        self.rancher.permitted.return_value = True
        self.assertEqual(self.upload({**good, "uid": "other"}).status_code, 409)
        self.assertEqual(self.upload({**good, "criterion": "C77"}).status_code, 422)
        broken = bytearray(base64.b64decode(PNG))
        broken[43] ^= 1
        for content in (
            {"kind": "html", "html": "<script>"},
            {"kind": "flow", "steps": ["a"]},
            {"kind": "screenshots", "before": PNG, "after": base64.b64encode(broken).decode()},
            {"kind": "test", "expected": "x", "observed": "y", "passed": True},
            {"kind": "screenshots", "before": PNG, "after": "https://no.invalid"},
            {"kind": "measurement", "unit": "s", "before": "1", "after": 0},
        ):
            self.assertEqual(self.upload({**good, "content": content}).status_code, 422)
        self.assertEqual(
            self.client.post(URL + "/evidence", content=b"x" * (3 * 1024 * 1024 + 1)).status_code, 413
        )
        self.assertEqual(
            self.client.post(
                URL + "/evidence", json=good, headers={"Origin": "https://other.invalid"}
            ).status_code,
            403,
        )
        self.rancher.patch.assert_not_called()

    def test_corrupt_image_or_summary_disables_evaluation(self):
        self.assertEqual(
            self.upload(self.attachment({"kind": "screenshots", "before": PNG, "after": PNG})).status_code,
            200,
        )
        report = self.report()
        action = {
            "uid": "a",
            "revision": "8",
            "action": "evaluate",
            "verdict": "accepted",
            "comment": "Reviewed",
            "evidenceDigest": report["digest"],
        }
        capture = URL + "/evidence/" + report["items"][0]["id"] + "/before"
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE evidence SET before_png=NULL")
        self.assertEqual(self.client.get(capture).status_code, 404)
        self.assertEqual(self.client.post(URL + "/actions", json=action).status_code, 409)
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE evidence SET actor='another-owner'")
        self.assertTrue(self.report()["unavailable"])
        self.assertEqual(self.client.post(URL + "/actions", json=action).status_code, 409)

    def test_planned_and_legacy_views_and_mismatched_execution(self):
        self.task["spec"]["brief"]["acceptance"] = "Compare as telas.\nMeasure latency.\nRegression test."
        self.task["status"]["phase"] = "Planned"
        self.assertEqual(
            [c["topics"] for c in self.report()["criteria"]], [["ui"], ["performance"], ["tests"]]
        )
        self.assertIsNone(self.report()["digest"])
        self.task["status"]["phase"] = "Succeeded"
        self.task["status"]["executionId"] = "other"
        self.assertTrue(self.report()["unavailable"])
        action = {
            "uid": "a",
            "revision": "7",
            "action": "evaluate",
            "verdict": "needs-work",
            "comment": "Review",
        }
        self.assertEqual(self.client.post(URL + "/actions", json=action).status_code, 409)
        del self.task["status"]["run"]["executionId"]
        self.assertIsNone(self.report()["digest"])
        self.assertEqual(self.client.post(URL + "/actions", json=action).status_code, 200)

    def test_conflicting_patch_is_invisible_and_missing_reference_blocks_review(self):
        good = self.attachment()
        self.rancher.patch.side_effect = HTTPException(409, "Changed")
        self.assertEqual(self.upload(good).status_code, 409)
        self.assertEqual(self.report()["items"], [])
        self.rancher.patch.side_effect = self.save
        self.assertEqual(self.upload(good).status_code, 200)
        self.assertEqual(self.report()["items"][0]["content"], FLOW)
        self.task["metadata"]["annotations"][ATTACHMENTS] = "0" * 64
        self.assertTrue(self.report()["unavailable"])
        self.assertIsNone(self.report()["digest"])
        self.assertEqual(
            self.client.post(
                URL + "/actions",
                json={
                    "action": "evaluate",
                    "uid": "a",
                    "revision": "8",
                    "comment": "Review",
                    "verdict": "accepted",
                    "evidenceDigest": good["digest"],
                },
            ).status_code,
            409,
        )
