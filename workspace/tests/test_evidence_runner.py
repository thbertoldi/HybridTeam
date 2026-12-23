"""Offline tests for the operator boundary and publication of one Studio check."""

import base64
import hashlib
import json
import os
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
from ephemeral_kube import NODE
from evidence_job import Capture, TrialError, read_record

PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
IMAGE = "localhost/hybridteam-evidence@sha256:" + "a" * 64
BUILD = "e" * 64
REVISION = "f" * 40
SOURCE = {"revision": REVISION, "build": BUILD, "entrypointSHA256": "b" * 64}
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
        self.args = [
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
        self.grant = runner.arguments([*self.args, "--revision", REVISION])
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
        self.assertEqual(trial.revision, workload.source["revision"])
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
            "test": {"state": "passed", "podUID": "c", "imageID": IMAGE, **SOURCE},
            "cleanup": {"state": "absent", "confirmedAt": "now"},
        }

    def collect(self):
        runner.collect(self.api, self.store, self.grant, "owner", lambda: False, SOURCE)

    def test_unexpected_behavior_remains_visible_and_replay_is_a_noop(self):
        self.collect()
        self.collect()
        self.execute.assert_called_once()
        self.api._command.assert_called_once()
        report = runner.review(self.task, self.store)
        (item,) = report["items"]
        self.assertEqual(item["runner"]["executionId"], self.task["status"]["executionId"])
        self.assertTrue(SOURCE.items() <= item["runner"].items())
        self.assertEqual((item["runner"]["image"], item["runner"]["imageID"]), (IMAGE, IMAGE))
        self.assertFalse(item["content"]["draftPreserved"])
        self.assertEqual(item["content"]["httpStatus"], 201)
        self.assertNotIn("evaluation", self.task["spec"])

    def test_same_build_from_another_commit_or_image_needs_a_new_capture(self):
        self.collect()
        for key, value in (("revision", "d" * 40), ("image", IMAGE[:-1] + "c")):
            grant = deepcopy(self.grant)
            setattr(grant, key, value)
            with self.subTest(key):
                _, pending = runner.authorized_report(self.task, self.store, grant, "owner")
                self.assertEqual(pending, grant.checks)

    def test_preview_stays_offline_but_run_requires_a_verified_commit_and_build(self):
        env = {
            "HT_NAMESPACE": runner.PROJECT,
            "HT_CLUSTER": "c-42dx9",
            "HT_RANCHER_PUBLIC": "https://example.invalid",
            "HT_DATA": str(self.store.path.parent),
        }
        with (
            patch("sys.stderr"),
            patch("evidence_runner.signal.signal"),
            patch.dict(os.environ, env),
            patch("evidence_runner.LocalKind") as cluster,
            patch("evidence_runner.prepare_studio") as rebuild,
        ):
            self.assertEqual(runner.main(self.args), 0)
            for extra in ([], ["--revision", "HEAD"], ["--revision", REVISION[:7]]):
                with self.subTest(extra), self.assertRaises(SystemExit):
                    runner.main([*self.args, "--run", *extra])
            rebuild.assert_not_called()
            for changes in ({"build": "a" * 64}, {"revision": "a" * 40}):
                rebuild.return_value = {**SOURCE, **changes}
                self.assertEqual(runner.main([*self.args, "--run", "--revision", REVISION]), 1)
            cluster.assert_not_called()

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

    def test_changed_trial_revision_never_publishes(self):
        def mismatch(*args, **kwargs):
            result = self.capture(*args, **kwargs)
            result["test"]["revision"] = "d" * 40
            return result

        self.execute.side_effect = mismatch
        with self.assertRaises(TrialError):
            self.collect()
        self.api._command.assert_not_called()

    def test_fixed_job_log_framing_and_image_identity(self):
        self.assertEqual(read_record('info\nHT1 {"n":\nHT1 2}\nHT1-END\n'), {"n": 2})
        for log in ("", "HT1 {}", "HT1 {}\nHT1-END\nHT1-END"):
            with self.assertRaises(TrialError):
                read_record(log)
        with self.assertRaises(TrialError):
            Capture(self.api, IMAGE, SOURCE, "f" * 64, "C1", "arbitrary")
        job = Capture(self.api, IMAGE, SOURCE, "f" * 64, "C1", "source-paused")
        trial = Trial("example", "project", REVISION)
        with self.assertRaises(TrialError):
            job.job(trial.name, trial.labels, {**trial.annotations, "hybridteam.local/revision": "a" * 40})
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

    def test_job_requires_its_own_source_receipt_and_only_the_scratch_mount(self):
        trial = Trial("example", "project", REVISION)
        capture = Capture(self.api, IMAGE, SOURCE, "f" * 64, "C1", "source-paused")
        job = capture.job(trial.name, trial.labels, trial.annotations)
        job["status"] = {
            "conditions": [{"type": "Complete", "status": "True"}],
            "succeeded": 1,
            "startTime": "start",
            "completionTime": "end",
        }
        pod = job["spec"]["template"]
        pod["spec"]["nodeName"] = NODE
        pod["metadata"].update(uid="pod-uid", name="runtime-check-xyz")
        pod["status"] = {
            "containerStatuses": [
                {"name": "runtime-check", "imageID": IMAGE, "state": {"terminated": {"exitCode": 0}}}
            ]
        }
        self.api.request.side_effect = self.api._command.side_effect = None
        self.api.request.return_value = pod
        content = {
            "scope": "feature",
            "target": capture.target,
            "criterion": capture.criterion,
            "scenario": capture.scenario,
            "environment": trial.run_id,
            "build": BUILD,
        }

        def receive(record):
            self.api._command.return_value = "HT1 " + json.dumps(record) + "\nHT1-END\n"
            return capture.outcome(job, [pod])

        for source in (
            None,
            {**SOURCE, "revision": "a" * 40},
            {**SOURCE, "build": "a" * 64},
            {**SOURCE, "entrypointSHA256": "a" * 64},
        ):
            with self.subTest(source), self.assertRaises(TrialError):
                receive({"source": source, "content": content} if source else content)
        with self.assertRaises(TrialError):
            receive({"source": SOURCE, "content": {**content, "build": "c" * 64}})
        record = {"source": SOURCE, "content": content}
        mount = pod["spec"]["containers"][0]["volumeMounts"][0]
        with patch.dict(mount, mountPath="/workspace"), self.assertRaises(TrialError):
            receive(record)
        self.assertIsNone(capture.result)
        receipt = receive(record)
        self.assertTrue(SOURCE.items() <= receipt.items())
        self.assertEqual(capture.result, content)
