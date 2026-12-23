"""Offline tests for the operator boundary and publication of one Studio check."""

import base64
import hashlib
import json
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch

from cryptography.fernet import Fernet
from hybridteam_workspace.store import Store

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import evidence_runner as runner
from ephemeral import Trial
from evidence_job import Capture, TrialError, read_record

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
IMAGE = "localhost/hybridteam-evidence@sha256:" + "a" * 64
BUILD = "e" * 64
UID = "3b45d44b-ac1b-4ebc-bb33-d89af2d133ac"


def delivery():
    settings = {
        "harnessRef": "h",
        "workerPool": "pool",
        "sandboxClass": "sandbox",
        "executorBinding": "model",
        "model": "local",
        "provider": "test",
        "instructions": "Write tests.",
    }
    components = [
        {
            "category": c,
            "name": c.lower(),
            "version": "1",
            "uid": c,
            "generation": 1,
            "reference": "ollama://local@sha256:abc",
            "settings": settings,
        }
        for c in ("Model", "Harness", "Runtime", "Skill")
    ]
    spec = {
        "requestedBy": "owner",
        "request": "Design tests",
        "action": "run",
        "brief": {"outcome": "Compare drafts", "acceptance": "Preserve edits."},
        "requirements": {"source": "brief"},
    }
    plan = {
        "ready": True,
        "source": "brief",
        "gaps": [],
        "destinationAccess": {},
        "agent": "test-agent",
        "agentVersion": "1",
        "agentUID": "test",
        "agentGeneration": 1,
        "templateRef": "kagent/engineer",
        "runtimeBinding": {"agent": "kagent/engineer", "agentRevision": "v1"},
        "components": components,
    }
    plan["fingerprint"] = runner.fingerprint(
        {"plan": plan, "brief": spec["brief"], "requirements": spec["requirements"]}
    )
    execution = "ht-" + hashlib.sha256((UID + plan["fingerprint"]).encode()).hexdigest()[:22]
    run = {
        **plan["runtimeBinding"],
        "executionId": execution,
        "state": "TASK_STATE_COMPLETED",
        "taskId": "a",
        "sessionId": "b",
        "result": "A proposed test.",
        "toolCalls": [],
        "checks": [{"passed": True}],
        "model": "local",
        "modelProvider": "test",
        "modelConfig": "model",
        "modelDigest": "abc",
        "harness": "h",
        "workerPool": "pool",
        "sandboxClass": "sandbox",
        "skills": [
            {
                "name": "skill",
                "version": "1",
                "instructions": "Write tests.",
                "sha256": hashlib.sha256(b"Write tests.").hexdigest(),
            }
        ],
    }
    status = {
        "phase": "Succeeded",
        "observedGeneration": 3,
        "classification": "engineering",
        "confirmedBy": "owner",
        "startedBy": "owner",
        "executionId": execution,
        "plan": plan,
        "run": run,
    }
    return {
        "metadata": {
            "name": "example",
            "namespace": runner.PROJECT,
            "generation": 3,
            "uid": UID,
            "resourceVersion": "4",
        },
        "status": status,
        "spec": spec,
    }


