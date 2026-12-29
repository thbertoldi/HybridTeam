"""Exercise the Studio document worker through the local adapter with a synthetic CLI."""

import json
import subprocess
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from hybridteam_workspace.evidence import REVIEWED, fingerprint, review

from lab import pilot_documents as documents

SCOPE = {"model": "test-model", "effort": "high", "memory": True, "file": "unused.py", "baseCommit": "unused"}
EXECUTION = "ht-" + "a" * 32
REFERENCE = {"digest": "c" * 64, "revision": 2, "title": "Intake", "body": "Record the batch ID."}
PROPOSAL = {
    "summary": "The procedure separates intake from inspection.",
    "artifact": "# Intake\n1. Record the batch ID.\n2. Inspect the seal.",
    "criterionLinks": [],
    "reviewCriteria": ["Compare the first step with the intake record.", "Check who can inspect the seal."],
    "limits": ["The inspection role still needs confirmation."],
}


def task():
    return {
        "metadata": {
            "name": "studio-doc", "uid": "document-uid", "namespace": "engineering",
            "generation": 2, "resourceVersion": "2", "annotations": {},
        },
        "spec": {
            "request": "Draft an intake procedure.",
            "requestedBy": "operator",
            "action": "plan",
            "planRevision": 1,
            "brief": {
                "outcome": "Write a two-step procedure.",
                "context": "Intake at the Montréal warehouse.",
                "constraints": "Use the supplied intake record.",
                "acceptance": "Identify the batch.\n\nDescribe the inspection.",
            },
            "requirements": {"source": "brief"},
        },
        "status": {"classification": "document", "phase": "AwaitingConfirmation", "observedGeneration": 2},
    }


