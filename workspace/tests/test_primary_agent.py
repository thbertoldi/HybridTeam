"""Exercise primary Kubernetes plans, authorization and receipts through offline Studio HTTP."""

import json
import os
import subprocess
import time
import unittest
from dataclasses import replace
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException
from lab.followup_cluster import ClusterError
from lab.pilot_project import PilotProject, worker

from lab import agent_execution, pilot_documents

if __package__:
    from . import test_direct_studio as documents
    from . import test_studio_dispatch as code
    from .test_pilot_kubernetes import DESTINATION
else:
    import test_direct_studio as documents
    import test_studio_dispatch as code
    from test_pilot_kubernetes import DESTINATION

protocol = agent_execution.protocol


def complete_document(cluster, job, path, execution, verify, report):
    """Stand in for the agent boundary while letting Studio verify and reload the files."""
    verify()
    dispatch = agent_execution.Dispatcher(cluster, job, execution, verify, report)
    name = dispatch.name("agent")
    dispatch.attempted = True
    dispatch.usage = {"inputTokens": 40, "outputTokens": 7}
    dispatch.checkpoint({
        "version": "agent", "name": name, "uid": str(uuid4()), "pod": name + "-abcde", "podUID": str(uuid4()),
        "serviceAccount": name, "imageID": dispatch.plan["kubernetes"]["image"],
        "started": worker.now(), "finished": worker.now(), "cleaned": True,
    })
    verify()
    run = {
        **pilot_documents._receipt(dispatch.plan, execution), **pilot_documents._sent_inputs(job.task),
        **pilot_documents._delivery(documents.DOCUMENT), "kubernetes": dispatch.receipt(), "usage": dispatch.usage,
    }
    (path / "document.json").write_bytes(pilot_documents._document(documents.DOCUMENT))
    job.task["status"].update(phase="Succeeded", finishedAt=worker.now(), run=run)
    worker.save(path, job.task)
    return True


