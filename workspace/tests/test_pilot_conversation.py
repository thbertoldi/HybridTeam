"""Offline HTTP tests for delivery conversations, including concurrent and interrupted calls."""

import json
import os
import sqlite3
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from lab import pilot_conversation as guide

if __package__:
    from . import test_direct_studio as documents
    from . import test_pilot_attachments as attachments
    from . import test_studio_dispatch as code
else:
    import test_direct_studio as documents
    import test_pilot_attachments as attachments
    import test_studio_dispatch as code

ANSWER = {
    "text": "The proposed initial count changes from one to zero.",
    "limitation": "The patch does not show how absent samples are processed.",
    "sources": ["patch-1", "C1"],
}
USAGE = {"inputTokens": 180, "cachedInputTokens": 0, "outputTokens": 28}


def ask(info, question="What changed?", criterion=""):
    fields = {key: info[key] for key in ("execution", "receipt", "preview")}
    return dict(fields, confirm=True, question=question, criterion=criterion, requestId=str(uuid4()))


def payload(model):
    return json.loads(model.call_args.args[0].removeprefix(guide.INSTRUCTION))


class Conversation(unittest.TestCase):
    def fixture(self, cls=code.StudioDispatch):
        pilot = cls()
        self.addCleanup(pilot.doCleanups)
        pilot.setUp()
        self.enterContext(patch.dict(os.environ, HT_CODEX_CONVERSATION="1"))
        self.install = self.enterContext(patch.object(guide, "install", wraps=guide.install))
        if cls is code.StudioDispatch:
            self.enterContext(patch.object(subprocess, "run", side_effect=AssertionError("No live CLI")))
        return pilot

    def model(self, answer=ANSWER):
        return self.enterContext(patch.object(guide.codex_exec, "execute", return_value=(answer, USAGE)))

    def test_independent_opt_in_and_completed_task_required(self):
        p = self.fixture()
        model = self.model()
        for flag in ("", "true"):
            with patch.dict(os.environ, HT_CODEX_CONVERSATION=flag), p.studio() as session:
                self.assertIsNone(session["codexConversation"])
                self.assertNotIn(guide.AGENT, [entry["name"] for entry in p.get("catalog")])
                self.assertIn(p.client.post("/api/tasks/unknown/conversation").status_code, (404, 405))
        with p.studio(memory=False) as session:
            self.assertIsNone(session["codexOpinion"])
            profile = session["codexConversation"]
            entries = {entry["name"]: entry["spec"] for entry in p.get("catalog")}
            agent = entries[profile["agent"]]
            self.assertEqual({entries[name]["category"] for name in agent["components"]},
                             {"Model", "Harness", "Skill", "Permission"})
            self.assertEqual(entries[guide.GRANT]["settings"]["verb"], "get")
            self.assertEqual(agent["settings"]["externalTools"], "None")
            route = attachments.route(p.plan()) + "/conversation"
            self.assertEqual(p.client.get("/api/" + route).status_code, 409)
        model.assert_not_called()

    def test_verified_history_survives_assessment_and_restart_without_resending(self):
        p = self.fixture()
        model = self.model()
        with p.studio(memory=False) as session:
            task = p.finish(p.plan("Corrija o cálculo para incluir zero.", "Private outcome"))
            route = attachments.route(task) + "/conversation"
            initial = p.get(route)
            self.assertEqual(initial["receipt"], task["deliveryReview"]["digest"])
            self.assertEqual(initial["profile"], session["codexConversation"]["profile"])
            self.assertEqual(initial["turns"], [])
            model.assert_not_called()
            first = ask(initial, "O que muda aqui?", "C1")
            info = p.post(route, **first)
            self.assertEqual(p.post(route, **first), info)
            model.assert_called_once()
            self.assertNotEqual(initial["preview"], info["preview"])
            self.assertEqual(model.call_args.args[1:], (initial["model"], initial["effort"]))
            self.assertEqual(model.call_args.kwargs, {"output_schema": guide.SCHEMA})
            self.assertEqual(payload(model), {
                "language": "pt-BR", "sources": initial["sources"], "history": [],
                "criterion": "C1", "question": first["question"],
            })
            (turn,) = info["turns"]
            self.assertEqual(turn["answer"], ANSWER)
            self.assertEqual(turn["usage"], USAGE)
            self.assertEqual(turn["state"], "completed")
            for updates in ({"requestId": "another"}, {"question": "Which count?"}, {"criterion": ""}):
                p.post(route, 409, **(first | updates))
            self.assertEqual(p.get(attachments.route(task)), task)
            p.act(task, "evaluate", evidenceDigest=info["receipt"], **attachments.ACCEPT)
            self.assertEqual(p.get(route), info)
            self.assertEqual(p.check.call_count, 2)
        with p.studio(enabled=False, memory=False):
            self.assertEqual(p.get(route), info)
            model.assert_called_once()
            second = ask(info, "And what about the missing case?")
            result = p.post(route, **second)
            self.assertEqual(p.post(route, **first), result)
            self.assertEqual(len(result["turns"]), 2)
            self.assertEqual(payload(model)["history"], [
                {"question": first["question"], "criterion": "C1", "answer": ANSWER},
            ])
            self.assertEqual(model.call_count, 2)
            for excluded in ("Private outcome", "Corrija o cálculo", "Fixture revise-code", "github.com",
                             task["metadata"]["name"], first["requestId"], attachments.ACCEPT["comment"]):
                self.assertNotIn(excluded, model.call_args.args[0])
            with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                db.execute("UPDATE pilot_conversation SET question='changed' WHERE sequence=1")
            self.assertEqual(p.client.get("/api/" + route).status_code, 409)
            p.post(route, 409, **ask(result))
            self.assertEqual(model.call_count, 2)

    def test_document_and_evidence_revision_have_their_own_full_context(self):
        p = self.fixture(documents.DirectStudio)
        artifact = documents.DOCUMENT["artifact"] + "\nReview the parcel." * 4000 + "\nEnd of material."
        with p.studio(), patch.dict(documents.DOCUMENT, artifact=artifact):
            task = p.finish(p.plan(p.brief()))
            other = p.finish(p.plan(p.brief()))
            model = self.model({"text": "The batch is recorded first. The inspector is unknown.",
                                "limitation": "", "sources": ["document", "C1"]})
            route = attachments.route(task) + "/conversation"
            initial = p.get(route)
            first = ask(initial, "Which step comes first?", "C1")
            info = p.post(route, **first)
            self.assertEqual(payload(model)["sources"], initial["sources"])
            self.assertIn(artifact, [s["text"] for s in initial["sources"]])
            self.assertNotIn("A private intake record", model.call_args.args[0])
            self.assertEqual(p.get(attachments.route(other) + "/conversation")["turns"], [])
            p.post(attachments.route(other) + "/conversation", 409, **first)
            amended = attachments.attach(p, task, attachments.TEST, "C2")
            p.post(route, 409, **ask(info))
            p.post(route, 409, **first)
            updated = p.get(route)
            self.assertNotEqual(updated["receipt"], initial["receipt"])
            self.assertEqual(updated["turns"], [])
            uid = amended["deliveryReview"]["items"][0]["id"]
            self.assertIn(uid, [item["id"] for item in updated["sources"]])
            model.return_value = {"text": "The reported seal is missing.", "limitation": "One check.",
                                  "sources": [uid]}, USAGE
            result = p.post(route, **ask(updated, "What did the owner observe?", "C2"))
            self.assertEqual(result["turns"][0]["answer"]["sources"], [uid])
            self.assertEqual(payload(model)["history"], [])
            self.assertNotIn(attachments.PRIVATE, model.call_args.args[0])
            self.assertEqual(model.call_count, 2)
            p.act(amended, "evaluate", evidenceDigest=updated["receipt"], **attachments.ACCEPT)
            self.assertEqual(p.get(route), result)
            path = p.state / "runs" / task["metadata"]["name"] / "document.json"
            path.write_text("{}")
            p.get(route, 409)
            p.post(route, 409, **ask(result))
            self.assertEqual(model.call_count, 2)

    def test_changed_guide_starts_a_separate_history_and_preserves_the_original(self):
        p = self.fixture()
        model = self.model()
        with p.studio():
            route = attachments.route(p.finish(p.plan())) + "/conversation"
            first = ask(p.get(route))
            original = p.post(route, **first)
        with patch.object(guide, "INSTRUCTION", guide.INSTRUCTION + "Use short sentences.\n"), p.studio():
            updated = p.get(route)
            self.assertEqual(updated["receipt"], original["receipt"])
            self.assertNotEqual(updated["profile"], original["profile"])
            self.assertEqual(updated["turns"], [])
            p.post(route, 409, **first)
            p.post(route, 409, **ask(original))
            p.post(route, **ask(updated))
            self.assertEqual(payload(model)["history"], [])
        with p.studio():
            self.assertEqual(p.get(route), original)
            self.assertEqual(model.call_count, 2)

    def test_scoped_code_question_can_cite_an_uncovered_criterion_without_rerunning_checks(self):
        p = self.fixture()
        scope = json.loads(p.scope.read_text())
        module = scope["file"]
        scope.update(acceptance="Keep zero.\nOmit missing.",
                     delivery={"files": [module, "workspace/hybridteam_workspace/app.py"],
                               "dependencies": ["workspace/hybridteam_workspace/store.py"]})
        scope["skills"].append("explain-delivery")
        p.scope.write_text(json.dumps(scope))
        p.execute.return_value = ({
            "summary": "Preserve zero.", "diagram": {"title": "Count flow", "criterion": "C1", "steps": [
                {"label": "Count", "detail": "Change the count", "alternative": ""}] * 3},
            "evidence": [{"criterion": key, "change": "Count", "verify": "Test", "limitation": "Unknown"}
                         for key in ("C1", "C2")],
            "edits": [{"path": module, "before": "count = 1", "after": "count = 0"}],
        }, {})
        delivery = code.worker.codex_delivery
        with patch.object(delivery, "coverage", return_value={"C1": "C1", "C2": None}), patch.object(
            delivery, "check_files", side_effect=lambda files, *_: files[module] == "count = 0\n"
        ) as checks, p.studio(memory=False):
            task = p.finish(p.plan())
            route = attachments.route(task) + "/conversation"
            count = checks.call_count
            info = p.get(route)
            model = self.model({"text": "There is no automated comparison for missing samples.",
                                "limitation": "", "sources": ["test-C2", "patch-1"]})
            question = "Does @property affect hybridteam_workspace_verification_tool_total for missing samples?"
            result = p.post(route, **ask(info, question, "C2"))
            self.assertEqual(result["turns"][0]["state"], "completed")
            self.assertEqual(payload(model)["question"], question)
            self.assertIn("No automated comparison", model.call_args.args[0])
            self.assertNotIn("app.py", model.call_args.args[0])
            self.assertNotIn("store.py", model.call_args.args[0])
            self.assertEqual(checks.call_count, count)

    def test_confirmed_question_current_permission_source_and_profile_required(self):
        p = self.fixture()
        model = self.model()
        with p.studio():
            project = self.install.call_args.args[0]
            task = p.finish(p.plan())
            route = attachments.route(task) + "/conversation"
            body = ask(p.get(route))
            for overrides in ({"confirm": False}, {"confirm": 1}, {"question": " "}, {"question": "token=private"},
                              {"question": "senha=privada"}, {"question": "a\x00b"}, {"criterion": "C2"},
                              {"criterion": None}, {"requestId": ""},
                              {"history": []}, {"sources": []}, {"model": "other"}, {"tools": ["write"]}):
                p.post(route, 422, **(body | overrides))
            for overrides in ({"preview": "a" * 64}, {"receipt": "a" * 64}, {"execution": "ht-" + "a" * 32}):
                p.post(route, 409, **(body | overrides))
            self.assertEqual(p.client.post("/api/" + route, headers={"Origin": "other"}, json=body).status_code, 403)
            with patch.object(subprocess, "check_output", return_value="other-cli"):
                p.post(route, 409, **body)
            with patch.dict(project.entries, {guide.GRANT: {}}):
                p.post(route, 403, **body)
            with patch.dict(project.conversation, effort="other"):
                p.post(route, 403, **body)
            with patch.object(code.worker, "blob", return_value="changed"):
                p.post(route, 409, **body)
            scope = p.scope.read_bytes()
            p.scope.write_text("{}")
            p.post(route, 403, **body)
            p.scope.write_bytes(scope)
            with project.store.db(write=True) as db:
                db.execute("UPDATE connections SET enabled=0")
            p.post(route, 409, **body)
            p.post("logout")
            p.post(route, 401, **body)
        model.assert_not_called()

    def test_simultaneous_questions_and_interrupted_turn_never_retry(self):
        p = self.fixture()
        started, release = Event(), Event()

        def wait(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return ANSWER, USAGE

        model = self.model()
        model.side_effect = wait
        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            route = attachments.route(p.finish(p.plan())) + "/conversation"
            initial = p.get(route)
            body = ask(initial)
            call = pool.submit(p.post, route, **body)
            try:
                self.assertTrue(started.wait(5))
                running = p.get(route)
                self.assertEqual(running["turns"][0]["state"], "running")
                self.assertEqual(p.post(route, **body), running)
                p.post(route, 409, **ask(initial))
                p.post(route, 409, **ask(running))
                with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                    (claim,) = db.execute("SELECT digest FROM pilot_conversation").fetchone()
            finally:
                release.set()
            self.assertEqual(call.result()["turns"][0]["state"], "completed")
        with sqlite3.connect(p.state / "workspace.sqlite3") as db:
            db.execute("UPDATE pilot_conversation SET state='running',result=NULL,digest=?", (claim,))
        with p.studio():
            result = p.get(route)
            self.assertEqual(result["turns"][0]["state"], "failed")
            self.assertEqual(p.post(route, **body), result)
            model.assert_called_once()

    def test_reject_invented_sources_and_unauthorized_output_without_losing_usage(self):
        p = self.fixture()
        model = self.model()
        with p.studio():
            task = p.finish(p.plan())
            route = attachments.route(task) + "/conversation"
            for i, change in enumerate(({"verdict": "accepted"}, {"sources": []}, {"sources": ["unknown"]},
                                        {"sources": ["C1", "C1"]}, {"sources": ["summary"]}, {"text": " "},
                                        {"text": "password=private"}, {"limitation": "\x00"})):
                model.return_value = ANSWER | change, USAGE
                request = ask(p.get(route), "Could this be missing?", "C1")
                p.post(route, 409, **request)
                row = p.post(route, **request)["turns"][-1]
                self.assertEqual(row["state"], "failed")
                self.assertIsNone(row["answer"])
                self.assertEqual(row["usage"], USAGE)
                self.assertEqual(model.call_count, i + 1)
                self.assertEqual(payload(model)["history"], [])
            self.assertEqual(p.get(attachments.route(task)), task)

    def test_access_loss_during_call_discards_the_answer_even_after_login(self):
        p = self.fixture()
        model = self.model()

        def expire(*args, **kwargs):
            with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                db.execute("DELETE FROM sessions")
            return ANSWER, USAGE

        with p.studio():
            route = attachments.route(p.finish(p.plan())) + "/conversation"
            body = ask(p.get(route))
            model.side_effect = expire
            p.post(route, 409, **body)
            self.assertEqual(p.client.get("/api/" + route).status_code, 401)
        with p.studio():
            (row,) = p.post(route, **body)["turns"]
            self.assertEqual(row["state"], "failed")
            self.assertEqual(row["usage"], USAGE)
            self.assertIsNone(row["answer"])
            model.assert_called_once()

    def test_evidence_change_during_call_disallows_a_stale_answer_and_carries_no_history(self):
        p = self.fixture()
        model = self.model()
        started, release = Event(), Event()

        def wait(*args, **kwargs):
            started.set()
            self.assertTrue(release.wait(5))
            return ANSWER, USAGE

        model.side_effect = wait
        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            task = p.finish(p.plan())
            route = attachments.route(task) + "/conversation"
            body = ask(p.get(route))
            call = pool.submit(p.post, route, 409, **body)
            try:
                self.assertTrue(started.wait(5))
                attachments.attach(p, task, attachments.TEST)
                fresh = p.get(route)
                self.assertEqual(fresh["turns"], [])
                p.post(route, 409, **ask(fresh))
            finally:
                release.set()
            call.result()
            p.post(route, 409, **body)
            self.assertEqual(p.get(route), fresh)
            with sqlite3.connect(p.state / "workspace.sqlite3") as db:
                state, result = db.execute("SELECT state,result FROM pilot_conversation").fetchone()
            self.assertEqual(state, "failed")
            self.assertEqual(json.loads(result), {"answer": None, "usage": USAGE})
            model.side_effect = subprocess.TimeoutExpired("codex", 1)
            attempt = ask(fresh)
            p.post(route, 409, **attempt)
            (turn,) = p.post(route, **attempt)["turns"]
            self.assertEqual((turn["state"], turn["answer"], turn["usage"]), ("failed", None, {}))
            self.assertEqual(model.call_count, 2)
            self.assertEqual(payload(model)["history"], [])

    def test_cli_gets_only_the_displayed_snapshot_in_a_fresh_tool_free_turn(self):
        p = self.fixture()
        with p.studio(memory=False):
            route = attachments.route(p.finish(p.plan())) + "/conversation"
            initial = p.get(route)
            body = ask(initial)
            body.pop("criterion")

            def cli(args, **options):
                self.assertEqual(args[:2], ["codex", "exec"])
                for flag in ("--no-subagents", "--ephemeral", "--ignore-user-config", "read-only",
                             "shell_tool", "unified_exec", "apps", "plugins", "memories", 'web_search="disabled"'):
                    self.assertIn(flag, args)
                self.assertNotIn("resume", args)
                self.assertEqual({path.name for path in Path(options["cwd"]).iterdir()}, {"output.json"})
                schema = Path(args[args.index("--output-schema") + 1])
                self.assertEqual(json.loads(schema.read_text()), guide.SCHEMA)
                prompt = options["input"].decode().removeprefix(guide.INSTRUCTION)
                self.assertEqual(json.loads(prompt)["sources"], initial["sources"])
                events = [
                    {"type": "thread.started"}, {"type": "turn.started"},
                    {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(ANSWER)}},
                    {"type": "turn.completed", "usage": {"output_tokens": 0}},
                ]
                return subprocess.CompletedProcess(args, 0, b"\n".join(json.dumps(e).encode() for e in events))

            with patch.object(subprocess, "run", side_effect=cli):
                (row,) = p.post(route, **body)["turns"]
                self.assertEqual(row["criterion"], "")
                self.assertEqual(row["answer"], ANSWER)
                self.assertEqual(row["usage"], {"outputTokens": 0})