class RunnerTest(unittest.TestCase):
    def setUp(self):
        self.task = delivery()
        self.store = Store(self.enterContext(tempfile.TemporaryDirectory()), Fernet.generate_key(), "project")
        self.grant = runner.arguments(
            [
                "--task",
                "example",
                "--uid",
                UID,
                "--plan",
                self.task["status"]["plan"]["fingerprint"],
                "--image",
                IMAGE,
                "--build",
                BUILD,
                "--check",
                "C1=source-changed",
            ]
        )
        self.api = Mock()
        self.api.request.side_effect = lambda _: deepcopy(self.task)
        self.api._command.side_effect = self.publish
        self.execute = self.enterContext(patch("evidence_runner.ephemeral.execute", side_effect=self.capture))
        self.enterContext(patch("evidence_runner.emit"))

    def publish(self, *args, body):
        self.assertIn("--patch-file=/dev/stdin", args)
        self.assertEqual(list(body), ["metadata"])
        self.assertEqual(body["metadata"]["uid"], UID)
        self.assertEqual(body["metadata"]["resourceVersion"], "4")
        self.task["metadata"].update(body["metadata"])
        return json.dumps(self.task)

    def capture(self, api, trial, cancelled, *, workload):
        sha = hashlib.sha256(base64.b64decode(PNG)).hexdigest()
        workload.result = {
            "kind": "lab",
            "scope": "feature",
            "environment": "a",
            "trial": "b",
            "build": BUILD,
            "target": workload.target,
            "criterion": "C1",
            "scenario": "source-changed",
            "browser": "test",
            "started": 1,
            "finished": 2,
            "sourceBefore": "a" * 64,
            "sourceAfter": "b" * 64,
            "httpStatus": 201,
            "draftPreserved": False,
            "submissions": 1,
            "before": PNG,
            "after": PNG,
            "beforeSHA256": sha,
            "afterSHA256": sha,
        }
        return {
            "setup": {"namespaceUID": "a", "jobUID": "b"},
            "test": {"state": "passed", "podUID": "c", "imageID": IMAGE},
            "cleanup": {"state": "absent", "confirmedAt": "now"},
        }

    def collect(self):
        runner.collect(self.api, self.store, self.grant, "owner", lambda: False, "f" * 40)

    def test_unexpected_behavior_remains_visible_and_replay_is_a_noop(self):
        self.collect()
        self.collect()
        self.execute.assert_called_once()
        self.api._command.assert_called_once()
        report = runner.review(self.task, self.store)
        (item,) = report["items"]
        self.assertEqual(item["runner"]["executionId"], self.task["status"]["executionId"])
        self.assertFalse(item["content"]["draftPreserved"])
        self.assertEqual(item["content"]["httpStatus"], 201)
        self.assertNotIn("evaluation", self.task["spec"])

    def test_wrong_owner_task_plan_session_skill_or_verdict_never_launches(self):
        for key, changes in [
            ("metadata", {"uid": "replaced"}),
            ("spec", {"requestedBy": "other"}),
            ("spec", {"brief": {}}),
            ("spec", {"evaluation": {"verdict": "accepted"}}),
            ("status", {"phase": "Failed"}),
            ("run", {"sessionId": ""}),
            ("run", {"executionId": "other"}),
            ("run", {"skills": []}),
        ]:
            self.task = delivery()
            (self.task["status"]["run"] if key == "run" else self.task[key]).update(changes)
            with self.subTest(changes=changes), self.assertRaises((TrialError, runner.InvalidDraft)):
                self.collect()
        self.execute.assert_not_called()

    def test_changed_review_or_unconfirmed_cleanup_never_publishes(self):
        def interfere(*args, **kwargs):
            result = self.capture(*args, **kwargs)
            self.task["spec"]["evaluation"] = {"verdict": "needs-work"}
            return result

        self.execute.side_effect = interfere
        with self.assertRaises(TrialError):
            self.collect()
        self.task = delivery()
        self.execute.side_effect = None
        self.execute.return_value = {"cleanup": {"state": "unconfirmed"}}
        with self.assertRaises(TrialError):
            self.collect()
        self.api._command.assert_not_called()

    def test_fixed_job_log_framing_and_image_identity(self):
        self.assertEqual(read_record('info\nHT1 {"n":\nHT1 2}\nHT1-END\n'), {"n": 2})
        for log in ("", "HT1 {}", "HT1 {}\nHT1-END\nHT1-END"):
            with self.assertRaises(TrialError):
                read_record(log)
        with self.assertRaises(TrialError):
            Capture(self.api, IMAGE, BUILD, "f" * 64, "C1", "arbitrary")
        job = Capture(self.api, IMAGE, BUILD, "f" * 64, "C1", "source-paused")
        trial = Trial("example", "project", "f" * 40)
        spec = job.job(trial.name, trial.labels, trial.annotations)["spec"]["template"]["spec"]
        self.assertFalse(spec["automountServiceAccountToken"])
        self.assertEqual(spec["containers"][0]["imagePullPolicy"], "Never")
        self.assertEqual(spec["containers"][0]["command"][-1], "source-paused")
        alias = "localhost/index@sha256:" + "d" * 64
        self.api.request.side_effect = None
        self.api.request.return_value = {"status": {"images": [{"names": [IMAGE]}, {"names": [alias]}]}}
        self.assertFalse(job.image_matches(alias))
        self.api.request.return_value = {"status": {"images": [{"names": [IMAGE, alias]}]}}
        self.assertTrue(job.image_matches(alias))