class PrimaryAgent(unittest.TestCase):
    def fixture(self, cls=code.StudioDispatch):
        p = cls()
        self.addCleanup(p.doCleanups)
        p.setUp()
        self.enterContext(patch.dict(os.environ, HT_CODEX_FOLLOWUP="0"))
        self.configured = self.enterContext(patch.object(agent_execution, "configured", return_value=DESTINATION))
        self.preflight = self.enterContext(patch.object(agent_execution, "preflight", autospec=True, return_value=None))
        self.remote = self.enterContext(patch.object(agent_execution, "run", autospec=True,
                                                    side_effect=ClusterError("permission")))
        for owner, name in ((worker, "reproduces"), (worker, "work"), (pilot_documents, "work"),
                            (worker.codex_delivery, "check_files"), (subprocess, "Popen")):
            guard = self.enterContext(patch.object(owner, name, side_effect=AssertionError("Unexpected local run")))
            self.addCleanup(guard.assert_not_called)
        return p

    def confirmed_plan(self, p, task, *, document=False):
        self.assertEqual(task["status"]["phase"], "Planned")
        plan = task["status"]["plan"]
        self.assertEqual(plan["agent"], pilot_documents.AGENT if document else worker.AGENT)
        self.assertEqual(plan["taskUID"], task["metadata"]["uid"])
        self.assertEqual(plan["fingerprint"], worker.digest({k: v for k, v in plan.items() if k != "fingerprint"}))
        target = plan["kubernetes"]
        self.assertEqual(target, agent_execution.destination(self.configured.return_value, plan))
        self.assertEqual(target["workerSha256"], agent_execution.agent_package.checksum())
        self.assertEqual(target["checkDeadlineSeconds"], None if document else DESTINATION.deadline)
        for hidden in (DESTINATION.server, str(DESTINATION.ca), str(DESTINATION.token), DESTINATION.policy_uid):
            self.assertNotIn(hidden, str(plan))
        runtime = protocol.runtime(document)
        self.assertEqual(plan["components"][2], runtime)
        tools = [part for part in plan["components"] if part["category"] == "Tool"]
        self.assertEqual(tools, [] if document else [protocol.TOOL])
        entries = {entry["name"]: entry["spec"] for entry in p.get("catalog")}
        agent = entries[plan["agent"]]
        self.assertIn(runtime["name"], agent["components"])
        self.assertEqual(entries[runtime["name"]]["settings"], runtime["settings"])
        self.assertEqual("python.test" in plan["requiredCapabilities"], not document)
        self.assertEqual(protocol.TOOL["name"] in agent["components"], not document)
        if not document:
            self.assertEqual(entries[protocol.TOOL["name"]]["settings"], protocol.TOOL["settings"])
        self.configured.assert_called_with(documents.SCOPE["project"])
        self.remote.assert_not_called()
        return plan

    def finished(self, p, claimed, expected="Failed"):
        path = "tasks/" + claimed["metadata"]["name"]
        self.assertEqual(claimed["status"]["phase"], "Running")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            current = p.get(path)
            if current["status"]["phase"] != "Running":
                break
            time.sleep(0.01)
        self.assertEqual(current["status"]["phase"], expected)
        self.assertEqual(current["status"]["executionId"], claimed["status"]["executionId"])
        self.remote.assert_called_once()
        return current

    def test_code_plan_has_a_test_tool_and_keeps_the_checkpoint_on_failure(self):
        p = self.fixture()
        started, release = Event(), Event()

        def pause(cluster, job, path, execution, verify, report):
            verify()
            dispatch = agent_execution.Dispatcher(cluster, job, execution, verify, report)
            dispatch.checkpoint({"version": "agent", "name": dispatch.name("agent"), "uid": str(uuid4())})
            verify()
            started.set()
            self.assertTrue(release.wait(6))
            raise ClusterError("permission")

        self.remote.side_effect = pause
        with p.studio() as session:
            self.assertTrue(session["codexRunEnabled"])
            task = p.plan()
            plan = self.confirmed_plan(p, task)
            self.assertEqual(plan["origin"]["key"], "37")
            self.assertEqual(plan["sourceFiles"][0]["sha256"], worker.sha("count = 1\n"))
            p.act(task, "run", 409, planDigest="0" * 64)
            p.act(task, "run", 422, kubernetes=plan["kubernetes"])
            self.remote.assert_not_called()
            claim = p.act(task, "run")
            try:
                self.assertTrue(started.wait(5))
                active = p.get("tasks/" + task["metadata"]["name"])["status"]
                self.assertEqual(active["phase"], "Running")
                record = active["run"]
                self.assertEqual(record["executionId"], claim["status"]["executionId"])
                self.assertEqual(record["kubernetes"]["planFingerprint"], plan["fingerprint"])
                (entry,) = record["kubernetes"]["jobs"]
                self.assertEqual(entry["name"], protocol.job_name(record["executionId"], plan["fingerprint"], "agent"))
                p.act(task, "run", 409)
            finally:
                release.set()
            failed = self.finished(p, claim)
            run = failed["status"]["run"]
            self.assertEqual((run["state"], run["workerPool"]), ("TASK_STATE_FAILED", "Kubernetes"))
            self.assertEqual(run["kubernetes"]["jobs"], [entry])
            self.assertFalse(run["kubernetes"]["modelAttempted"])
            self.assertEqual(run["toolCalls"], [])
            self.assertFalse(p.get("session")["codexRunEnabled"])
            p.execute.assert_not_called()
            p.check.assert_not_called()
        with p.studio() as session:
            self.assertFalse(session["codexRunEnabled"])
            self.assertEqual(p.get("tasks/" + task["metadata"]["name"])["status"], failed["status"])
            self.remote.assert_called_once()

    def test_admission_failure_before_claim_preserves_the_plan_and_the_one_run(self):
        p = self.fixture()
        self.preflight.side_effect = ClusterError("admission")
        with p.studio():
            task = p.plan()
            plan = self.confirmed_plan(p, task)
            self.preflight.assert_not_called()
            p.act(task, "run", 409)
            self.preflight.assert_called_once_with(DESTINATION, plan)
            current = p.get("tasks/" + task["metadata"]["name"])
            self.assertEqual(current["status"], task["status"])
            self.assertTrue(p.get("session")["codexRunEnabled"])
            self.remote.assert_not_called()
            p.execute.assert_not_called()
            p.check.assert_not_called()

    def test_changed_or_withdrawn_destination_cannot_run_an_existing_plan_or_fall_back(self):
        p = self.fixture()
        changed = replace(DESTINATION, server="https://changed.invalid")
        with p.studio():
            task = p.plan()
            before = self.confirmed_plan(p, task)
            for target in (changed, None):
                self.configured.return_value = target
                p.act(task, "run", 403)
            self.remote.assert_not_called()
        self.configured.return_value = changed
        with p.studio():
            p.act(task, "run", 409)
            self.assertTrue(p.get("session")["codexRunEnabled"])
            revised = p.act(task, "plan", brief=task["spec"]["brief"], requirements=task["spec"]["requirements"])
            after = self.confirmed_plan(p, revised)
            self.assertNotEqual(before["kubernetes"]["destinationSha256"], after["kubernetes"]["destinationSha256"])
            self.assertNotEqual(before["fingerprint"], after["fingerprint"])
            p.act(revised, "run", 409, planDigest=before["fingerprint"])
            self.remote.assert_not_called()
            p.execute.assert_not_called()
            p.check.assert_not_called()

    def test_withdrawing_the_agent_alone_blocks_the_next_operation(self):
        p = self.fixture()
        stopped = Event()
        original = PilotProject.check_agent

        def revoke(cluster, job, path, execution, verify, report):
            verify()
            controller = guard.call_args.args[0]
            plan = job.task["status"]["plan"]
            controller.entries.pop(plan["agent"])
            self.assertTrue(all(c["name"] in controller.entries for c in plan["components"]))
            try:
                verify()
            except HTTPException as exc:
                self.assertEqual(exc.status_code, 403)
                stopped.set()
                raise
            self.fail("All components remain available, but their agent was withdrawn")

        self.remote.side_effect = revoke
        with patch.object(PilotProject, "check_agent", autospec=True, side_effect=original) as guard, p.studio():
            task = p.plan()
            self.finished(p, p.act(task, "run"))
            self.assertTrue(stopped.is_set())
            p.execute.assert_not_called()

    def test_target_changed_during_issue_revalidation_does_not_consume_the_one_run(self):
        p = self.fixture()
        with p.studio():
            task = p.plan()

            def withdraw():
                self.configured.return_value = None

            p.before_response = withdraw
            p.act(task, "run", 403)
            self.assertTrue(p.get("session")["codexRunEnabled"])
            self.assertEqual(p.get("tasks/" + task["metadata"]["name"])["status"]["phase"], "Planned")
            self.remote.assert_not_called()
            p.execute.assert_not_called()

    def test_scoped_code_binds_both_criteria_and_the_pinned_check_dependencies(self):
        p = self.fixture()
        scope = json.loads(p.scope.read_text())
        base = "charts/hybridteam-catalog/files/"
        primary = base + "adaptation.py"
        dependencies = [base + name + ".py" for name in (
            "component_review", "composition", "planner", "run_substrate", "task_contract",
            "task_granularity", "task_scope",
        )]
        scope.update(file=primary, test="test_same_composition", acceptance="Rank versions.\nPrefer strong links.",
                     delivery={"files": [primary], "dependencies": dependencies})
        scope["skills"].append("explain-delivery")
        p.scope.write_text(json.dumps(scope))
        self.configured.return_value = replace(DESTINATION, allowed_dependencies=tuple(dependencies))
        with p.studio():
            task = p.plan()
            plan = self.confirmed_plan(p, task)
            self.assertEqual(plan["check"]["coverage"], {"C1": "C1", "C2": "C2"})
            self.assertEqual([entry["path"] for entry in plan["sourceFiles"]], [primary])
            self.assertEqual([entry["path"] for entry in plan["check"]["dependencies"]], dependencies)
            self.configured.return_value = DESTINATION
            p.act(task, "run", 403)
            self.remote.assert_not_called()
            self.assertTrue(p.get("session")["codexRunEnabled"])

    def test_revocation_after_claim_is_checked_again_before_another_operation(self):
        p = self.fixture()
        stopped = Event()

        def revoke(cluster, job, path, execution, verify, report):
            verify()
            dispatch = agent_execution.Dispatcher(cluster, job, execution, verify, report)
            dispatch.checkpoint({"version": "agent", "name": dispatch.name("agent")})
            with patch.object(self.configured, "return_value", None):
                try:
                    verify()
                except HTTPException as exc:
                    self.assertEqual(exc.status_code, 403)
                    stopped.set()
                    raise
            self.fail("A revoked destination cannot authorize another operation")

        self.remote.side_effect = revoke
        with p.studio():
            task = p.plan()
            result = self.finished(p, p.act(task, "run"))
            self.assertTrue(stopped.is_set())
            self.assertFalse(result["status"]["run"]["kubernetes"]["modelAttempted"])
            self.assertEqual(result["status"]["run"]["state"], "TASK_STATE_FAILED")
            self.assertNotIn("delivery", result["status"]["run"])
            p.act(task, "run", 409)
            p.execute.assert_not_called()
            p.check.assert_not_called()

    def test_document_plan_has_no_code_tool_and_keeps_its_own_verified_receipt(self):
        p = self.fixture(documents.DirectStudio)
        self.remote.side_effect = complete_document
        with p.studio():
            task = p.plan(p.brief())
            plan = self.confirmed_plan(p, task, document=True)
            self.assertFalse({"origin", "sourceFiles", "baseCommit", "check"} & plan.keys())
            p.act(task, "run", 409)
            self.remote.assert_not_called()
            claim = p.act(task, "run", planDigest=plan["fingerprint"])
            completed = self.finished(p, claim, "Succeeded")
            run = completed["status"]["run"]
            self.assertEqual((run["document"], run["toolCalls"]), (documents.DOCUMENT, []))
            self.assertEqual(run["workerPool"], "Kubernetes")
            self.assertEqual([job["version"] for job in run["kubernetes"]["jobs"]], ["agent"])
            self.assertEqual(run["kubernetes"]["planFingerprint"], plan["fingerprint"])
            self.assertEqual(p.turns, [])
        self.configured.return_value = None
        with p.studio():
            saved = p.get("tasks/" + task["metadata"]["name"])
            self.assertEqual(saved["status"], completed["status"])
            self.assertEqual(saved["deliveryReview"]["digest"], completed["deliveryReview"]["digest"])
            self.remote.assert_called_once()
