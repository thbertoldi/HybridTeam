"""Exercise the parallel patch manager offline. Only in-memory turns may reach these tests."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from threading import Barrier
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import codex_check
import codex_exec as adapter
import codex_work as manager

BASE = "a" * 40
SOURCE = "value = 0\n"
PROPOSAL = {"summary": "Update a value.", "check": "Expect one.", "edits": [{"before": "0", "after": "1"}]}
VERSION = "codex-cli 0.179.0"


def events():
    return [
        {"type": "thread.started", "thread_id": "private"},
        {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(PROPOSAL)}},
        {
            "type": "turn.completed",
            "usage": {"input_tokens": 30, "cached_input_tokens": 0, "output_tokens": 5},
        },
    ]


def parse(lines):
    return adapter.parse_events("\n".join(json.dumps(line) for line in lines))


class Adapter(unittest.TestCase):
    def test_skill_blob_budget_is_separate_from_the_selected_source_file(self):
        path = manager.CHART + "skills/generate-evidence/SKILL.md"
        text = "É\n" * 30000
        size = str(len(text.encode()))
        with patch.object(manager, "git", side_effect=[f"100644 blob abc {path}", size, text]):
            self.assertEqual(manager.blob(BASE, path), text)
        with (
            patch.object(manager, "git", side_effect=["100644 blob abc file.py", size]),
            self.assertRaisesRegex(ValueError, "64 KiB"),
        ):
            manager.blob(BASE, "file.py")
        with (
            patch.object(manager, "git", side_effect=[f"100644 blob abc {path}", str(256 * 1024 + 1)]),
            self.assertRaisesRegex(ValueError, "256 KiB"),
        ):
            manager.blob(BASE, path)

    def test_single_answer_only_and_no_tool_calls(self):
        self.assertEqual(
            parse(events()), (PROPOSAL, {"inputTokens": 30, "cachedInputTokens": 0, "outputTokens": 5})
        )
        for bad in (
            events()[:-1],
            events() * 2,
            events() + [{"type": "error"}],
            events()[:2] + [{"type": "item.started", "item": {"type": "command_execution"}}] + events()[2:],
        ):
            with self.assertRaises(ValueError):
                parse(bad)
        rows = events()
        rows[-1]["usage"] = {"input_tokens": True, "output_tokens": -1}
        self.assertEqual(parse(rows)[1], {})

    def test_invoke_without_inheriting_tokens_or_running_in_checkout(self):
        answer = "\n".join(json.dumps(row) for row in events()).encode()
        with (
            patch.dict(os.environ, OPENAI_API_KEY="test-secret", KUBECONFIG="/private"),
            patch.object(
                adapter.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, answer)
            ) as run,
        ):
            adapter.execute("supplied source", "test-model", "high")
        args, kwargs = run.call_args
        self.assertNotIn("test-secret", str(run.call_args))
        self.assertNotIn("KUBECONFIG", kwargs["env"])
        self.assertNotIn("supplied source", args[0])
        self.assertEqual(kwargs["input"], b"supplied source")
        self.assertFalse(Path(kwargs["cwd"]).exists())
        for flag in ("--ignore-user-config", "read-only", "--ephemeral", "--no-subagents", "shell_tool"):
            self.assertIn(flag, args[0])

    def test_only_unique_non_overlapping_edits_in_the_original(self):
        result, diff = adapter.extract_patch("test.py", SOURCE, PROPOSAL)
        self.assertEqual(result, "value = 1\n")
        self.assertIn("--- a/test.py\n+++ b/test.py\n", diff)
        for edit in ("=", "0", "value", "missing"):
            other = {"before": edit, "after": "2"}
            with self.assertRaises(ValueError):
                adapter.extract_patch(
                    "test.py", "value = 0\nvalue = 2\n", {**PROPOSAL, "edits": PROPOSAL["edits"] + [other]}
                )
        for bad in (
            {"path": "../extra.py"},
            {"edits": []},
            {"summary": "two\nlines"},
            {"edits": [{"before": "0", "after": "0"}]},
            {"edits": [{"before": "0", "after": "x" * 17000}]},
        ):
            with self.assertRaises(ValueError):
                adapter.extract_patch("test.py", SOURCE, {**PROPOSAL, **bad})


class Batch(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((ROOT / "docs/examples/codex-work.json").read_text())
        self.out = Path(self.enterContext(tempfile.TemporaryDirectory())) / "batch"
        self.enterContext(patch.object(manager, "git", return_value=BASE))
        self.enterContext(patch.object(manager, "blob", return_value=SOURCE))
        skills = [
            {"name": name, "category": "Skill", "version": "1.0.0", "settings": {"instructions": name}}
            for name in manager.SKILLS
        ]
        self.snapshots = self.enterContext(patch.object(manager, "skill_snapshots", return_value=skills))
        self.execute = self.enterContext(patch.object(manager, "execute"))
        self.regression = self.enterContext(patch.object(manager, "regression", return_value=False))

    def prepare(self):
        jobs = manager.prepare(self.config, BASE, VERSION)
        return jobs, manager.digest([job.task for job in jobs.values()])

    def test_two_in_flight_independent_digests_and_no_verdict(self):
        jobs, plan = self.prepare()
        barrier = Barrier(2, timeout=4)

        def reply(prompt, model, effort):
            barrier.wait()
            self.assertIn("revise-code", prompt)
            self.assertIn("generate-evidence", prompt)
            return PROPOSAL, {"inputTokens": 22}

        self.execute.side_effect = reply
        self.regression.side_effect = lambda path, source, test: source == "value = 1\n"
        self.assertTrue(manager.dispatch(jobs, self.out, plan))
        ids = set()
        for name in jobs:
            task = json.loads((self.out / name / "task.json").read_text())
            status = task["status"]
            self.assertEqual(status["phase"], "Succeeded")
            self.assertNotIn("evaluation", status)
            run = status["run"]
            ids.add(run["executionId"])
            self.assertEqual(run["executionId"], status["executionId"])
            self.assertEqual(status["plan"]["batchSha256"], plan)
            self.assertEqual(
                run["codeChange"]["patchSha256"], adapter.sha((self.out / name / "change.patch").read_text())
            )
            self.assertEqual(run["codeChange"]["candidateSha256"], adapter.sha("value = 1\n"))
            self.assertEqual(run["skills"][0]["sha256"], adapter.sha("revise-code"))
            self.assertNotIn(SOURCE, str(run["inputDigests"]))
        self.assertEqual(len(ids), 2)
        fresh, _ = self.prepare()
        with self.assertRaises(FileExistsError):
            manager.dispatch(fresh, self.out, plan)
        self.assertEqual(self.execute.call_count, 2)

    def test_changed_plan_and_already_fixed_baseline_stop_entire_batch(self):
        _, expected = self.prepare()
        self.config["tasks"][0]["brief"]["acceptance"] = "A different outcome."
        jobs, revised = self.prepare()
        with self.assertRaises(ValueError):
            manager.dispatch(jobs, self.out, expected)
        self.regression.assert_not_called()
        self.regression.side_effect = [False, True]
        with self.assertRaises(ValueError):
            manager.dispatch(jobs, self.out, revised)
        self.execute.assert_not_called()
        self.assertFalse(self.out.exists())

    def test_changed_prompt_or_skill_stops_before_cli(self):
        jobs, _ = self.prepare()
        first, second = jobs.values()
        first.prompt = first.prompt[:-1]
        second.task = deepcopy(second.task)
        second.task["status"]["plan"]["components"][-1]["settings"]["instructions"] += "\n"
        for name, job in jobs.items():
            folder = self.out / name
            folder.mkdir(parents=True)
            self.assertFalse(manager.work(job, folder))
            self.assertEqual(job.task["status"]["run"]["checks"][0]["label"], "Pinned input verification")
        self.execute.assert_not_called()

    def test_long_rendered_skill_matches_standard_input_and_recorded_revision(self):
        text = "  Test the API boundary. ∆\n" * 4096 + "\n  End of procedure.  \n"
        self.snapshots.return_value[-1]["settings"]["instructions"] = text
        jobs, _ = self.prepare()
        job = next(iter(jobs.values()))
        self.out.mkdir()
        self.execute.side_effect = adapter.execute
        self.regression.return_value = True
        with patch.object(adapter.subprocess, "run") as cli:
            cli.return_value.stdout = "\n".join(json.dumps(row) for row in events()).encode()
            self.assertTrue(manager.work(job, self.out))
        cli.assert_called_once()
        prompt = cli.call_args.kwargs["input"].decode("utf-8")
        payload = json.loads(prompt.rsplit("\n", 1)[1])
        self.assertEqual(payload["skills"][-1]["instructions"].encode(), text.encode())
        status = json.loads((self.out / "task.json").read_text())["status"]
        self.assertEqual(status["run"]["promptSha256"], adapter.sha(prompt))
        self.assertEqual(status["run"]["skills"][-1], {**payload["skills"][-1], "sha256": adapter.sha(text)})

    def test_verify_replays_both_snapshots_and_rejects_drift_without_a_model(self):
        self.config["tasks"] = self.config["tasks"][:1]
        jobs, plan = self.prepare()
        self.execute.return_value = PROPOSAL, {}
        self.regression.side_effect = lambda path, source, test: source != SOURCE
        self.assertTrue(manager.dispatch(jobs, self.out, plan))
        original, _ = self.prepare()
        checkout = self.out.parent / "checkout"
        changed = checkout / self.config["tasks"][0]["file"]
        changed.parent.mkdir(parents=True)
        changed.write_text("value = 1\n")
        with patch.object(manager, "ROOT", checkout):
            self.assertEqual(manager.verify(original, self.out, plan)["cached-inputs"]["checkout"], "passed")
            saved = self.out / "cached-inputs/task.json"
            receipt = saved.read_text()
            tampered = json.loads(receipt)
            tampered["status"]["run"]["skills"][0]["instructions"] += "\n"
            saved.write_text(json.dumps(tampered))
            with self.assertRaisesRegex(ValueError, "Delivery does not match"):
                manager.verify(original, self.out, plan)
            saved.write_text(receipt)
            changed.write_text("value = 2\n")
            with self.assertRaises(ValueError):
                manager.verify(original, self.out, plan)
            changed.write_text("value = 1\n")
            (self.out / "cached-inputs/change.patch").write_text("wrong")
            with self.assertRaises(ValueError):
                manager.verify(original, self.out, plan)
        self.execute.assert_called_once()

    def test_path_scope_and_task_collisions(self):
        original = deepcopy(self.config)
        for update in (
            {"file": original["tasks"][0]["file"]},
            {"name": original["tasks"][0]["name"]},
            {"file": "../config.py"},
            {"file": "workspace/hybridteam_workspace/../app.py"},
            {"name": "."},
            {"test": "../../run"},
            {"command": "anything"},
        ):
            self.config = deepcopy(original)
            self.config["tasks"][1].update(update)
            with self.assertRaises(ValueError):
                self.prepare()
        self.execute.assert_not_called()

    def test_one_failure_keeps_other_task_and_redacts_subprocess_output(self):
        jobs, plan = self.prepare()

        def reply(prompt, *_):
            if "metrics.py" in prompt:
                raise subprocess.TimeoutExpired("secret-command", 1, stderr="private")
            return PROPOSAL, {}

        self.execute.side_effect = reply
        self.regression.side_effect = lambda path, source, test: source != SOURCE
        self.assertFalse(manager.dispatch(jobs, self.out, plan))
        fail = (self.out / "cached-inputs" / "task.json").read_text()
        self.assertNotIn("secret-command", fail)
        self.assertNotIn("private", fail)
        self.assertEqual(json.loads(fail)["status"]["phase"], "Failed")
        self.assertEqual(jobs["file-provenance"].task["status"]["phase"], "Succeeded")

    def test_failed_candidate_retains_patch_for_rework(self):
        self.config["tasks"] = self.config["tasks"][:1]
        jobs, plan = self.prepare()
        self.execute.return_value = PROPOSAL, {}
        self.assertFalse(manager.dispatch(jobs, self.out, plan))
        self.assertTrue((self.out / "cached-inputs" / "change.patch").exists())
        status = jobs["cached-inputs"].task["status"]
        self.assertFalse(status["run"]["checks"][-1]["passed"])
        self.assertEqual(status["phase"], "Failed")


@unittest.skipUnless(shutil.which("bwrap") and Path("/usr/bin/python3").exists(), "Local Linux patch sandbox")
class Sandbox(unittest.TestCase):
    def test_baseline_candidate_and_abnormal_exit(self):
        test = (
            "import os, unittest\nfrom hybridteam_workspace import sample\n"
            "class T(unittest.TestCase):\n    def test_one(self):\n"
            "        self.assertNotIn('KUBECONFIG', os.environ)\n"
            "        self.assertFalse(os.path.exists('/home'))\n"
            "        self.assertEqual(sample.value, 1)\n"
        )
        self.assertFalse(codex_check.regression("sample.py", SOURCE, test))
        self.assertTrue(codex_check.regression("sample.py", "value = 1\n", test))
        for invalid in ("raise SystemExit(0)\n", "nonsense syntax!\n"):
            with self.assertRaises(ValueError):
                codex_check.regression("sample.py", invalid, test)
