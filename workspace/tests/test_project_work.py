"""Project requests, designer consent, task-bound plans and isolated execution via Studio HTTP."""

import json
import sqlite3
import subprocess
import unittest
from contextlib import contextmanager
from dataclasses import replace
from threading import Event
from unittest.mock import patch
from uuid import uuid4

if __package__:
    from . import test_studio_dispatch as code
    from .test_pilot_kubernetes import DESTINATION
else:
    import test_studio_dispatch as code
    from test_pilot_kubernetes import DESTINATION

from lab.followup_cluster import ClusterError

from lab import agent_execution, project_checks

COUNTS = "workspace/hybridteam_workspace/counts.py"
UTIL = "workspace/hybridteam_workspace/helper.py"
TEST = """import unittest
from hybridteam_workspace import counts


class Counts(unittest.TestCase):
    def test_c1_zero(self):
        self.assertEqual(counts.count, 0)
"""
PROPOSAL = {"test": TEST, "summary": "Check zero.", "coverage": {"C1": "C1"},
            "usage": {"inputTokens": 12, "cachedInputTokens": 6, "outputTokens": 3}}


class ProjectWork(unittest.TestCase):
    def setUp(self):
        p = self.p = code.StudioDispatch()
        self.addCleanup(p.doCleanups)
        p.setUp()
        self.policy = {"kind": "project", "project": code.REPO, "key": "main", "model": "test-model",
                       "effort": "high", "modules": [COUNTS]}
        p.scope.write_text(json.dumps(self.policy))
        self.db = p.state / "workspace.sqlite3"
        self.base = "a" * 40
        code.worker.git.side_effect = self.git
        self.destination = self.enterContext(patch.object(agent_execution, "configured", return_value=DESTINATION))
        self.generate = self.enterContext(patch.object(project_checks, "generate", autospec=True,
                                                        return_value=PROPOSAL))
        self.preflight = self.enterContext(patch.object(agent_execution, "preflight", autospec=True))
        self.run = self.enterContext(patch.object(agent_execution, "run", autospec=True,
                                                   side_effect=ClusterError("synthetic")))
        self.enterContext(patch.object(project_checks.codex_exec, "execute", side_effect=AssertionError("No model")))

    def git(self, *args):
        if args[0] == "rev-parse" and args[1] != "--verify":
            return args[1].split("^")[0]
        if args[0] == "ls-tree":
            return "".join(f"100644 blob {self.base}\t{x}\n" for x in (COUNTS, UTIL))
        return self.base

    @contextmanager
    def studio(self, **overrides):
        p = self.p
        options = {"project_runs": True, "memory": True, "documents": True, **overrides}
        with code.application(p.state, p.dist, code.ORIGIN, p.scope, **options,
                              transport=code.httpx.MockTransport(p.github)) as (app, login):
            headers = {"Origin": code.ORIGIN, "X-HybridTeam-Workspace": "1"}
            with code.TestClient(app, base_url=code.ORIGIN, headers=headers) as p.client:
                p.post("login", **json.loads(login.read_text()))
                self.assertTrue(p.get("session")["projectWork"])
                yield p

    def start(self, event=None):
        p = self.p
        source = ({"source": event["id"], "sourceRevision": event["sourceRevision"]}
                  if event else {"projectCode": True})
        fields = dict(request="Preserve zero in counts.py", key=str(uuid4()), **source)
        task = p.post("tasks", 201, **fields)
        self.assertEqual(p.post("tasks", 201, **fields)["metadata"]["uid"], task["metadata"]["uid"])
        t = p.act(task, "reply", answer="Preserve zero.")
        m = t["metadata"]
        self.task = t
        self.path = "tasks/" + m["name"]
        self.scope = self.path + "/scope"
        selection = p.get(self.scope)
        self.assertEqual(selection["files"], [{"path": COUNTS, "selected": True, "reason": "mentioned"}])
        self.body = {"uid": m["uid"], "revision": m["resourceVersion"], "files": [COUNTS], "profile": selection["profile"],
                         "brief": dict(t["status"]["brief"], acceptance="Count zero."), "confirm": True}

    def propose(self, expected=200, **options):
        return self.p.post(self.scope, expected, **{**self.body, **options})

    def plan(self, proposal, expected=200, **fields):
        return self.p.act(self.task, "plan", expected, projectCheck=proposal["digest"],
                          requirements=self.task["status"]["suggestedRequirements"],
                          brief={**self.body["brief"], **fields})

    def test_two_tasks_have_separate_claims_and_preserve_pinned_revision(self):
        with self.studio() as p:
            self.start()
            first = self.path
            origin = p.get(first)["provenance"]
            self.assertEqual(origin["binding"], "project")
            self.assertEqual(origin["source"]["key"], self.base)
            before = self.base
            self.base = "c" * 40
            proposal = self.propose()
            self.assertEqual(self.propose(), proposal)
            self.assertEqual(p.get(self.scope)["proposal"], proposal)
            self.generate.assert_called_once()
            planned = self.plan(proposal)
            plan = planned["status"]["plan"]
            self.assertEqual(plan["baseCommit"], before)
            self.assertEqual(plan["projectCheck"], proposal["digest"])
            self.assertEqual(plan["check"]["coverage"], {"C1": "C1"})
            self.assertEqual(p.client.get("/api/" + first + "/verification").status_code, 409)
            p.act(planned, "run", 409, planDigest="f" * 64)
            self.run.assert_not_called()
            self.assertEqual(p.act(planned, "run")["status"]["phase"], "Queued")
            p.act(planned, "run", 409)
        executed = self.run.call_args.args[1]
        self.assertEqual(executed.test, TEST)
        dispatcher = agent_execution.Dispatcher(DESTINATION, executed, "test", None, None)
        for values in ([], [True, False], [False], [1]):
            dispatcher.values["original"] = values
            self.assertNotIn("originalPassed", dispatcher.receipt())
        dispatcher.values["original"] = [True, True]
        self.assertTrue(dispatcher.receipt()["originalPassed"])
        dispatcher.attempted = True
        self.assertNotIn("originalPassed", dispatcher.receipt())
        with self.studio() as p:
            self.assertEqual(p.get(first + "/verification")["test"], TEST)
            self.assertTrue(p.get("session")["codexRunEnabled"])
            self.start()
            self.plan(proposal, 409)
            new = self.propose()
            self.assertNotEqual(new["digest"], proposal["digest"])
            second = self.plan(new)
            self.assertNotEqual(second["status"]["plan"]["scopeSha256"], plan["scopeSha256"])
            p.act(second, "run")
        self.assertEqual(self.run.call_count, 2)
        self.p.check.assert_not_called()
        self.p.execute.assert_not_called()

    def test_proposal_consent_and_project_boundaries(self):
        with self.studio() as p:
            self.start()
            self.propose(403, confirm=False)
            self.propose(422, confirm=1)
            self.propose(422, files=[UTIL])
            self.propose(422, files=[COUNTS, COUNTS])
            self.propose(422, brief=dict(self.body["brief"], acceptance="One\nOne"))
            self.propose(409, profile="f" * 64)
            self.propose(409, revision="0")
            self.generate.assert_not_called()
            approved = self.propose()
            self.plan(approved, 409, context="Changed.")
            self.plan({"digest": "0" * 64}, 409)
            p.scope.unlink()
            self.plan(approved, 403)
            self.assertEqual(p.get(self.path)["status"]["phase"], "AwaitingConfirmation")
            self.run.assert_not_called()

    def test_failed_proposal_requires_another_explicit_attempt_and_keeps_partial_usage(self):
        with self.studio() as p:
            self.start()
            self.generate.side_effect = subprocess.TimeoutExpired("codex", 300)
            self.propose(502)
            self.propose(409)
            self.generate.assert_called_once()
            result = p.get(self.scope)
            self.assertEqual(result["failure"], "timeout")
            self.generate.side_effect = None
            self.propose(previous=result["attempt"])
            one, two = p.get("usage")["designs"]
            self.assertEqual([one["state"], two["state"]], ["failed", "ready"])
            self.assertNotIn("inputTokens", one)
            self.assertEqual(two["cachedInputTokens"], 6)
            self.assertEqual(two["turn"], 2)
            self.assertEqual(two["model"], self.policy["model"])
            self.assertNotIn("test", two)
            self.assertNotIn("brief", two)

    def test_imports_are_checked_before_the_model_and_only_granted_files_are_read(self):
        with self.studio():
            self.start()
            code.worker.blob.return_value = "from .helper import value\n"
            self.propose(422)
            self.generate.assert_not_called()
            self.assertNotIn(UTIL, [c.args[1] for c in code.worker.blob.call_args_list])
        self.destination.return_value = replace(DESTINATION, allowed_dependencies=(UTIL,))
        with self.studio():
            code.worker.blob.side_effect = lambda base, path, **kw: (
                "from .helper import value\n" if path == COUNTS else "value = 3\n")
            self.assertEqual(self.propose()["dependencies"], [UTIL])
            self.assertEqual(list(self.generate.call_args.args[3]), [COUNTS])

    def test_issue_is_rechecked_and_documents_stay_independent(self):
        with self.studio() as p:
            (option,) = p.get("connections")["integrations"]
            option["name"] = option.pop("displayName")
            cfg = p.post("connections", 201, **option)
            p.post(f"connections/{cfg['id']}/sync")
            self.start(next(item for item in p.get("activity") if item["source_key"] == "37"))
            proposal = self.propose()
            planned = self.plan(proposal)
            p.issue["state"] = "closed"
            p.act(planned, "run", 409)
            self.preflight.assert_not_called()
            doc = p.post("tasks", 201, request="Prepare the rollout guide", key=str(uuid4()))
            self.assertEqual(doc["status"]["classification"], "document")

    def test_changed_test_rejected_and_stale_attempt_interrupted_after_restart(self):
        with self.studio():
            self.start()
            item = self.propose()
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE pilot_designs SET data=json_set(data,'$.test','changed')")
        with self.studio():
            self.plan(item, 409)
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE pilot_designs SET state='running', data=NULL")
        with self.studio() as p:
            self.assertEqual(p.get(self.scope)["state"], "interrupted")
            self.propose(409)
            self.generate.assert_called_once()

    def test_owner_can_replace_a_proposal_without_paying_or_granting_execution(self):
        with self.studio() as p:
            self.start()
            model = self.propose()
            self.propose(403, testSource=TEST, previous=model["attempt"])
            manual = {"confirm": False, "previous": model["attempt"]}
            self.propose(422, testSource="import os", **manual)
            self.assertEqual(p.get(self.scope)["proposal"], model)
            updated = self.propose(testSource=TEST, **manual)
            self.assertEqual(self.propose(testSource=TEST, **manual), updated)
            self.assertEqual(updated["author"], "operator")
            self.assertNotEqual(updated["digest"], model["digest"])
            self.plan(model, 409)
            plan = self.plan(updated)["status"]["plan"]
            self.assertEqual(plan["checkAuthor"], "operator")
            self.assertNotIn("checkDesigner", plan)
            self.assertEqual(len(p.get("usage")["designs"]), 1)
            self.generate.assert_called_once()
            self.run.assert_not_called()

    def test_owner_test_needs_no_designer_call_and_is_bound_to_the_selected_files(self):
        with self.studio() as p:
            self.start()
            self.propose(422, testSource=TEST.replace("counts", "helper"), confirm=False)
            result = self.propose(testSource=TEST, confirm=False)
            self.assertEqual(result["coverage"], {"C1": "C1"})
            self.assertEqual(p.get("usage")["designs"], [])
            self.generate.assert_not_called()
            self.plan(result, 409, acceptance="A different criterion.")
            self.run.assert_not_called()

    def queue(self):
        self.start()
        return self.p.act(self.plan(self.propose()), "run")

    def cancel(self, t, expected=200, **fields):
        m = t["metadata"]
        data = {"uid": m["uid"], "revision": m["resourceVersion"], "executionId": t["status"]["executionId"]}
        return self.p.post(f"tasks/{m['name']}/cancel-queue", expected, **{**data, **fields})

    def test_withdrawal_wins_before_admission_and_cannot_cancel_a_later_execution(self):
        wait, running = Event(), Event()

        def block(*args):
            running.set()
            wait.wait(10)
            raise ClusterError("synthetic")

        self.run.side_effect = block
        with patch.dict("os.environ", HT_CODEX_PROJECT_WORKERS="1"), self.studio() as p:
            try:
                first = self.queue()
                self.assertTrue(running.wait(4))
                self.cancel(first, 409)
                queued = self.queue()
                self.assertEqual(p.get(self.path)["status"]["phase"], "Queued")
                self.assertNotIn("startedAt", queued["status"])
                self.cancel(queued, 409, executionId="other")
                restored = self.cancel(queued)
                self.assertEqual(restored["status"]["phase"], "Planned")
                self.assertEqual(restored["status"]["queueWithdrawal"]["reason"], "owner")
                self.assertNotIn("executionId", restored["status"])
                self.assertEqual(restored["status"]["plan"], queued["status"]["plan"])
                again = p.act(restored, "run")
                self.assertNotEqual(again["status"]["executionId"], queued["status"]["executionId"])
                self.cancel(queued, 409)
                self.assertEqual(p.get(self.path)["status"]["phase"], "Queued")
                self.assertFalse((p.state / "runs" / queued["metadata"]["name"]).exists())
                self.run.assert_called_once()
            finally:
                wait.set()
        self.assertEqual(self.run.call_count, 2)
        with self.studio() as p:
            self.assertEqual(p.get(self.path)["status"]["phase"], "Failed")

    def test_restart_returns_unstarted_reservations_to_the_owner_without_dispatch(self):
        with patch("lab.pilot_project.ThreadPoolExecutor.submit"), self.studio():
            queued = self.queue()
        with self.studio() as p:
            t = p.get(self.path)
            self.assertEqual(t["status"]["phase"], "Planned")
            self.assertEqual(t["status"]["queueWithdrawal"]["reason"], "restart")
            self.run.assert_not_called()
            self.cancel(queued, 409)
            p.act(t, "run")
        self.run.assert_called_once()

    def test_capacity_can_admit_independent_tasks_in_parallel(self):
        wait, second = Event(), Event()

        def block(*args):
            if self.run.call_count == 2:
                second.set()
            wait.wait(10)
            raise ClusterError("synthetic")

        self.run.side_effect = block
        with patch.dict("os.environ", HT_CODEX_PROJECT_WORKERS="2"), self.studio() as p:
            try:
                self.assertEqual(p.get("session")["projectWorkers"], 2)
                first = self.queue()
                another = self.queue()
                self.assertTrue(second.wait(4))
                for task in (first, another):
                    t = p.get("tasks/" + task["metadata"]["name"])
                    self.assertEqual(t["status"]["phase"], "Running")
                    self.assertIn("queuedAt", t["status"])
                    self.assertIn("startedAt", t["status"])
                    self.cancel(t, 409)
            finally:
                wait.set()
        self.assertEqual(self.run.call_count, 2)

    def test_revocation_before_a_worker_is_available_never_creates_a_job(self):
        pending = []
        with self.studio() as p:
            with patch("lab.pilot_project.ThreadPoolExecutor.submit",
                       side_effect=lambda fn, *args: pending.append((fn, args))):
                self.queue()
            (fn, args), = pending
            p.scope.unlink()
            fn(*args)
            restored = p.get(self.path)
            self.assertEqual(restored["status"]["phase"], "Planned")
            self.assertEqual(restored["status"]["queueWithdrawal"]["reason"], "authorization")
            self.assertFalse((p.state / "runs" / restored["metadata"]["name"]).exists())
            self.run.assert_not_called()