class DocumentWorker(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.task = task()
        self.answer = PROPOSAL
        self.extra_events = []
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("No external commands")))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.invoke = self.enterContext(patch("subprocess.run", side_effect=self.codex))

    def codex(self, args, **options):
        self.assertEqual(args[:2], ["codex", "exec"])
        self.assertEqual(args[args.index("--model") + 1], SCOPE["model"])
        self.assertIn('model_reasoning_effort="high"', args)
        schema = Path(args[args.index("--output-schema") + 1])
        self.assertEqual(json.loads(schema.read_text()), documents.SCHEMA)
        self.assertFalse(documents.SCHEMA["additionalProperties"])
        events = [
            {"type": "thread.started"},
            {"type": "turn.started"},
            *self.extra_events,
            {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(self.answer)}},
            {"type": "turn.completed", "usage": {"input_tokens": 80, "cached_input_tokens": 0, "output_tokens": 50}},
        ]
        return subprocess.CompletedProcess(args, 0, stdout="\n".join(map(json.dumps, events)).encode())

    def prepare(self, reference=None):
        if reference:
            self.task["spec"]["referenceDigest"] = reference["digest"]
        return documents.prepare(self.task, SCOPE, reference)

    def deliver(self):
        self.task["spec"]["requirements"].update(materials="Inspection starts with the seal.")
        job = self.prepare(REFERENCE)
        self.task["spec"]["action"] = "run"
        self.task["status"].update(phase="Running", executionId=EXECUTION)
        self.assertTrue(documents.work(job, self.root, execution_id=EXECUTION))
        self.invoke.assert_called_once()
        self.assertEqual(self.invoke.call_args.kwargs["input"].decode(), job.prompt)
        return self.task["status"]["run"]

    def test_catalog_profile_and_plan_describe_the_same_author_without_a_repository(self):
        scope = {"model": "another-model", "effort": "max"}
        profile = documents.profile(scope)
        self.assertEqual(set(profile), {"agent", "agentVersion", "requiredCapabilities", "summary", "components"})
        documents.prepare(self.task, scope, None)
        plan = self.task["status"]["plan"]
        self.assertEqual({key: plan[key] for key in profile}, profile)
        model, harness, runtime = profile["components"]
        self.assertEqual(model["settings"], {"requestedModel": "another-model", "effort": "max"})
        self.assertEqual(harness["settings"]["shell"], "disabled")
        self.assertEqual(runtime["category"], "Runtime")
        self.invoke.assert_not_called()

    def test_plan_uses_only_the_brief_and_optional_text_and_survives_dispatch_bookkeeping(self):
        job = self.prepare()
        self.assertIsInstance(job, documents.worker.Job)
        self.assertIs(job.task, self.task)
        self.assertEqual((job.source, job.test), ("", ""))
        spec, status = self.task["spec"], self.task["status"]
        plan = status["plan"]
        self.assertEqual((status["phase"], plan["agent"], plan["source"]), ("Planned", "codex-document-author", "brief"))
        self.assertFalse({"baseCommit", "sourceFiles", "origin", "memoryReference"} & plan.keys())
        self.assertEqual(plan["scopeSha256"], fingerprint({"document": "document-uid"}))
        self.assertEqual(plan["fingerprint"], fingerprint({k: v for k, v in plan.items() if k != "fingerprint"}))
        self.assertEqual(plan["deliveryContract"]["criterionIds"], {"C1": "Identify the batch.", "C2": "Describe the inspection."})
        self.assertEqual(json.loads(job.prompt.splitlines()[-1]), {"request": spec["request"], "brief": spec["brief"]})
        status.update(confirmedAt="later", observedGeneration=3)
        self.task["metadata"].update(generation=3, resourceVersion="3")
        self.assertEqual(self.prepare().prompt, job.prompt)
        self.assertEqual(status["plan"], plan)
        spec["requirements"]["materials"] = "Additional context"
        self.prepare()
        self.assertNotEqual(status["plan"]["fingerprint"], plan["fingerprint"])
        self.invoke.assert_not_called()

    def test_delivery_keeps_the_agent_proposal_separate_from_runtime_checks(self):
        run = self.deliver()
        files = {p.name for p in self.root.iterdir()}
        self.assertEqual(files, {"task.json", "document.json"})
        self.assertEqual(json.loads((self.root / "task.json").read_text()), self.task)
        self.assertEqual(json.loads((self.root / "document.json").read_text()), PROPOSAL)
        self.assertEqual(run["document"], PROPOSAL)
        self.assertEqual(run["documentSha256"], fingerprint(PROPOSAL))
        self.assertEqual(run["referenceSha256"], fingerprint(REFERENCE))
        self.assertEqual(run["executionId"], EXECUTION)
        self.assertEqual(run["agent"], documents.AGENT)
        self.assertEqual((run["model"], run["modelSource"], run["effort"]), ("test-model", "requested", "high"))
        self.assertEqual(run["usage"], {"inputTokens": 80, "cachedInputTokens": 0, "outputTokens": 50})
        self.assertEqual(run["toolCalls"], [])
        self.assertNotIn("codeChange", run)
        self.assertNotIn("evaluation", self.task["status"])
        for text in (PROPOSAL["summary"], PROPOSAL["artifact"], *PROPOSAL["reviewCriteria"], *PROPOSAL["limits"]):
            self.assertIn(text, run["result"])
            self.assertNotIn(text, json.dumps(run["checks"]))
        review_data = review(self.task, None)
        self.assertEqual(review_data["profiles"], ["docs"])
        self.assertEqual([c["signal"]["kind"] for c in review_data["criteria"]], ["missing", "missing"])
        self.assertEqual({i["field"]: i["role"] for i in review_data["inputs"]},
                         dict.fromkeys(("request", "brief", "materials", "memoryReference"), "sent"))
        documents.verify(self.root, self.task)
        self.invoke.assert_called_once()

    def test_full_256_kib_utf8_artifact_preserves_typography_and_line_endings(self):
        prefix = "“Batch\u00a042” — 10\u202fkg\r\n"
        remaining = 256 * 1024 - len(prefix.encode("utf-8"))
        artifact = prefix + "é" * (remaining // 2) + "x" * (remaining % 2)
        self.answer = {
            "summary": "Intake\u00a0summary",
            "artifact": artifact,
            "criterionLinks": [],
            "reviewCriteria": ["Confirm the 10\u202fkg weight."],
            "limits": ["The scale’s accuracy is unknown."],
        }
        job = self.prepare()
        self.assertTrue(documents.work(job, self.root, EXECUTION))
        self.assertEqual(self.task["status"]["run"]["document"], self.answer)
        self.assertIn(artifact, self.task["status"]["run"]["result"])
        self.assertEqual(json.loads((self.root / "document.json").read_bytes()), self.answer)
        documents.verify(self.root, self.task)

        oversized = self.root / "oversized"
        oversized.mkdir()
        self.answer["artifact"] += "x"
        job = documents.prepare(task(), SCOPE, None)
        self.assertFalse(documents.work(job, oversized, EXECUTION))
        self.assertFalse((oversized / "document.json").exists())
        self.assertNotIn("document", job.task["status"]["run"])

    def test_evaluation_does_not_replace_or_detach_the_original_receipt(self):
        self.deliver()
        meta, spec, status = self.task["metadata"], self.task["spec"], self.task["status"]
        meta["annotations"][REVIEWED] = review(self.task, None)["digest"]
        meta.update(resourceVersion="7", generation=3)
        spec["evaluation"] = {"verdict": "needs-work", "comment": "Name the inspector."}
        status.update(observedGeneration=3, evaluation={**spec["evaluation"], "by": "operator", "at": "later"})
        documents.verify(self.root, self.task)
        for field, value in (
            ("metadata.uid", "different"),
            ("spec.requirements.materials", "changed"),
            ("status.plan.memoryReference.body", "changed"),
            ("status.plan.fingerprint", "0" * 64),
            ("status.executionId", "other"),
            ("status.run.usage.inputTokens", 0),
            ("status.run.model", "other"),
            ("status.run.checks", []),
            ("status.run.document.artifact", "changed"),
            ("status.run.result", "different"),
        ):
            with self.subTest(field=field), self.assertRaises(ValueError):
                copy = deepcopy(self.task)
                *parents, key = field.split(".")
                target = copy
                for name in parents:
                    target = target[name]
                target[key] = value
                documents.verify(self.root, copy)
        meta["annotations"][REVIEWED] = "0" * 64
        with self.assertRaises(ValueError):
            documents.verify(self.root, self.task)
        del meta["annotations"][REVIEWED]
        with self.assertRaises(ValueError):
            documents.verify(self.root, self.task)

    def test_saved_run_cannot_acquire_a_verdict_or_invent_a_runtime_observation(self):
        run = self.deliver()
        path = self.root / "task.json"
        modified = deepcopy(self.task)
        modified["status"]["evaluation"] = {"verdict": "accepted"}
        path.write_text(json.dumps(modified))
        with self.assertRaises(ValueError):
            documents.verify(self.root, self.task)
        run["checks"][0]["observed"] = "The content is correct."
        path.write_text(json.dumps(self.task))
        with self.assertRaises(ValueError):
            documents.verify(self.root, self.task)

    def test_original_prompt_can_only_be_verified_offline_with_the_complete_matching_plan(self):
        run = self.deliver()
        plan = self.task["status"]["plan"]
        saved = self.root / "task.json"
        # Original Studio instruction with this fixture's brief, materials and reviewed reference.
        original = "b78eac5a8f02050221b3e33b2236b44a42b613706de20d7b7f4ec76465887552"
        self.assertNotEqual(plan["promptSha256"], original)

        run["document"].pop("criterionLinks")
        run["documentSha256"] = documents.digest(run["document"])
        plan["schemaSha256"] = documents.digest(documents._PREVIOUS_SCHEMA)
        (self.root / "document.json").write_bytes(documents._document(run["document"], documents._PREVIOUS_SCHEMA))

        def save_snapshot(checksum):
            plan["promptSha256"] = run["promptSha256"] = checksum
            unsigned = {k: v for k, v in plan.items() if k != "fingerprint"}
            plan["fingerprint"] = run["planFingerprint"] = fingerprint(unsigned)
            saved.write_text(json.dumps(self.task))

        inputs = self.invoke.call_args.kwargs["input"].decode().splitlines()[-1]
        save_snapshot(documents.digest(documents._PREVIOUS_INSTRUCTION + "\n" + inputs))
        documents.verify(self.root, self.task)
        save_snapshot(original)
        documents.verify(self.root, self.task)
        self.invoke.assert_called_once()

        old_task = deepcopy(self.task)
        old_task["status"].pop("run")
        old_task["status"]["phase"] = "Planned"
        inputs = self.invoke.call_args.kwargs["input"].decode().splitlines()[-1]
        prompt = documents._ORIGINAL_INSTRUCTION + "\n" + inputs
        self.assertEqual(documents.digest(prompt), original)
        old_job = documents.worker.Job(old_task, "", "", prompt)
        folder = self.root / "new-run"
        folder.mkdir()
        self.assertFalse(documents.work(old_job, folder, EXECUTION))
        self.invoke.assert_called_once()

        save_snapshot("0" * 64)
        with self.assertRaises(ValueError):
            documents.verify(self.root, self.task)
        plan["deliveryContract"]["allowedOperations"].append("Publish elsewhere")
        save_snapshot(original)
        with self.assertRaises(ValueError):
            documents.verify(self.root, self.task)

    def test_missing_changed_or_linked_private_files_fail_verification(self):
        self.deliver()
        for name in ("task.json", "document.json"):
            path = self.root / name
            original = path.read_bytes()
            path.write_text("{}")
            with self.subTest(name=name, changed=True), self.assertRaises(ValueError):
                documents.verify(self.root, self.task)
            path.unlink()
            with self.subTest(name=name, missing=True), self.assertRaises(ValueError):
                documents.verify(self.root, self.task)
            other = self.root / "copy"
            other.write_bytes(original)
            path.symlink_to(other)
            with self.subTest(name=name, linked=True), self.assertRaises(ValueError):
                documents.verify(self.root, self.task)
            path.unlink()
            other.replace(path)

    def test_rechecks_the_plan_before_sending_anything(self):
        job = self.prepare(REFERENCE)
        self.task["spec"]["brief"]["acceptance"] = "A different requirement."
        self.assertFalse(documents.work(job, self.root, EXECUTION))
        self.invoke.assert_not_called()
        self.assertEqual(self.task["status"]["phase"], "Failed")
        self.assertNotIn("inputDigests", self.task["status"]["run"])
        self.assertNotIn("referenceSha256", self.task["status"]["run"])
        self.assertNotIn("sent", {i["role"] for i in review(self.task, None)["inputs"]})
        self.assertFalse((self.root / "document.json").exists())

    def test_requires_the_exact_selected_reference(self):
        self.task["spec"]["referenceDigest"] = "f" * 64
        for ref in (None, REFERENCE):
            with self.subTest(ref=ref), self.assertRaises(ValueError):
                documents.prepare(self.task, SCOPE, ref)
        self.invoke.assert_not_called()

    def test_invalid_proposals_retain_consumption_without_publishing_a_document(self):
        for key, value in (
            ("summary", " "), ("artifact", "\x00"), ("reviewCriteria", []),
            ("criterionLinks", [{"criterion": "C1", "quote": True}]), ("limits", [True]), ("checks", [{"passed": True}]), ("edits", []),
        ):
            with self.subTest(key=key):
                self.answer = {**PROPOSAL, key: value}
                folder = self.root / key
                folder.mkdir()
                job = documents.prepare(task(), SCOPE, None)
                self.assertFalse(documents.work(job, folder, EXECUTION))
                status = json.loads((folder / "task.json").read_text())["status"]
                self.assertEqual(status["phase"], "Failed")
                self.assertEqual(status["run"]["usage"]["inputTokens"], 80)
                self.assertNotIn("document", status["run"])
                self.assertFalse((folder / "document.json").exists())

    def test_executor_failure_is_sanitized_and_never_retried(self):
        self.invoke.side_effect = subprocess.TimeoutExpired("private invocation", 10)
        job = self.prepare()
        self.assertFalse(documents.work(job, self.root, EXECUTION))
        self.assertNotIn("private invocation", (self.root / "task.json").read_text())
        with self.assertRaises(ValueError):
            documents.work(job, self.root, EXECUTION)
        self.invoke.assert_called_once()

    def test_tool_activity_invalidates_the_turn(self):
        self.extra_events.append(
            {"type": "item.completed", "item": {"type": "command_execution", "command": "private"}}
        )
        self.assertFalse(documents.work(self.prepare(), self.root, EXECUTION))
        self.assertNotIn("private", (self.root / "task.json").read_text())
        self.assertFalse((self.root / "document.json").exists())
        self.invoke.assert_called_once()
