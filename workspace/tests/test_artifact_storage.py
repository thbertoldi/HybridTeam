"""Capture retention, S3 isolation and the optional live round trip on a disposable bucket."""

import base64
import io
import json
import os
import sqlite3
import unittest
from importlib.util import find_spec
from unittest.mock import Mock, patch
from uuid import uuid4

from cryptography.fernet import Fernet
from fastapi import HTTPException
from hybridteam_workspace import artifact_gc, artifacts, evidence
from hybridteam_workspace.store import Store

if __package__:
    from . import test_evidence as fixture
    from . import test_pilot_attachments as pilot
else:
    import test_evidence as fixture
    import test_pilot_attachments as pilot

S3 = {
    "HT_ARTIFACT_STORE": "s3",
    "HT_ARTIFACT_RETENTION_DAYS": "7",
    "HT_ARTIFACT_S3_BUCKET": "studio-test",
    "HT_ARTIFACT_S3_REGION": "garage",
    "HT_ARTIFACT_S3_ENDPOINT": "http://127.0.0.1:9000",
    "HT_ARTIFACT_S3_ACCESS_KEY_ID": "synthetic",
    "HT_ARTIFACT_S3_SECRET_ACCESS_KEY": "synthetic-secret",
}
DATA = base64.b64decode(fixture.PNG)
SCOPE = "https://rancher.example.test/local/project"


class CaptureFixture(unittest.TestCase):
    def api(self):
        api = fixture.EvidenceApi()
        self.addCleanup(api.doCleanups)
        api.setUp()
        return api

    def upload(self, api):
        uid = api.task["metadata"]["uid"] = uuid4().hex
        self.assertEqual(api.upload(dict(api.attachment(pilot.CAPTURES), uid=uid)).status_code, 200)
        report = api.report()
        (item,) = report["items"]
        path = fixture.URL + "/evidence/" + item["id"]
        for side in ("before", "after"):
            image = api.client.get(path + "/" + side)
            self.assertEqual((image.status_code, image.content), (200, DATA))
        action = dict(
            pilot.ACCEPT, uid=uid, revision="8", action="evaluate", evidenceDigest=report["digest"]
        )
        return item, path, action

    def expire(self, api, item, path, action):
        with patch.object(evidence, "now", return_value=item["expiresAt"]):
            report = api.report()
            self.assertTrue(report["unavailable"])
            self.assertIsNone(report["digest"])
            self.assertTrue(report["items"][0]["expired"])
            self.assertEqual(api.client.get(path + "/before").status_code, 410)
            self.assertEqual(api.client.post(fixture.URL + "/actions", json=action).status_code, 409)
            self.assertNotIn("evaluation", api.task["spec"])


