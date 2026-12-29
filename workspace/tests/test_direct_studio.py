"""Exercise document-only Studio through HTTP, SQLite and files with an offline Codex CLI."""

import json
import os
import socket
import subprocess
import tempfile
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from hybridteam_workspace.delivery_inputs import digest
from lab.codex_pilot import HOST, application
from lab.pilot_documents import SCHEMA as DOCUMENT_SCHEMA
from lab.pilot_learning import SCHEMA as LEARNING_SCHEMA
from lab.pilot_project import worker

from lab import pilot_elicitation as intake

ORIGIN = f"http://{HOST}:4321"
SCOPE = {"project": "thbertoldi/HybridTeam", "model": "fixture-model", "effort": "high"}
DOCUMENT = {
    "summary": "A procedure for intake at the warehouse.",
    "artifact": "# Parcel intake\nRecord the batch identifier.\nInspect the seal.",
    "criterionLinks": [],
    "reviewCriteria": ["Compare the batch with the intake record."],
    "limits": ["The seal inspector is unconfirmed."],
}
LESSON = {
    "kind": "Skill",
    "reason": "The procedure separates identification from inspection.",
    "title": "Warehouse parcel intake",
    "applies": "Drafting a warehouse parcel intake procedure.",
    "body": "Record the batch identifier before inspecting the seal. Identify who can inspect it.",
    "exception": "A written procedure cannot prove a seal was inspected.",
}
CRITERIA = ["Identify the batch.", "Explain how to inspect the seal."]


