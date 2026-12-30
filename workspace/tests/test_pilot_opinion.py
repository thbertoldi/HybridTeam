"""Offline HTTP tests for independent reviews using synthetic deliveries and a blocked CLI."""

import json
import os
import sqlite3
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch

from hybridteam_workspace.app import TASK_REQUEST_BYTES

from lab import pilot_opinion as opinion

if __package__:
    from . import test_pilot_attachments as attachments
    from . import test_studio_dispatch as fixtures
else:
    import test_pilot_attachments as attachments
    import test_studio_dispatch as fixtures

MODULE = "workspace/hybridteam_workspace/metrics.py"
ANSWER = {
    "path": MODULE, "line": "+count = 0", "criterion": "C1",
    "observation": "Zero is now the initial count.", "limitation": "No missing value case is shown.",
    "suggestedTest": "Pass a missing input and check that the sample is omitted.",
}
USAGE = {"inputTokens": 1234, "outputTokens": 30, "cachedInputTokens": 0}


class SecondOpinion(unittest.TestCase):
    def setUp(self):
        self.p = fixtures.StudioDispatch()
        self.addCleanup(self.p.doCleanups)
        self.p.setUp()
        self.enterContext(patch.dict(os.environ, HT_CODEX_OPINION="1"))
        self.enterContext(patch.object(subprocess, "run", side_effect=AssertionError("No live CLI")))
        self.adapter = opinion.codex_exec.execute
        self.model = self.enterContext(patch.object(opinion.codex_exec, "execute", return_value=(ANSWER, USAGE)))
        self.install = self.enterContext(patch.object(opinion, "install", wraps=opinion.install))

    def deliver(self):
        plan = self.p.plan(request="Private request", answer="Private outcome")
        self.name = plan["metadata"]["name"]
        self.url = "tasks/" + self.name + "/opinion"
        self.assertEqual(self.p.client.get("/api/" + self.url + "?criterion=C1").status_code, 409)
        self.task = self.p.finish(plan)
        self.files = self.p.state / "runs" / self.name
        self.preview()

    def preview(self, criterion="C1"):
        info = self.p.get(self.url + "?criterion=" + criterion)
        self.body = {key: info[key] for key in ("execution", "receipt", "preview")}
        self.body.update(criterion=criterion, confirm=True)
        return info

    def ask(self, expected=200, **changes):
        return self.p.post(self.url, expected, **(self.body | changes))

    def test_off_by_default_and_requires_own_opt_in(self):
        for flag in ("", "true"):
            with patch.dict(os.environ, HT_CODEX_OPINION=flag), self.p.studio() as session:
                self.assertIsNone(session["codexOpinion"])
                self.assertIn(self.p.client.post("/api/tasks/unknown/opinion").status_code, (404, 405))
        self.model.assert_not_called()

    def test_current_scope_and_confirmation_are_required(self):
        with self.p.studio():
            self.deliver()
            for values in ({"confirm": False}, {"confirm": 1}, {"criterion": "C2"}, {"model": "other"},
                           {"question": "password=private"}, {"files": {}}, {"question": "x\0y"}):
                self.ask(422, **values)
            for field in ("receipt", "preview", "execution"):
                self.ask(409, **{field: "ht-" + "0" * 32 if field == "execution" else "0" * 64})
            with patch.object(subprocess, "check_output", return_value="other"):
                self.ask(409)
            with patch.object(opinion.codex_work, "blob", return_value="other"):
                self.ask(409)
            project = self.install.call_args.args[0]
            with patch.dict(project.entries, {opinion.GRANT: {}}):
                self.ask(403)
            scope = self.p.scope.read_bytes()
            self.p.scope.write_text("{}")
            self.ask(403)
            self.p.scope.write_bytes(scope)
            with sqlite3.connect(self.p.state / "workspace.sqlite3") as db:
                db.execute("UPDATE connections SET enabled=0")
            self.ask(409)
            self.assertEqual(self.p.client.post("/api/" + self.url, headers={"Origin": "other"}).status_code, 403)
            self.p.post("logout")
            self.ask(401)
        self.model.assert_not_called()

    def test_private_preview_and_advice_do_not_change_owner_decision_or_run_tests(self):
        question = "Could missing samples turn into zeros?"
        with self.p.studio(memory=False) as session:
            self.deliver()
            profile = session["codexOpinion"]
            before = self.preview()
            self.assertFalse(before["opinions"])
            self.assertEqual(before["profile"], profile["profile"])
            self.assertEqual(before["input"]["files"], {MODULE: "count = 1\n"})
            self.assertEqual(before["input"]["check"]["originalPassed"], False)
            self.assertEqual(before["input"]["check"]["candidatePassed"], True)
            self.model.assert_not_called()
            result = self.ask(question=question)
            self.assertEqual(self.ask(question=" " + question), result)
            (row,) = result["opinions"]
            self.assertEqual(row["answer"], ANSWER)
            self.assertEqual(row["usage"], USAGE)
            self.assertEqual(self.p.get("tasks/" + self.name), self.task)
            self.assertEqual(self.p.check.call_count, 2)
            self.model.assert_called_once()
            text, model, effort = self.model.call_args.args
            self.assertEqual((model, effort), (profile["model"], profile["effort"]))
            self.assertEqual(self.model.call_args.kwargs, {"output_schema": opinion.SCHEMA})
            self.assertEqual(json.loads(text.removeprefix(opinion.INSTRUCTION)), dict(before["input"], question=question))
            for private in ("Private", "Preserve zero.", "Fixture revise-code", "github.com", self.name):
                self.assertNotIn(private, text)
            with sqlite3.connect(self.p.state / "workspace.sqlite3") as db:
                prompt, stored = db.execute("SELECT prompt,profile FROM pilot_opinions").fetchone()
            self.assertEqual(prompt, text)
            self.assertIn(opinion.SKILL, json.loads(stored)[0])
            self.p.act(self.task, "evaluate", evidenceDigest=before["receipt"], **attachments.ACCEPT)
            self.assertEqual(self.preview(), result)
        with self.p.studio(enabled=False, memory=False):
            self.assertEqual(self.preview(), result)
            self.assertEqual(len(self.ask(question="Another question")["opinions"]), 2)
            self.assertEqual(self.model.call_count, 2)

    def test_separate_criteria_explicitly_exclude_local_dependencies_and_unmodified_files(self):
        scope = json.loads(self.p.scope.read_text())
        scope.update(model="other-model", effort="high", acceptance="Keep zero.\nOmit missing.",
                     delivery={"files": [MODULE, "workspace/hybridteam_workspace/app.py"],
                               "dependencies": ["workspace/hybridteam_workspace/store.py"]})
        scope["skills"].append("explain-delivery")
        self.p.scope.write_text(json.dumps(scope))
        self.p.execute.return_value = ({
            "summary": "Preserve zero.", "diagram": {"title": "Example", "criterion": "C1", "steps": [
                {"label": "Count", "detail": "Change the count", "alternative": ""}] * 3},
            "evidence": [{"criterion": key, "change": "Count", "verify": "Test", "limitation": "Unknown"}
                         for key in ("C1", "C2")],
            "edits": [{"path": MODULE, "before": "count = 1", "after": "count = 0"}],
        }, {})
        delivery = fixtures.worker.codex_delivery
        with patch.object(delivery, "coverage", return_value={"C1": "C1", "C2": None}), patch.object(
            delivery, "check_files", side_effect=lambda files, *_: files[MODULE] == "count = 0\n"
        ) as checks, self.p.studio(memory=False):
            self.deliver()
            n = checks.call_count
            with patch.object(fixtures.worker, "blob", return_value="count = 1\n") as read:
                self.ask(413, question="x" * TASK_REQUEST_BYTES)
                question = "Check the count.\n" * 90 + "What if it is absent?"
                one = self.ask(question=question)
                self.assertEqual(one["opinions"][0]["question"], question)
                self.assertEqual(one["input"]["files"], {MODULE: "count = 1\n"})
                self.assertEqual(one["input"]["text"], "Keep zero.")
                self.assertEqual(self.preview("C2")["opinions"], [])
                self.model.return_value = dict(ANSWER, criterion="C2"), {}
                two = self.ask()
                self.assertIsNone(two["input"]["check"])
                self.assertEqual(two["input"]["text"], "Omit missing.")
                self.assertEqual(len(two["opinions"]), 1)
                self.assertEqual(self.model.call_args.args[1:], ("other-model", "high"))
                self.assertEqual(self.model.call_count, 2)
                self.assertEqual(checks.call_count, n)
                self.assertTrue(all(call.args[1] == MODULE for call in read.call_args_list))

    def test_review_uses_a_fresh_tool_free_session_with_only_the_confirmed_input(self):
        with self.p.studio(memory=False):
            self.deliver()
            preview = self.preview()
            self.model.side_effect = self.adapter

            def cli(args, **opts):
                self.assertEqual(args[:2], ["codex", "exec"])
                for flag in ("--ephemeral", "--ignore-user-config", "--no-subagents", "read-only",
                             "shell_tool", "unified_exec", "apps", "plugins", "memories", 'web_search="disabled"'):
                    self.assertIn(flag, args)
                self.assertNotIn("resume", args)
                self.assertEqual({p.name for p in Path(opts["cwd"]).iterdir()}, {"output.json"})
                schema = Path(args[args.index("--output-schema") + 1])
                self.assertEqual(json.loads(schema.read_text()), opinion.SCHEMA)
                self.assertNotIn("HT_CODEX_OPINION", opts["env"])
                prompt = opts["input"].decode().removeprefix(opinion.INSTRUCTION)
                self.assertEqual(json.loads(prompt), dict(preview["input"], question=""))
                events = [
                    {"type": "thread.started"}, {"type": "turn.started"},
                    {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(ANSWER)}},
                    {"type": "turn.completed", "usage": {"input_tokens": 0}},
                ]
                return subprocess.CompletedProcess(args, 0, b"\n".join(json.dumps(e).encode() for e in events))

            with patch.object(subprocess, "run", side_effect=cli):
                row = self.ask()["opinions"][0]
            self.assertEqual(row["usage"], {"inputTokens": 0})
            self.assertEqual(row["answer"], ANSWER)

    def test_repeat_while_running_and_stale_snapshot_after_attachment(self):
        started, release = Event(), Event()

        def wait(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return ANSWER, USAGE

        with self.p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            self.deliver()
            self.model.side_effect = wait
            call = pool.submit(self.ask)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(self.ask()["opinions"][0]["state"], "running")
            finally:
                release.set()
            self.assertEqual(call.result()["opinions"][0]["state"], "completed")
            self.model.assert_called_once()
            attachments.attach(self.p, self.task)
            self.ask(409)
            self.assertEqual(self.preview()["opinions"], [])
            self.ask()
            self.assertNotIn(attachments.PRIVATE, self.model.call_args.args[0])
            self.assertEqual(self.model.call_count, 2)

    def test_reject_forged_conclusions_and_unanchored_answers_without_retry(self):
        with self.p.studio():
            self.deliver()
            for i, override in enumerate(({"verdict": "accepted"}, {"line": "+forged"},
                                          {"criterion": "C2"}, {"path": "other.py"})):
                self.model.return_value = dict(ANSWER, **override), USAGE
                self.ask(409, question=str(i))
                row = self.ask(question=str(i))["opinions"][0]
                self.assertEqual(row["state"], "failed")
                self.assertEqual(row["usage"], USAGE)
                self.assertNotIn("answer", row)
                self.assertEqual(self.model.call_count, i + 1)
            self.assertEqual(self.p.get("tasks/" + self.name), self.task)

    def test_drift_during_call_loses_result_and_retains_claim_after_restart(self):
        with self.p.studio():
            self.deliver()
            path = self.files / "change.patch"
            original = path.read_bytes()

            def drift(*args, **kwargs):
                path.write_text("drift")
                return ANSWER, USAGE

            self.model.side_effect = drift
            self.ask(409)
            path.write_bytes(original)
            self.assertEqual(self.ask()["opinions"][0]["state"], "failed")
        with sqlite3.connect(self.p.state / "workspace.sqlite3") as db:
            db.execute("UPDATE pilot_opinions SET state='running',result=NULL,digest=NULL")
        with self.p.studio():
            self.assertEqual(self.ask()["opinions"][0]["state"], "failed")
            self.model.assert_called_once()
            with sqlite3.connect(self.p.state / "workspace.sqlite3") as db:
                db.execute("UPDATE pilot_opinions SET prompt='changed'")
            self.ask(409)

    def test_candidate_must_match_replayed_patch_even_if_both_receipts_agree(self):
        with self.p.studio(memory=False):
            self.deliver()
            path = self.files / "task.json"
            task = json.loads(path.read_text())
            task["status"]["run"]["codeChange"]["candidateSha256"] = "a" * 64
            path.write_text(json.dumps(task))
            project = self.install.call_args.args[0]
            with project.store.db(write=True) as db:
                saved = project.read(db, self.name)
                saved["status"]["run"]["codeChange"] = task["status"]["run"]["codeChange"]
                project.write(db, saved)
            self.assertEqual(self.p.client.get("/api/" + self.url + "?criterion=C1").status_code, 409)
            self.model.assert_not_called()