class Retention(CaptureFixture):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))

    def test_settings_fail_closed(self):
        for key, values in {
            "HT_ARTIFACT_STORE": ("s33", "sqlite"),
            "HT_ARTIFACT_RETENTION_DAYS": ("", "0", "-1", "3651", "1.1"),
            "HT_ARTIFACT_S3_BUCKET": ("bucket/prefix", "../test", "UPPER"),
            "HT_ARTIFACT_S3_ENDPOINT": (
                "http://objects.example",
                "http://127.0.0.1.evil",
                "https://user:pass@objects.example",
                "https://objects.example/path",
                "https://objects.example?token=leak",
                "https://",
            ),
        }.items():
            for value in values:
                with (
                    self.subTest(key=key, value=value),
                    patch.dict(os.environ, {**S3, key: value}),
                    self.assertRaises(ValueError),
                ):
                    artifacts.Artifacts.configure(SCOPE)
        for key in S3:
            with (
                patch.dict(os.environ, {k: v for k, v in S3.items() if k != key}),
                self.assertRaises(ValueError),
            ):
                artifacts.Artifacts.configure(SCOPE)

    def test_sqlite_removal_preserves_history_and_ignores_an_early_queue_entry(self):
        os.environ["HT_ARTIFACT_RETENTION_DAYS"] = "1"
        api = self.api()
        item, path, action = self.upload(api)
        self.assertEqual(item["expiresAt"], item["at"] + 86400)
        self.expire(api, item, path, action)
        with sqlite3.connect(api.db) as db:
            db.execute("UPDATE capture_expiry SET expires=1")
        self.assertEqual(artifact_gc.collect(api.db.parent, apply=True)["failed"], 1)
        with sqlite3.connect(api.db) as db:
            self.assertEqual(db.execute("SELECT before_png FROM evidence").fetchone()[0], DATA)
            db.execute("UPDATE capture_expiry SET expires=?", (item["expiresAt"],))
        with patch.object(artifact_gc, "now", return_value=item["expiresAt"]):
            self.assertEqual(artifact_gc.collect(api.db.parent), {"due": 1, "removed": 0, "failed": 0})
            self.assertEqual(artifact_gc.collect(api.db.parent, apply=True)["removed"], 1)
            self.assertEqual(artifact_gc.collect(api.db.parent, apply=True)["due"], 0)
        with sqlite3.connect(api.db) as db:
            self.assertEqual(
                db.execute("SELECT before_png,after_png FROM evidence").fetchone(), (None, None)
            )
        self.expire(api, item, path, action)

    def test_pilot_keeps_the_historical_decision_and_blocks_learning_after_expiry(self):
        p = pilot.documents.DirectStudio()
        self.addCleanup(p.doCleanups)
        p.setUp()
        os.environ["HT_ARTIFACT_RETENTION_DAYS"] = "1"
        with p.studio():
            task = pilot.attach(p, p.finish(p.plan(p.brief())), pilot.CAPTURES)
            saved = task["deliveryReview"]["digest"]
            p.act(task, "evaluate", **pilot.ACCEPT, evidenceDigest=saved)
        del os.environ["HT_ARTIFACT_RETENTION_DAYS"]
        item = task["deliveryReview"]["items"][0]
        with p.studio(), patch.object(evidence, "now", return_value=item["expiresAt"]):
            report = p.get(pilot.route(task))["deliveryReview"]
            self.assertEqual(report["reviewedDigest"], saved)
            self.assertTrue(report["unavailable"])
            p.get(pilot.route(task) + "/evidence/" + item["id"] + "/after", 410)
            p.get("memory/learning/" + task["metadata"]["name"], 409)