class DirectStudio(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state, self.dist, self.scope = root / "state", root / "web", root / "scope.json"
        self.state.mkdir(mode=0o700)
        self.password = uuid4().hex
        self.admin = self.state / "admin-password"
        self.admin.write_text(self.password + "\n")
        self.admin.chmod(0o600)
        self.scope.write_text(json.dumps(SCOPE))
        (self.dist / "assets").mkdir(parents=True)
        (self.dist / "index.html").write_text("<html><head></head></html>")

        self.turns = []
        self.enterContext(patch.dict(os.environ, {"HT_CODEX_LEARNING": "1"}, clear=True))
        self.enterContext(patch.object(socket, "getaddrinfo", side_effect=AssertionError("No DNS")))
        self.enterContext(patch.object(socket.socket, "connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("No processes")))
        self.enterContext(patch.object(subprocess, "run", side_effect=self.cli))

    def cli(self, args, **options):
        if args == ["codex", "--version"]:
            return subprocess.CompletedProcess(args, 0, worker.CLI_VERSION + "\n")
        self.assertEqual(args[:2], ["codex", "exec"])
        self.assertEqual(args[args.index("--model") + 1], SCOPE["model"])
        self.assertIn('model_reasoning_effort="high"', args)
        self.assertIn("read-only", args)
        self.assertIn("--no-subagents", args)
        schema = json.loads(Path(args[args.index("--output-schema") + 1]).read_text())
        prompt = options["input"].decode()
        self.assertNotIn(self.password, prompt)
        if schema == intake.SCHEMA:
            answer = self.intake_answer
        elif schema == DOCUMENT_SCHEMA:
            answer = DOCUMENT
        else:
            self.assertEqual(schema, LEARNING_SCHEMA)
            answer = LESSON
        self.turns.append(json.loads(prompt.splitlines()[-1]))
        events = [
            {"type": "thread.started"},
            {"type": "turn.started"},
            {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(answer)}},
            {"type": "turn.completed", "usage": {"input_tokens": 40, "output_tokens": 7}},
        ]
        return subprocess.CompletedProcess(args, 0, "\n".join(map(json.dumps, events)).encode())

    def launch(self, *, documents=True, origin=ORIGIN):
        return application(
            self.state,
            self.dist,
            origin,
            self.scope,
            documents=documents,
            memory=True,
            local_admin=True,
        )

    @contextmanager
    def studio(self, *, previous_session=None):
        from fastapi.testclient import TestClient

        headers = {"Origin": ORIGIN, "X-HybridTeam-Workspace": "1"}
        with self.launch() as (app, login), TestClient(app, base_url=ORIGIN, headers=headers) as self.client:
            self.assertEqual(login.stat().st_mode & 0o777, 0o600)
            if previous_session:
                self.client.cookies.set("ht_session", previous_session)
            self.get("session", 401)
            self.client.cookies.clear()
            self.post("login", username="admin", password=self.password)
            session = self.get("session")
            self.assertEqual((session["display"], session["owner"]), ("admin", "operator"))
            self.assertTrue(session["documentTasks"] and session["codexLearning"])
            self.assertIsNone(session["codexScope"])
            self.assertFalse(session["codexRunEnabled"])
            yield
        self.assertFalse(login.exists())

    def get(self, path, expected=200):
        response = self.client.get("/api/" + path)
        self.assertEqual(response.status_code, expected, response.text[:200])
        return response.json()

    def post(self, path, expected=200, **body):
        response = self.client.post("/api/" + path, json=body)
        self.assertEqual(response.status_code, expected, response.text[:200])
        return response.json()

    def act(self, task, action, expected=200, **body):
        meta = task["metadata"]
        return self.post(
            f"tasks/{meta['name']}/actions",
            expected,
            uid=meta["uid"],
            revision=meta["resourceVersion"],
            action=action,
            **body,
        )

    def brief(self):
        task = self.post("tasks", 201, key=str(uuid4()), request="Prepare a parcel intake procedure.")
        self.assertEqual(task["status"]["classification"], "document")
        self.assertEqual(task["status"]["phase"], "Clarifying")
        self.assertNotIn("hybridteam.local/source", task["metadata"]["annotations"])
        task = self.act(task, "reply", answer="Intake staff must be able to record each parcel.")
        self.assertEqual(task["status"]["phase"], "AwaitingConfirmation")
        return task

    def plan(self, task, reference=None, expected=200):
        status = task["status"]
        return self.act(
            task,
            "plan",
            expected,
            brief=dict(status["brief"], acceptance="\n".join(CRITERIA)),
            requirements=dict(status["suggestedRequirements"], materials="A private intake record."),
            referenceDigest=reference,
        )

    def finish(self, task):
        before = len(self.turns)
        claimed = self.act(task, "run", planDigest=task["status"]["plan"]["fingerprint"])
        self.assertEqual(claimed["status"]["phase"], "Running")
        self.act(task, "run", 409, planDigest=task["status"]["plan"]["fingerprint"])
        for _ in range(150):
            delivery = self.get("tasks/" + task["metadata"]["name"])
            if delivery["status"]["phase"] != "Running":
                break
            time.sleep(0.01)
        self.assertEqual(delivery["status"]["phase"], "Succeeded")
        self.assertEqual(delivery["status"]["run"]["executionId"], claimed["status"]["executionId"])
        self.assertEqual(len(self.turns), before + 1)
        return delivery

    def suggestions(self):
        return self.post("memory/suggest", text=LESSON["title"], explain=True)["suggestions"]

    def test_admin_requires_private_regular_file_and_loopback(self):
        with self.assertRaises(ValueError), self.launch(origin="http://studio.invalid"):
            self.fail("Non-loopback admin login")
        with self.assertRaises(ValueError), self.launch(documents=False):
            self.fail("Document-only scope without opt-in")
        for mode in (0o640, 0o604):
            self.admin.chmod(mode)
            with self.subTest(mode=mode), self.assertRaises(ValueError), self.launch():
                self.fail("Readable outside the operator account")
        self.admin.chmod(0o600)
        for content in ("", " \n", "one\ntwo", "x" * 1025):
            self.admin.write_text(content)
            with self.subTest(length=len(content)), self.assertRaises(ValueError), self.launch():
                self.fail("Invalid admin file")
        self.admin.unlink()
        with self.assertRaises(FileNotFoundError), self.launch():
            self.fail("Missing admin file")
        target = self.state / "other"
        target.write_text(self.password)
        target.chmod(0o600)
        self.admin.symlink_to(target)
        with self.assertRaises(OSError), self.launch():
            self.fail("Followed admin symlink")
        self.assertFalse((self.state / "operator.json").exists())
        self.assertFalse(self.turns)

    def ask_elicitor(self, task, expected=200, **changes):
        meta = task["metadata"]
        fields = {"uid": meta["uid"], "revision": meta["resourceVersion"], "confirm": True,
                  "profile": self.get("session")["elicitor"]["profile"]}
        return self.post("tasks/" + meta["name"] + "/elicitation", expected, **{**fields, **changes})

    def test_governed_intake_requires_each_turn_and_owner_confirmation(self):
        os.environ["HT_CODEX_ELICITATION"] = "1"
        with self.studio():
            profile = self.get("session")["elicitor"]
            parts = {item["name"]: item["spec"] for item in self.get("catalog")}
            self.assertEqual(parts[profile["agent"]]["componentVersions"], profile["componentVersions"])
            self.assertEqual({parts[name]["category"] for name in profile["componentVersions"]},
                             {"Model", "Skill", "Harness"})
            start = self.post("tasks", 201, key=str(uuid4()), request="Define the return process.")
            self.ask_elicitor(start, 422, confirm=False)
            self.ask_elicitor(start, 409, profile="f" * 64)
            self.ask_elicitor(start, 409, referenceDigest="b" * 64)
            self.ask_elicitor(start, 422, tools=["write"])
            self.assertFalse(self.turns)
            self.intake_answer = dict(kind="question", question="Who receives the parcel?",
                                      outcome="", context="", constraints="", acceptance="")
            asked = self.ask_elicitor(start)
            self.assertEqual(asked["status"]["phase"], "Clarifying")
            self.assertEqual(asked["status"]["question"]["text"], self.intake_answer["question"])
            self.ask_elicitor(start, 409)
            self.assertEqual(len(self.turns), 1)
            self.intake_answer = dict(kind="draft", question="", outcome="Draft a return procedure.",
                                      context="Clerks at the front desk.", constraints="Use provided text.",
                                      acceptance="Show who signs.\nDescribe the receipt.")
            draft = self.ask_elicitor(asked, answer="A front desk clerk.")
            self.assertEqual(self.turns[-1]["reply"], "A front desk clerk.")
            self.assertEqual(draft["status"]["phase"], "AwaitingConfirmation")
            self.assertEqual(len(draft["status"]["elicitationTurns"]), 2)
            self.assertEqual(draft["status"]["elicitor"]["usage"]["inputTokens"], 40)
            accounting = self.get("usage")["elicitation"]
            self.assertEqual([(item["turn"], item["inputTokens"]) for item in accounting], [(1, 40), (2, 40)])
            self.assertNotIn("front desk", json.dumps(accounting))
            self.assertNotIn("plan", draft["status"])
            self.assertNotIn("brief", draft["spec"])
            self.ask_elicitor(draft, 409)
            planned = self.plan(draft)
            self.assertEqual(planned["spec"]["brief"]["acceptance"], "\n".join(CRITERIA))
            self.assertEqual(len(self.turns), 2)
            self.assertEqual(self.finish(planned)["status"]["elicitor"]["profile"], profile["profile"])

    def test_unsupported_reply_is_never_applied_or_retried(self):
        os.environ["HT_CODEX_ELICITATION"] = "1"
        with self.studio():
            task = self.post("tasks", 201, key=str(uuid4()), request="Write a procedure.")
            self.intake_answer = {"kind": "draft", "grant": True}
            self.ask_elicitor(task, 502)
            self.ask_elicitor(task, 409)
            self.assertEqual(len(self.turns), 1)
            manual = self.act(task, "reply", answer="Record the receipt.")
            self.assertEqual(manual["status"]["phase"], "AwaitingConfirmation")
            self.assertNotIn("elicitor", manual["status"])

    def test_withdrawal_during_version_lookup_stops_before_sending_the_prompt(self):
        os.environ["HT_CODEX_ELICITATION"] = "1"
        with self.studio():
            task = self.post("tasks", 201, key=str(uuid4()), request="Describe a project process.")
            def revoke(*args, **kwargs):
                self.scope.unlink()
                return worker.CLI_VERSION
            with patch.object(subprocess, "check_output", side_effect=revoke):
                self.ask_elicitor(task, 403, answer="Private text.")
            self.assertFalse(self.turns)

    def test_unplannable_brief_does_not_replace_the_conversation(self):
        os.environ["HT_CODEX_ELICITATION"] = "1"
        with self.studio():
            task = self.post("tasks", 201, key=str(uuid4()), request="Draft a guide.")
            self.intake_answer = dict(kind="draft", question="", outcome="Guide", context="x" * 3001,
                                      constraints="No external sources.", acceptance="Describe the procedure.")
            self.ask_elicitor(task, 409)
            current = self.get("tasks/" + task["metadata"]["name"])
            self.assertEqual(current["status"], task["status"])

    def test_manual_followup_preserves_the_assisted_answer(self):
        os.environ["HT_CODEX_ELICITATION"] = "1"
        with self.studio():
            task = self.post("tasks", 201, key=str(uuid4()), request="Describe an inspection.")
            self.intake_answer = dict(kind="question", question="Who signs?", outcome="",
                                      context="", constraints="", acceptance="")
            asked = self.ask_elicitor(task, answer="For intake staff.")
            draft = self.act(asked, "reply", answer="The supervisor.")
            self.assertEqual(draft["status"]["answerCount"], 2)
            self.assertEqual(draft["spec"]["answers"], [
                {"questionId": "outcome", "answer": "For intake staff."},
                {"questionId": asked["status"]["question"]["id"], "answer": "The supervisor."},
            ])
            self.assertEqual(len(self.turns), 1)

    def test_intake_requires_operator_activation(self):
        with self.studio():
            self.assertIsNone(self.get("session")["elicitor"])
            task = self.post("tasks", 201, key=str(uuid4()), request="Review a procedure.")
            self.post("tasks/" + task["metadata"]["name"] + "/elicitation", 405, confirm=True)
            self.assertFalse(self.turns)

    def test_admin_login_and_restart_revoke_old_sessions(self):
        with self.studio():
            self.post("logout")
            self.get("session", 401)
            self.post("login", 401, username="operator", password=self.password)
            self.post("login", 401, username="admin", password="wrong")
            self.post("login", username="admin", password=self.password)
            sid = self.client.cookies.get("ht_session")
            self.assertTrue(sid)
        with self.studio(previous_session=sid):
            self.assertEqual(self.get("tasks"), [])
            self.assertEqual(self.get("connections"), {"sites": [], "connections": [], "integrations": []})
            self.assertEqual(self.get("activity"), [])
            catalog = {entry["name"] for entry in self.get("catalog")}
            self.assertIn("codex-document-author", catalog)
            self.assertFalse(catalog & {"codex-patch-author", "github-hybridteam"})
            self.assertFalse(self.turns)

    def test_unverified_or_rejected_delivery_cannot_supply_a_reference(self):
        with self.studio():
            delivery = self.finish(self.plan(self.brief()))
            name = delivery["metadata"]["name"]
            path = self.state / "runs" / name / "task.json"
            original = path.read_bytes()
            stored = json.loads(original)
            stored["status"]["run"]["model"] = "another-model"
            path.write_text(json.dumps(stored))
            url = "memory/learning/" + name
            receipt = delivery["deliveryReview"]["digest"]
            ids = {"execution": delivery["status"]["executionId"], "receipt": receipt}
            decision = {"verdict": "needs-work", "comment": "The seal inspector is still unknown."}
            self.post(url, 409, **ids, confirm=True)
            self.act(delivery, "evaluate", 409, **decision, evidenceDigest=receipt)
            self.assertEqual(len(self.turns), 1)
            path.write_bytes(original)
            proposal = self.post(url, **ids, confirm=True)
            saved = self.post(url + "/draft", **ids, proposalDigest=proposal["proposalDigest"])
            self.act(delivery, "evaluate", **decision, evidenceDigest=receipt)
            self.post("memory/decision", 409, action="approve", digest=saved["draftDigest"])
            self.assertEqual(self.get("memory/references"), [])
            self.assertEqual(self.suggestions(), [])

    def test_direct_plan_requires_a_current_confirmation_and_scope(self):
        with self.studio():
            draft = self.brief()
            self.act(draft, "run", 409)
            planned = self.plan(draft)
            plan = planned["status"]["plan"]
            self.assertEqual(planned["status"]["phase"], "Planned")
            self.assertEqual(plan["agent"], "codex-document-author")
            self.assertFalse(
                {"origin", "sourceFiles", "baseCommit", "check", "memoryReference"} & plan.keys()
            )
            self.assertEqual(plan["deliveryContract"]["family"], "document")
            self.assertEqual(list(plan["deliveryContract"]["criterionIds"].values()), CRITERIA)
            self.act(planned, "run", 409)
            self.act(planned, "run", 409, planDigest="0" * 64)
            revised = self.plan(planned)
            self.assertNotEqual(plan["fingerprint"], revised["status"]["plan"]["fingerprint"])
            self.act(revised, "run", 409, planDigest=plan["fingerprint"])
            self.scope.unlink()
            self.act(revised, "run", 403, planDigest=revised["status"]["plan"]["fingerprint"])
            self.assertFalse(self.turns)

    def test_document_evidence_learning_review_reuse_and_withdrawal(self):
        with self.studio():
            delivered = self.finish(self.plan(self.brief()))
            name = delivered["metadata"]["name"]
            run = delivered["status"]["run"]
            report = delivered["deliveryReview"]
            self.assertFalse(report["unavailable"])
            self.assertRegex(report["digest"], r"^[a-f0-9]{64}$")
            self.assertEqual([item["text"] for item in report["criteria"]], CRITERIA)
            self.assertEqual(
                {r["field"] for r in report["inputs"] if r["role"] == "sent"},
                {"request", "brief", "materials"},
            )
            self.assertEqual(set(self.turns[0]), {"request", "brief", "materials"})
            self.assertEqual(run["document"], DOCUMENT)
            self.assertEqual(run["documentSha256"], digest(DOCUMENT))
            self.assertNotIn("codeChange", run)
            self.assertEqual(run["toolCalls"], [])
            self.assertEqual((run["modelSource"], run["model"]), ("requested", SCOPE["model"]))
            self.assertEqual(json.loads((self.state / "runs" / name / "document.json").read_text()), DOCUMENT)
            self.assertNotIn("evaluation", delivered["status"])
            self.assertEqual(self.get("memory"), [])

        with self.studio():
            self.assertEqual(self.get("tasks/" + name), delivered)
            url = "memory/learning/" + name
            ids = {"execution": run["executionId"], "receipt": report["digest"]}
            self.assertEqual(self.get(url)["state"], "ready")
            self.post(url, 422, **ids, confirm=False)
            self.post(url, 409, **dict(ids, receipt="0" * 64), confirm=True)
            self.assertEqual(len(self.turns), 1)
            proposal = self.post(url, **ids, confirm=True)
            self.assertEqual(proposal["state"], "proposed")
            self.assertEqual(proposal["usage"], {"inputTokens": 40, "outputTokens": 7})
            usage = self.get("usage")
            self.assertEqual(len(usage["receipts"]), 1)
            extra, = usage["learning"]
            self.assertEqual((extra["task"], extra["inputTokens"], extra["outputTokens"]), (name, 40, 7))
            self.assertEqual(extra["delivery"], "document")
            self.assertFalse({"request", "title", "proposal", "materials"} & extra.keys())
            self.assertNotIn("document", extra)
            self.assertNotIn("input", extra)
            self.assertEqual(self.turns[1]["artifactExcerpt"], DOCUMENT["artifact"])
            self.assertFalse({"request", "brief", "materials"} & self.turns[1].keys())
            self.assertEqual(self.get("memory"), [])
            self.post(url + "/draft", 409, **ids, proposalDigest="0" * 64)
            saved = self.post(url + "/draft", **ids, proposalDigest=proposal["proposalDigest"])
            key = saved["draftDigest"]
            (entry,) = self.get("memory")
            self.assertEqual((entry["digest"], entry["state"], entry["reviews"]), (key, "draft", []))
            self.assertEqual(entry["document"]["body"], LESSON["body"])
            self.assertEqual(entry["origin"]["kind"], "document")
            self.assertEqual(entry["origin"]["task"], name)
            self.assertEqual(entry["origin"]["execution"], ids["execution"])
            self.assertEqual(entry["origin"]["evidence"], ids["receipt"])
            self.assertEqual(entry["origin"]["document"], digest(DOCUMENT))
            self.assertEqual(entry["origin"]["components"]["codex-model"], SCOPE["model"])
            self.assertEqual(self.get("tasks/" + name), delivered)
            self.post("memory/decision", 409, digest=key, action="approve")
            decision = {"verdict": "accepted", "comment": "Synthetic warehouse review."}
            self.act(delivered, "evaluate", 409, **decision)
            self.act(delivered, "evaluate", 409, **decision, evidenceDigest="0" * 64)
            self.act(delivered, "evaluate", **decision, evidenceDigest=ids["receipt"])
            assessed = self.get("tasks/" + name)
            self.assertEqual(assessed["deliveryReview"]["reviewedDigest"], ids["receipt"])
            self.assertEqual(assessed["status"]["evaluation"]["verdict"], "accepted")
            self.assertEqual(self.get("memory/references"), [])
            self.assertEqual(self.suggestions(), [])
            self.post("memory/decision", digest=key, action="approve")

        with self.studio():
            self.assertEqual(self.post(url, **ids, confirm=True), saved)
            self.assertEqual(len(self.turns), 2)
            (ref,) = self.get("memory/references")
            self.assertEqual(ref["digest"], key)
            (match,) = self.suggestions()
            self.assertEqual((match["digest"], match["sourceTask"]), (key, name))
            second = self.finish(self.plan(self.brief(), key))
            self.assertEqual(self.turns[2]["reviewedReference"], ref)
            self.assertEqual(second["status"]["run"]["referenceSha256"], digest(ref))
            self.assertIn(
                ("memoryReference", "sent"),
                [(r.get("field"), r["role"]) for r in second["deliveryReview"]["inputs"]],
            )
            pending = self.plan(self.brief(), key)
            confirm = {"planDigest": pending["status"]["plan"]["fingerprint"]}
            path = self.state / "runs" / name / "document.json"
            original = path.read_bytes()
            path.write_text("{}")
            self.get("tasks/" + name, 409)
            self.get(url, 409)
            self.assertEqual(self.get("memory/references"), [])
            self.assertEqual(self.suggestions(), [])
            self.act(pending, "run", 409, **confirm)
            path.write_bytes(original)
            self.assertEqual(self.get("memory/references"), [ref])
            self.post("memory/decision", digest=key, action="withdraw")
            self.assertEqual(self.get("memory/references"), [])
            self.plan(self.brief(), key, 409)
            self.act(pending, "run", 409, **confirm)
            self.assertEqual(len(self.turns), 3)

        with self.studio():
            self.assertEqual(self.get("memory/references"), [])
            self.assertEqual(self.suggestions(), [])
            self.assertEqual(self.get("memory")[0]["state"], "withdraw")
            self.assertEqual(len(self.turns), 3)

    def test_expectations_follow_edits_without_changing_the_task_or_contacting_an_agent(self):
        with self.studio():
            task = self.post("tasks", 201, key=str(uuid4()), request="Escreva um guia de decisão.")
            path = "tasks/" + task["metadata"]["name"]
            self.assertIn("Quem", task["status"]["question"]["text"])
            self.assertEqual(self.get(path)["reviewPreview"]["type"], "docs")
            self.act(task, "reply", answer="Apoiar a leitura do resultado.")
            before = self.get(path)
            endpoint = path + "/review-preview"
            preview = self.post(endpoint, outcome="Guia", acceptance="Medir latência.\nComparar a tela.\nLer o guia.")
            self.assertEqual(preview["type"], "docs")
            self.assertEqual([row["expected"] for row in preview["criteria"]],
                             [["measurement"], ["screenshots"], ["document"]])
            self.post(endpoint, 422, outcome="Guia", acceptance="x" * 3001)
            self.assertEqual(self.get(path), before)
            self.assertEqual(self.turns, [])
            with patch.dict(DOCUMENT, criterionLinks=[{"criterion": "C2", "quote": "Inspect the seal."}]):
                result = self.finish(self.plan(before))
            first, second = result["deliveryReview"]["criteria"]
            self.assertNotIn("passage", first)
            self.assertEqual(second["passage"]["text"], "Inspect the seal.")
            self.assertEqual(second["signal"]["kind"], "missing")
            self.post(endpoint, 409, outcome="Changed after execution", acceptance="New criterion.")
            self.assertEqual(len(self.turns), 1)
