"""Contract between the task, the local evidence store and the owner's decision."""

import base64
import hashlib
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
from hybridteam_workspace.delivery_inputs import digest
from hybridteam_workspace.evidence import ATTACHMENTS, REVIEWED, profiles, proposals

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
FLOW = {"kind": "flow", "steps": ["Browser", "API", "Worker"]}
OWNER_LINKS = {
    "pull-request": "https://github.com/example/demo/pull/25",
    "github-actions-run": "https://github.com/example/demo/actions/runs/12345678901",
    "github-issue": "https://github.com/example/demo/issues/25",
    "gitlab-merge-request": "https://gitlab.com/group/a.sub-group/demo_1/-/merge_requests/26",
    "gitlab-pipeline": "https://gitlab.com/group/project/-/pipelines/27",
    "github-commit": "https://github.com/example/demo/commit/" + "a" * 40,
    "gitlab-issue": "https://gitlab.com/group/project/-/issues/28",
    "gitlab-commit": "https://gitlab.com/group/subgroup/project/-/commit/" + "b" * 64,
}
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

    def test_agent_claims_delivery_contract_and_transport_are_not_criterion_observations(self):
        status = self.task["status"]
        status["plan"]["deliveryContract"] = {
            "deliverable": "Observed tests",
            "evidence": [{"kind": "observed-run", "description": "Record actual results."}],
        }
        status["run"].update(
            result="Author: passed. Reviewer: passed.\n```test-cases\nZero | 0 | accepted\n```",
            checks=[{"label": "Artifact returned", "passed": True}],
            evidence=[{"operation": "read_ci_report", "httpStatus": 200, "outcome": "Allowed"}],
        )
        report = self.report()
        self.assertEqual(report["proposals"][0]["kind"], "cases")
        self.assertEqual([c["signal"] for c in report["criteria"]], [{"kind": "missing"}] * 2)
        self.assertNotIn("evaluation", status)
        status["plan"]["deliveryContract"]["evidence"] = []
        self.assertNotEqual(self.report()["digest"], report["digest"])

    def test_differing_text_takes_priority_but_never_decides_the_result(self):
        def attach(content, kind):
            self.assertEqual(self.upload(self.attachment(content)).status_code, 200)
            report = self.report()
            first, second = report["criteria"]
            self.assertEqual(first["signal"], {"kind": "missing"})
            self.assertEqual(second["signal"], {"kind": kind, "item": report["items"][-1]["id"]})

        attach({"kind": "pull-request", "url": OWNER_LINKS["pull-request"]}, "links-only")
        attach(FLOW, "material")
        attach({"kind": "test", "expected": "0", "observed": "0"}, "observation")
        # A literal difference can be benign. Keep the full observation for human review.
        attach({"kind": "test", "expected": "0", "observed": "Zero"}, "text-differs")
        prior = self.report()
        self.assertEqual(
            self.upload(self.attachment({"kind": "measurement", "before": 1, "after": 0, "unit": "ms"})).status_code,
            200,
        )
        self.assertEqual(self.report()["criteria"], prior["criteria"])
        self.assertNotIn("evaluation", self.task["status"])
        self.task["status"]["executionId"] = "different"
        report = self.report()
        self.assertTrue(report["unavailable"])
        self.assertEqual([c["signal"] for c in report["criteria"]], [{"kind": "unavailable"}] * 2)

    def test_inputs_distinguish_origin_planning_dispatch_and_an_unverified_skill(self):
        t, status = self.task, self.task["status"]
        t["metadata"]["annotations"] = {
            "hybridteam.local/source": "import-1",
            "hybridteam.local/source-revision": "b" * 64,
        }
        case = {"name": "draft-case", "version": "1", "generation": 3, "uid": "case-uid"}
        status.update(
            caseSuggestion={"case": case, "id": "d" * 64},
            caseDecision={"decision": "accepted", "suggestionId": "d" * 64, "used": True},
        )
        status["plan"]["adaptation"] = {"case": case, "retained": ["prepare"]}
        status["plan"]["components"] = [
            {
                "name": "prepare",
                "category": "Skill",
                "version": "1",
                "settings": {"instructions": "Propose one check."},
                "capabilities": ["evidence.prepare"],
            }
        ]
        run = status["run"]
        run.update(
            inputDigests={"brief": digest(t["spec"]["brief"]), "materials": "5" * 64},
            result="```evidence-plan\nC1 | test | Show the failed request.\n```",
        )
        rows = self.report()["inputs"]
        self.assertEqual(
            [r["role"] for r in rows], ["origin", "intake", "planning", "sent", "mismatch", "planned"]
        )
        self.assertEqual(rows[0]["revision"], "b" * 64)
        self.assertEqual(self.report()["proposals"], [])
        run["skills"] = [
            {
                "name": "prepare",
                "version": "1",
                "instructions": "Propose one check.",
                "sha256": digest("Propose one check."),
            }
        ]
        status["caseDecision"]["used"] = False
        self.assertNotIn("intake", [r["role"] for r in self.report()["inputs"]])
        self.assertEqual(self.report()["inputs"][-1]["role"], "sent")
        self.assertEqual(self.report()["proposals"][0]["kind"], "plan")
        run["result"] = run["result"].replace("C1", "C3")
        self.assertEqual(self.report()["proposals"], [])
        run["skills"][0]["version"] = "2"
        self.assertEqual(self.report()["inputs"][-1]["role"], "planned")

    def test_read_requires_a_destination_receipt_for_the_current_execution_and_call(self):
        status = self.task["status"]
        status["plan"].update(
            source="project",
            components=[
                {
                    "name": "source",
                    "category": "KnowledgeSource",
                    "settings": {"resource": "project/report", "record": "record-id"},
                }
            ],
        )
        self.task["spec"]["requirements"] = {"source": "project", "record": "record-id"}
        read = {
            "operation": "read_ci_report",
            "namespace": "project",
            "resource": "report",
            "uid": "resource-uid",
            "resourceVersion": "18",
            "outcome": "Allowed",
            "httpStatus": 200,
            "receiptId": "read-1",
            "sha256": "e" * 64,
            "toolCallId": "call-1",
            "modelChoice": {"executionId": "ht-a"},
        }
        run = status["run"]
        run.update(inputDigests={"record": digest("record-id")}, evidence=[read])

        def reads():
            return [row for row in self.report()["inputs"] if row["role"] == "read"]

        self.assertEqual(reads(), [])
        run["toolCalls"] = [{"id": "call-1", "name": "read_ci_report"}]
        self.assertEqual(reads()[0]["receipt"], "read-1")
        for change in (
            {"resource": "other"},
            {"httpStatus": 403},
            {"modelChoice": {"executionId": "other"}},
            {"toolCallId": "call-2"},
        ):
            run["evidence"] = [{**read, **change}]
            self.assertEqual(reads(), [])

    def test_owner_links_are_bound_to_the_review_and_cannot_claim_observations(self):
        for kind, url in OWNER_LINKS.items():
            with self.subTest(kind=kind):
                content = {"kind": kind, "url": url}
                valid = self.attachment(content)
                self.assertEqual(self.upload({**valid, "runner": {"job": "fake"}}).status_code, 422)
                forged = {**valid, "content": {**content, "passed": True}}
                self.assertEqual(self.upload(forged).status_code, 422)
                self.assertEqual(self.upload(valid).status_code, 200)
                report = self.report()
                self.assertNotEqual(report["digest"], valid["digest"])
                item = report["items"][-1]
                self.assertEqual(item["content"], content)
                self.assertEqual((item["criterion"], item["by"]), ("C2", "owner"))
                self.assertNotIn("runner", item)
                self.assertEqual(self.upload(self.attachment(content)).status_code, 409)
        self.assertEqual(self.task["status"]["run"]["checks"], [])
        self.assertNotIn("evaluation", self.task["spec"])

    def test_owner_links_require_the_matching_provider_page_and_canonical_url(self):
        body = self.attachment()
        for kind, url in OWNER_LINKS.items():
            page = url.rsplit("/", 1)[0]
            for invalid in (
                *[other for other in OWNER_LINKS.values() if other != url],
                "javascript:alert(1)",
                url.replace("https:", "http:"),
                url.replace(".com/", ".com@other.invalid/"),
                url.replace(".com/", ".com.other.invalid/"),
                url.replace(".com/", ".com:443/"),
                url.replace(".com/", ".com/../"),
                url.replace(".com/", ".com/%2e%2e/"),
                url.replace(".com/", ".com//"),
                url.replace("https://", "https://token@"),
                url + "?token=demo",
                url + "#details",
                url + "/jobs/123",
                page + "/0",
                page + "/012",
                page + "/12345678901234",
            ):
                with self.subTest(kind=kind, invalid=invalid):
                    item = {**body, "content": {"kind": kind, "url": invalid}}
                    self.assertEqual(self.upload(item).status_code, 422)
        for kind, url in (
            ("link", OWNER_LINKS["pull-request"]),
            ("pull-request", "https://github.com/example/../pull/25"),
            ("gitlab-pipeline", "https://gitlab.com/group/-/pipelines/1"),
            ("gitlab-pipeline", "https://gitlab.com/group/project/pipelines/1"),
            ("gitlab-pipeline", "https://gitlab.com/" + "group/" * 50 + "project/-/pipelines/1"),
        ):
            self.assertEqual(self.upload({**body, "content": {"kind": kind, "url": url}}).status_code, 422)
        self.rancher.patch.assert_not_called()

    def test_lab_upload_has_exact_scope_and_integrity_but_cannot_set_a_run_check(self):
        sha = hashlib.sha256(base64.b64decode(PNG)).hexdigest()
        lab = {
            "kind": "lab",
            "target": self.report()["labTarget"],
            "criterion": "C2",
            "scenario": "source-paused",
            "scope": "persistent",
            "environment": "env",
            "trial": "try1",
            "build": "b" * 64,
            "browser": "Chromium",
            "started": 10,
            "finished": 15,
            "sourceBefore": "e" * 64,
            "sourceAfter": "e" * 64,
            "httpStatus": 201,
            "draftPreserved": False,
            "submissions": 1,
            "before": PNG,
            "after": PNG,
            "beforeSHA256": sha,
            "afterSHA256": sha,
        }
        for bad, code in [
            ({"target": "1" * 64}, 409),
            ({"criterion": "C1"}, 409),
            ({"beforeSHA256": "0" * 64}, 422),
            ({"scenario": "source-changed"}, 422),
            ({"finished": 1}, 422),
            ({"passed": True}, 422),
            ({"command": "unavailable"}, 422),
        ]:
            self.assertEqual(self.upload(self.attachment({**lab, **bad})).status_code, code)
        self.assertEqual(self.upload(self.attachment(lab)).status_code, 200)
        info = self.report()
        self.assertEqual(info["labTarget"], lab["target"])
        self.assertNotIn(PNG, str(info))
        item = info["items"][0]
        self.assertFalse(item["content"]["draftPreserved"])
        self.assertEqual(info["criteria"][1]["signal"], {"kind": "unexpected-lab", "item": item["id"]})
        self.assertEqual(self.client.get(URL + "/evidence/" + item["id"] + "/after").status_code, 200)
        self.assertEqual(self.task["status"]["run"]["checks"], [])
        self.assertNotIn("evaluation", self.task["spec"])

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