@unittest.skipUnless(find_spec("boto3"), "Install the s3 extra for SDK tests.")
class ObjectCaptures(CaptureFixture):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, S3, clear=True))
        self.client = self.enterContext(patch.object(artifacts, "s3_client")).return_value
        self.client.get_object.side_effect = lambda **_: {
            "ContentLength": len(DATA),
            "Body": io.BytesIO(DATA),
        }

    def test_remote_bytes_only_integrity_and_no_credential_leaks(self):
        api = self.api()
        item, path, action = self.upload(api)
        self.assertEqual(self.client.put_object.call_count, 2)
        self.assertEqual(item["expiresAt"], item["at"] + 7 * 86400)
        self.assertFalse(item["expired"])
        with sqlite3.connect(api.db) as db:
            before, after, summary = db.execute(
                "SELECT before_png,after_png,summary FROM evidence"
            ).fetchone()
        self.assertEqual((before, after), (None, None))
        for value in (fixture.PNG, "studio-test", "synthetic-secret", "127.0.0.1"):
            self.assertNotIn(value, summary + json.dumps(api.report()))
        self.assertNotIn("objectTarget", item)
        with patch.object(evidence, "now", return_value=item["at"] + 10):
            duplicate = dict(api.attachment(pilot.CAPTURES), uid=action["uid"])
            self.assertEqual(api.upload(duplicate).status_code, 409)
        self.client.get_object.reset_mock()
        self.expire(api, item, path, action)
        self.client.get_object.assert_not_called()
        self.client.get_object.side_effect = lambda **_: {
            "ContentLength": len(DATA),
            "Body": io.BytesIO(b"X" + DATA[1:]),
        }
        self.assertEqual(api.client.get(path + "/after").status_code, 404)
        self.assertEqual(api.client.post(fixture.URL + "/actions", json=action).status_code, 409)
        self.client.get_object.side_effect = OSError("synthetic-secret")
        failure = api.client.post(fixture.URL + "/actions", json=action)
        self.assertEqual(failure.status_code, 503)
        self.assertNotIn("synthetic-secret", failure.text)
        self.assertNotIn("evaluation", api.task["spec"])

    def test_failed_write_or_oversize_read_never_publishes_the_pair(self):
        api = self.api()
        self.client.put_object.side_effect = [None, OSError("synthetic-secret")]
        response = api.upload(api.attachment(pilot.CAPTURES))
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("synthetic-secret", response.text)
        self.client.put_object.side_effect = None
        stream = Mock()
        self.client.get_object.side_effect = lambda **_: {
            "ContentLength": artifacts.MAX_PNG + 1,
            "Body": stream,
        }
        self.assertEqual(api.upload(api.attachment(pilot.CAPTURES)).status_code, 503)
        stream.read.assert_not_called()
        stream.close.assert_called_once()
        api.rancher.patch.assert_not_called()
        with sqlite3.connect(api.db) as db:
            self.assertIsNone(db.execute("SELECT id FROM evidence").fetchone())

    def test_wrong_store_never_reads_or_deletes_and_partial_delete_retries(self):
        api = self.api()
        item, _, _ = self.upload(api)
        project = artifacts.Artifacts.configure(SCOPE).objects
        other = artifacts.Artifacts.configure("https://other.example/local/project").objects
        address = project.address(item["id"], "before")
        self.assertNotEqual(address, other.address(item["id"], "before"))
        self.client.get_object.reset_mock()
        self.enterContext(patch.object(artifact_gc, "now", return_value=item["expiresAt"]))
        with patch.dict(os.environ, {"HT_ARTIFACT_S3_BUCKET": "different"}):
            store = Store(api.db.parent, Fernet.generate_key(), SCOPE)
            with self.assertRaises(HTTPException):
                evidence.capture(store, evidence.binding(api.task), item["id"], "before")
            self.assertEqual(artifact_gc.collect(api.db.parent, apply=True)["failed"], 1)
        self.client.get_object.assert_not_called()
        self.client.delete_object.assert_not_called()
        self.client.delete_object.side_effect = [None, OSError()]
        self.assertEqual(artifact_gc.collect(api.db.parent, apply=True)["failed"], 1)
        self.client.delete_object.side_effect = None
        self.assertEqual(artifact_gc.collect(api.db.parent, apply=True)["removed"], 1)
        self.assertEqual(self.client.delete_object.call_args_list[2].kwargs, address)

    def test_legacy_blobs_read_after_upgrade_and_no_fallback_for_new_pairs(self):
        with patch.dict(os.environ, {}, clear=True):
            api = self.api()
            old, _, _ = self.upload(api)
        store = Store(api.db.parent, Fernet.generate_key(), SCOPE)
        self.assertEqual(evidence.capture(store, evidence.binding(api.task), old["id"], "before"), DATA)
        self.client.get_object.assert_not_called()
        api = self.api()
        new, _, _ = self.upload(api)
        with patch.dict(os.environ, {}, clear=True):
            local = Store(api.db.parent, Fernet.generate_key(), SCOPE)
            with self.assertRaises(HTTPException):
                evidence.capture(local, evidence.binding(api.task), new["id"], "after")


@unittest.skipUnless(os.getenv("HT_ARTIFACT_SMOKE") == "1", "Requires a dedicated S3 test bucket.")
class LiveStorage(CaptureFixture):
    def test_synthetic_pair(self):
        self.assertEqual(os.getenv("HT_ARTIFACT_STORE"), "s3")
        api = self.api()
        item, path, action = self.upload(api)
        with sqlite3.connect(api.db) as db:
            self.assertEqual(
                db.execute("SELECT before_png,after_png FROM evidence").fetchone(), (None, None)
            )
        self.expire(api, item, path, action)
        self.assertEqual(api.client.post(fixture.URL + "/actions", json=action).status_code, 200)
        with patch.object(artifact_gc, "now", return_value=item["expiresAt"]):
            self.assertEqual(
                artifact_gc.collect(api.db.parent, apply=True), {"due": 1, "removed": 1, "failed": 0}
            )
        for side in ("before", "after"):
            self.assertEqual(api.client.get(path + "/" + side).status_code, 404)
