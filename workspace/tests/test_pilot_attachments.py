"""Exercise owner evidence in the offline pilot with synthetic documents, patches and model turns."""

import base64
import json
import sqlite3
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier, Event
from unittest.mock import patch

from hybridteam_workspace import evidence

if __package__:
    from . import test_direct_studio as documents
    from . import test_studio_dispatch as code
    from .test_evidence import FLOW, PNG
else:
    import test_direct_studio as documents
    import test_studio_dispatch as code
    from test_evidence import FLOW, PNG

CAPTURES = {"kind": "screenshots", "before": PNG, "after": PNG}
TEST = {"kind": "test", "expected": "Sealed", "observed": "Missing seal"}
METRIC = {"kind": "measurement", "unit": "ms", "before": 31, "after": 22}
LINK = {"kind": "github-issue", "url": "https://github.com/example/project/issues/14"}
PRIVATE = "Private operator observation"
ACCEPT = {"verdict": "accepted", "comment": "Checked the attached observations."}


def route(task):
    return "tasks/" + task["metadata"]["name"]


def attachment(task, content=FLOW, criterion="C1"):
    return {
        "uid": task["metadata"]["uid"],
        "revision": task["metadata"]["resourceVersion"],
        "digest": task["deliveryReview"]["digest"],
        "criterion": criterion,
        "title": "Owner check",
        "note": PRIVATE,
        "content": content,
    }


def attach(pilot, task, content=FLOW, criterion="C1"):
    pilot.post(route(task) + "/evidence", **attachment(task, content, criterion))
    return pilot.get(route(task))


class PilotAttachments(unittest.TestCase):
    def fixture(self, cls=documents.DirectStudio):
        pilot = cls()
        self.addCleanup(pilot.doCleanups)
        pilot.setUp()
        return pilot

    def test_owner_material_by_criterion_keeps_document_receipt_and_seals_the_review(
        self,
    ):
        p = self.fixture()
        with p.studio():
            task = p.finish(p.plan(p.brief()))
            path = p.state / "runs" / task["metadata"]["name"] / "task.json"
            original = path.read_bytes()
            url = route(task) + "/evidence"
            stale = attachment(task)
            for bad in (
                {"criterion": "C3"},
                {"runner": "external"},
                {"content": dict(CAPTURES, after="a")},
            ):
                p.post(url, 422, **(stale | bad))
            p.post(url, 409, **dict(stale, uid="other"))
            p.post(url, 409, **dict(stale, digest="0" * 64))
            current = task
            for content in (CAPTURES, TEST, METRIC, LINK, FLOW):
                before = current
                current = attach(p, before, content, "C2")
                self.assertNotEqual(
                    before["deliveryReview"]["digest"],
                    current["deliveryReview"]["digest"],
                )
                self.assertNotEqual(
                    before["metadata"]["resourceVersion"],
                    current["metadata"]["resourceVersion"],
                )
                self.assertEqual(current["metadata"]["generation"], task["metadata"]["generation"])
                self.assertEqual(current["status"], task["status"])
                p.post(url, 409, **attachment(current, content, "C2"))
            report = current["deliveryReview"]
            self.assertEqual(
                [row["content"]["kind"] for row in report["items"]],
                ["screenshots", "test", "measurement", "github-issue", "flow"],
            )
            for item in report["items"]:
                self.assertEqual(
                    (item["criterion"], item["by"], item["note"]),
                    ("C2", "operator", PRIVATE),
                )
                self.assertNotIn("runner", item)
            self.assertEqual(report["criteria"][1]["signal"]["kind"], "text-differs")
            self.assertNotIn(PRIVATE, str(report["inputs"]))
            p.post(url, 409, **stale)
            p.act(current, "evaluate", 409, **ACCEPT, evidenceDigest=stale["digest"])
            p.act(current, "evaluate", **ACCEPT, evidenceDigest=report["digest"])
            sealed = p.get(route(task))
            self.assertEqual(sealed["deliveryReview"]["reviewedDigest"], report["digest"])
            p.post(url, 409, **attachment(sealed))
            self.assertEqual(path.read_bytes(), original)
            self.assertEqual(len(p.turns), 1)

        with p.studio():
            self.assertEqual(p.get(route(task)), sealed)
            other = p.finish(p.plan(p.brief()))
            for side in ("before", "after"):
                suffix = "/evidence/" + report["items"][0]["id"] + "/" + side
                image = p.client.get("/api/" + route(task) + suffix)
                self.assertEqual(
                    (image.status_code, image.headers["content-type"]),
                    (200, "image/png"),
                )
                self.assertEqual(image.content, base64.b64decode(PNG))
                p.get(route(other) + suffix, 404)
            p.post("logout")
            p.get(route(task) + suffix, 401)
            p.post(route(other) + "/evidence", 401, **attachment(other))

    def test_only_one_concurrent_append_can_publish_a_revision(self):
        p = self.fixture()
        together = Barrier(2, timeout=5)
        publish = code.PilotProject.attach_evidence

        def simultaneous(*args):
            together.wait()
            return publish(*args)

        with p.studio(), ThreadPoolExecutor(max_workers=2) as pool:
            task = p.finish(p.plan(p.brief()))
            url = "/api/" + route(task) + "/evidence"
            with patch.object(code.PilotProject, "attach_evidence", simultaneous):
                requests = [
                    pool.submit(p.client.post, url, json=attachment(task, item)) for item in (FLOW, TEST)
                ]
                self.assertCountEqual([request.result().status_code for request in requests], [200, 409])
            latest = p.get(route(task))
            (item,) = latest["deliveryReview"]["items"]
            with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                self.assertEqual(db.execute("SELECT id FROM evidence").fetchall(), [(item["id"],)])
            p.act(
                task,
                "evaluate",
                409,
                **ACCEPT,
                evidenceDigest=task["deliveryReview"]["digest"],
            )

    def test_an_invalid_staged_png_rolls_back_the_entire_write(self):
        p = self.fixture()

        def corrupt(task, store, owner, body):
            uid = evidence.stage_evidence(task, store, owner, body)
            with store.db(write=True) as db:
                db.execute("UPDATE evidence SET after_png=? WHERE id=?", (b"changed", uid))
            return uid

        with p.studio():
            task = p.finish(p.plan(p.brief()))
            with patch("lab.pilot_project.stage_evidence", side_effect=corrupt):
                p.post(route(task) + "/evidence", 409, **attachment(task, CAPTURES))
            self.assertEqual(p.get(route(task)), task)
            with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                self.assertIsNone(db.execute("SELECT 1 FROM evidence").fetchone())

    def test_stale_operator_session_cannot_publish(self):
        p = self.fixture()
        publish = code.PilotProject.attach_evidence

        def revoked(*args):
            with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                db.execute("DELETE FROM sessions")
            return publish(*args)

        with p.studio():
            task = p.finish(p.plan(p.brief()))
            with patch.object(code.PilotProject, "attach_evidence", revoked):
                p.post(route(task) + "/evidence", 403, **attachment(task))
            with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                self.assertIsNone(db.execute("SELECT 1 FROM evidence").fetchone())

    def test_learning_uses_the_execution_only_and_rechecks_current_review_before_save_and_reuse(
        self,
    ):
        p = self.fixture()
        with p.studio():
            task = p.finish(p.plan(p.brief()))
            url = "memory/learning/" + task["metadata"]["name"]
            execution = task["status"]["executionId"]
            preview = p.get(url)
            annotated = attach(p, task, LINK)
            old = annotated["deliveryReview"]["digest"]
            p.post(url, 409, execution=execution, receipt=preview["receipt"], confirm=True)
            self.assertEqual(p.get(url), dict(preview, receipt=old))
            proposal = p.post(url, execution=execution, receipt=old, confirm=True)
            self.assertEqual(p.turns[1], preview["input"])
            current = attach(p, annotated, CAPTURES, "C2")
            receipt = current["deliveryReview"]["digest"]
            self.assertEqual(p.get(url), dict(proposal, receipt=receipt))
            self.assertEqual(
                p.post(url, execution=execution, receipt=receipt, confirm=True),
                p.get(url),
            )
            self.assertEqual(len(p.turns), 2)
            save = {
                "execution": execution,
                "proposalDigest": proposal["proposalDigest"],
            }
            p.post(url + "/draft", 409, **save, receipt=old)
            saved = p.post(url + "/draft", **save, receipt=receipt)
            (entry,) = p.get("memory")
            self.assertEqual(entry["origin"]["evidence"], preview["receipt"])
            approval = {"digest": saved["draftDigest"], "action": "approve"}
            p.post("memory/decision", 409, **approval)
            p.act(current, "evaluate", **ACCEPT, evidenceDigest=receipt)
            self.assertEqual(p.get("memory/references"), [])
            p.post("memory/decision", **approval)
        with p.studio():
            self.assertEqual(p.get(url), saved)
            self.assertEqual(len(p.get("usage")["learning"]), 1)
            (ref,) = p.get("memory/references")
            p.finish(p.plan(p.brief(), ref["digest"]))
            self.assertEqual(p.turns[-1]["reviewedReference"], ref)
            for hidden in (
                PRIVATE,
                LINK["url"],
                *[item["id"] for item in current["deliveryReview"]["items"]],
            ):
                self.assertNotIn(hidden, str([p.turns, entry, saved, ref]))

    def test_review_change_during_learning_preserves_usage_without_retrying_the_call(self):
        p = self.fixture()
        started, release = Event(), Event()

        def turn(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return documents.LESSON, {"inputTokens": 55}

        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            task = p.finish(p.plan(p.brief()))
            url = "memory/learning/" + task["metadata"]["name"]
            execution = task["status"]["executionId"]
            with patch("lab.pilot_learning.codex_exec.execute", side_effect=turn) as model:
                pending = pool.submit(
                    p.post,
                    url,
                    409,
                    execution=execution,
                    receipt=task["deliveryReview"]["digest"],
                    confirm=True,
                )
                try:
                    self.assertTrue(started.wait(5))
                    current = attach(p, task, TEST)
                finally:
                    release.set()
                pending.result()
                receipt = current["deliveryReview"]["digest"]
                result = p.post(url, execution=execution, receipt=receipt, confirm=True)
                self.assertEqual((result["state"], result["usage"]), ("failed", {"inputTokens": 55}))
                self.assertNotIn("document", result)
                self.assertEqual(p.get("usage")["learning"][0]["inputTokens"], 55)
                model.assert_called_once()

    def test_code_case_and_curated_notes_require_intact_review_even_after_restart(self):
        p = self.fixture(code.StudioDispatch)
        with p.studio():
            task = p.finish(p.plan())
            notes = p.suggestions()
            current = attach(p, task, CAPTURES)
            self.assertEqual(p.get("memory"), notes)
            p.decide(notes[0], expected=409)
            p.act(current, "case-draft", 422, **code.LESSON)
            accepted = p.evaluate_fixture(current)
            case = p.act(accepted, "case-draft", **code.LESSON)
            self.assertEqual(
                case["spec"]["settings"]["evidenceDigest"],
                current["deliveryReview"]["digest"],
            )
            self.assertFalse(case["spec"]["enabled"])
            p.decide(notes[0])
        with p.studio():
            (ref,) = p.get("memory/references")
            uid = current["deliveryReview"]["items"][0]["id"]
            for value in (PRIVATE, uid, PNG):
                self.assertNotIn(value, str([case, notes, ref]))
            with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                db.execute("UPDATE evidence SET before_png=? WHERE id=?", (b"changed", uid))
            self.assertEqual(p.client.get("/api/" + route(task)).status_code, 409)
            p.act(accepted, "case-draft", 409, **code.LESSON)
            self.assertEqual(p.get("memory/references"), [])
            self.assertTrue(all(note["blocked"] for note in p.get("memory")))
            p.execute.assert_called_once()

    def test_changed_capture_or_summary_blocks_assessment_and_learning(self):
        p = self.fixture()
        with p.studio():
            task = attach(p, p.finish(p.plan(p.brief())), CAPTURES)
            digest = task["deliveryReview"]["digest"]
            for change in (
                {"after_png": b"changed"},
                {"after_png": base64.b64decode(PNG), "summary": "{}"},
            ):
                with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                    db.execute(
                        "UPDATE evidence SET after_png=:after_png,summary=coalesce(:summary,summary)",
                        {"summary": None, **change},
                    )
                p.get(route(task), 409)
                p.act(task, "evaluate", 409, **ACCEPT, evidenceDigest=digest)
                p.post(route(task) + "/evidence", 409, **attachment(task))
                p.get("memory/learning/" + task["metadata"]["name"], 409)
            self.assertEqual(len(p.turns), 1)

    def test_decision_cannot_be_replayed_for_the_initial_execution_or_another_attachment_set(
        self,
    ):
        p = self.fixture(code.StudioDispatch)
        with p.studio():
            task = p.finish(p.plan())
            note = p.suggestions()[0]
            current = attach(p, task, CAPTURES)
            accepted = p.evaluate_fixture(current)
            p.decide(note)
            self.assertTrue(p.get("memory/references"))
            uid = current["deliveryReview"]["items"][0]["id"]
            for field in (evidence.ATTACHMENTS, evidence.REVIEWED, "phase"):
                edited = deepcopy(accepted)
                annotations = edited["metadata"]["annotations"]
                if field == evidence.ATTACHMENTS:
                    del annotations[field]
                elif field == evidence.REVIEWED:
                    annotations[field] = task["deliveryReview"]["digest"]
                else:
                    edited["status"]["phase"] = "Failed"
                with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                    db.execute("UPDATE pilot_tasks SET data=?", (json.dumps(edited),))
                self.assertEqual(p.client.get("/api/" + route(task)).status_code, 409)
                capture = "/api/" + route(task) + "/evidence/" + uid + "/before"
                self.assertEqual(p.client.get(capture).status_code, 409)
                p.act(accepted, "case-draft", 409, **code.LESSON)
                self.assertEqual(p.get("memory/references"), [])

    def test_changed_code_receipt_blocks_attachment_without_memory(self):
        p = self.fixture(code.StudioDispatch)
        with p.studio(memory=False):
            task = p.finish(p.plan())
            current = attach(p, task, TEST)
            path = p.state / "runs" / task["metadata"]["name"] / "task.json"
            saved = json.loads(path.read_bytes())
            saved["status"]["run"]["model"] = "different"
            path.write_text(json.dumps(saved))
            p.post(route(task) + "/evidence", 409, **attachment(current))
            p.act(
                current,
                "evaluate",
                409,
                **ACCEPT,
                evidenceDigest=current["deliveryReview"]["digest"],
            )
            p.execute.assert_called_once()
