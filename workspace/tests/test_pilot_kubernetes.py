"""Verify Studio's HTTP consent and history across local and Kubernetes execution."""

import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from lab.followup_cluster import Cluster, ClusterError

from lab import followup_jobs, pilot_followup

if __package__:
    from . import test_followup_decision as document
    from . import test_pilot_followup as checks
else:
    import test_followup_decision as document
    import test_pilot_followup as checks

DESTINATION = Cluster(
    "lab", "test-project", "https://synthetic.invalid", Path("/unused/ca"), Path("/unused/key"),
    str(uuid4()), "c" * 64, "sandbox", 45,
)


def approval(preview):
    return {**{k: preview[k] for k in ("execution", "receipt", "preview", "proposalDigest")},
            "requestId": str(uuid4()), "confirm": True}


def observe(cluster, inputs, record, verify, checkpoint):
    jobs = []
    for version in ("original", "candidate"):
        if getattr(inputs, version) is not None:
            verify()
            checkpoint({"version": version, "name": version})
            jobs.append({"version": version, "uid": str(uuid4()), "cleaned": True})
    result = (document.OBSERVATION if inputs.original is None else
              {**checks.OBSERVATION, "candidate": [{"name": checks.CASE, "state": "failed"}]})
    return {**result, "kubernetes": {"target": cluster.target, "namespace": cluster.namespace, "jobs": jobs}}


class KubernetesFollowup(unittest.TestCase):
    def setUp(self):
        self.flow = checks.Followup()
        self.addCleanup(self.flow.doCleanups)
        self.destination = self.enterContext(patch.object(Cluster, "configured", return_value=None))
        self.enterContext(patch.object(Cluster, "connect", side_effect=AssertionError("No live cluster")))
        self.remote = self.enterContext(patch.object(followup_jobs, "observe", autospec=True, side_effect=observe))

    def completed_local(self):
        flow = self.flow
        pilot = flow.fixture()
        with pilot.studio() as session:
            self.assertNotIn("kubernetes", session["codexFollowup"])
            flow.start(pilot)
            self.receipt = pilot.state / "runs" / flow.task["metadata"]["name"] / "task.json"
            self.saved = self.receipt.read_bytes()
            proposal = pilot.post(flow.route, **flow.request)
            self.prior = pilot.post(flow.authorize, **checks.run(proposal))
            (self.original,) = self.prior["items"]
            self.assertEqual(self.original["observation"], checks.OBSERVATION)
            self.recheck = flow.route + "/" + self.original["id"] + "/recheck"
            self.assertEqual(pilot.client.get("/api/" + self.recheck).status_code, 403)
            flow.observer.assert_called_once()
            flow.model.assert_called_once()
            self.remote.assert_not_called()
        self.destination.return_value = DESTINATION
        return pilot

    def decide(self, pilot, digest, expected=409):
        pilot.act(self.flow.task, "evaluate", expected, evidenceDigest=self.prior["receipt"],
                  followupDigest=digest, **checks.evidence.ACCEPT)

    def test_repeat_the_exact_local_test_without_another_model_call_or_overwriting_evidence(self):
        p = self.completed_local()
        flow = self.flow
        with p.studio(enabled=False) as session, patch.object(
            subprocess, "check_output", side_effect=AssertionError("Rechecking must not call the CLI")
        ):
            self.assertEqual(session["codexFollowup"]["kubernetes"], DESTINATION.public())
            self.assertEqual(p.post(flow.authorize, **checks.run(self.prior)), self.prior)
            preview = p.get(self.recheck)
            self.assertEqual(preview["environment"]["kubernetes"], DESTINATION.public())
            self.assertEqual(preview["proposalDigest"], self.original["proposalDigest"])
            for hidden in (DESTINATION.server, str(DESTINATION.token), str(DESTINATION.ca), "import unittest"):
                self.assertNotIn(hidden, str(preview))
            self.remote.assert_not_called()
            body = approval(preview)
            listing = p.post(self.recheck, **body)
            self.assertEqual(p.post(self.recheck, **body), listing)
            self.assertEqual(p.get(flow.route), listing)
            original, repeated = listing["items"]
            self.assertEqual(original, self.original)
            self.assertEqual(original["usage"], checks.USAGE)
            self.assertEqual((repeated["id"], repeated["state"], repeated["usage"]),
                             (body["requestId"], "completed", {}))
            self.assertEqual((repeated["parent"], repeated["parentDigest"]),
                             (original["id"], original["proposalDigest"]))
            self.assertNotEqual(repeated["proposalDigest"], original["proposalDigest"])
            for field in ("turn", "turnDigest", "criterion", "question", "answer", "goal", "proposal", "profile"):
                self.assertEqual(repeated[field], original[field])
            self.assertEqual(repeated["environment"], preview["environment"])
            self.assertNotEqual(original["observation"]["candidate"], repeated["observation"]["candidate"])
            self.assertNotIn("dispatches", repeated)
            destination, inputs, running, _, _ = self.remote.call_args.args
            self.assertEqual(destination, DESTINATION)
            self.assertEqual(inputs, flow.observer.call_args.args[0])
            self.assertEqual(running["proposal"]["test"], flow.observer.call_args.args[1])
            self.assertEqual(running["state"], "running")
            self.assertEqual(p.get(flow.path)["status"], flow.task["status"])
            dialogue = p.get(flow.path + "/conversation")
            local, remote = dialogue["sources"][-2:]
            self.assertEqual(local["id"], "check-" + original["id"])
            self.assertEqual(remote["id"], "check-" + repeated["id"])
            self.assertIn("Local result", local["text"])
            self.assertIn("Kubernetes result", remote["text"])
            self.assertNotIn(DESTINATION.namespace, str(remote))
            self.assertNotIn("import unittest", str(remote))

        with p.studio():
            self.assertEqual(p.post(self.recheck, **body), listing)
            self.assertEqual(p.get(flow.route + "/" + original["id"])["item"], original)
            self.assertNotEqual(self.prior["digest"], listing["digest"])
            self.decide(p, self.prior["digest"])
            self.decide(p, listing["digest"], 200)
            task = p.get(flow.path)
            self.assertEqual(task["status"]["evaluation"]["followupDigest"], listing["digest"])
            self.assertEqual(task["deliveryReview"]["digest"], self.prior["receipt"])
            p.post(self.recheck, 409, **approval(preview))
            self.assertEqual(p.get(flow.route), listing)
            self.assertEqual(self.receipt.read_bytes(), self.saved)
        flow.observer.assert_called_once()
        flow.model.assert_called_once()
        self.remote.assert_called_once()

    def test_pending_recheck_blocks_another_dispatch_and_assessment_but_allows_polling(self):
        p = self.completed_local()
        flow = self.flow
        started, release = Event(), Event()

        def pause(*args):
            started.set()
            self.assertTrue(release.wait(8))
            return observe(*args)

        self.remote.side_effect = pause
        with p.studio(), ThreadPoolExecutor(max_workers=1) as pool:
            body = approval(p.get(self.recheck))
            request = pool.submit(p.post, self.recheck, **body)
            try:
                self.assertTrue(started.wait(5))
                pending = p.post(self.recheck, **body)
                self.assertEqual(pending, p.get(flow.route))
                original, running = pending["items"]
                self.assertEqual(original, self.original)
                self.assertEqual((running["state"], running["observation"], running["usage"]),
                                 ("running", None, {}))
                p.post(self.recheck, 409, **approval(p.get(self.recheck)))
                p.post(flow.route, 409, **checks.plan(p.get(flow.preview), flow.turn))
                self.decide(p, pending["digest"])
                self.assertNotIn("evaluation", p.get(flow.path)["status"])
            finally:
                release.set()
            result = request.result()
            self.assertEqual(result["items"][-1]["state"], "completed")
            self.assertNotEqual(pending["digest"], result["digest"])
            self.assertEqual(p.post(self.recheck, **body), result)
            self.remote.assert_called_once()
            flow.model.assert_called_once()

    def test_input_and_destination_changes_require_a_fresh_authorization(self):
        p = self.completed_local()
        with p.studio():
            before = p.get(self.recheck)
            body = approval(before)
            for fields in ({"confirm": False}, {"confirm": 1}, {"test": checks.PROPOSAL["test"]},
                           {"environment": before["environment"]}, {"goal": "other"}, {"criterion": "C2"}):
                p.post(self.recheck, 422, **(body | fields))
            for fields in ({"preview": "0" * 64}, {"proposalDigest": "0" * 64}, {"receipt": "0" * 64},
                           {"requestId": self.original["id"]}):
                p.post(self.recheck, 409, **(body | fields))
            with patch.object(checks.code.worker, "blob", return_value="changed"):
                p.post(self.recheck, 409, **body)
            project = self.flow.install.call_args.args[0]
            with patch.dict(project.entries, {pilot_followup.GRANT: {}}):
                p.post(self.recheck, 403, **body)
            self.destination.return_value = None
            p.post(self.recheck, 403, **body)
            self.destination.side_effect = ValueError("missing config")
            p.post(self.recheck, 403, **body)
            self.destination.side_effect = None
            self.assertEqual(p.get(self.flow.route), self.prior)
        self.destination.return_value = replace(DESTINATION, server="https://changed.invalid")
        with p.studio():
            current = p.get(self.recheck)
            self.assertNotEqual(before["environment"]["runnerSha256"], current["environment"]["runnerSha256"])
            self.assertNotEqual(before["preview"], current["preview"])
            p.post(self.recheck, 409, **body)
            self.assertEqual(p.get(self.flow.route), self.prior)
        self.destination.return_value = None
        with p.studio():
            p.post(self.recheck, 403, **body)
        self.remote.assert_not_called()
        self.flow.model.assert_called_once()
        self.flow.observer.assert_called_once()

    def test_failure_and_revoked_permission_between_jobs_do_not_save_partial_observations_or_retry(self):
        p = self.completed_local()
        with p.studio():
            project = self.flow.install.call_args.args[0]

            def revoke(cluster, inputs, record, verify, checkpoint):
                verify()
                checkpoint({"version": "original", "name": "original", "uid": "1", "cleaned": True})
                with patch.dict(project.entries, {pilot_followup.GRANT: {}}):
                    verify()
                self.fail("A revoked grant cannot authorize the second Job")

            for attempt, failure in enumerate((ClusterError("permission"), revoke), start=1):
                self.remote.side_effect = failure
                body = approval(p.get(self.recheck))
                p.post(self.recheck, 409, **body)
                saved = p.get(self.flow.route)
                self.assertEqual(saved["items"][0], self.original)
                failed = saved["items"][-1]
                self.assertEqual((failed["state"], failed["usage"], failed["observation"]), ("failed", {}, None))
                if attempt == 1:
                    self.assertEqual(failed["failure"], "permission")
                else:
                    self.assertTrue(failed["dispatches"]["original"]["cleaned"])
                    self.assertNotIn("candidate", failed["dispatches"])
                self.assertEqual(p.post(self.recheck, **body), saved)
                self.assertEqual(self.remote.call_count, attempt)
            self.flow.model.assert_called_once()
            self.flow.observer.assert_called_once()

    def test_a_new_attachment_during_dispatch_keeps_both_records_on_the_prior_receipt(self):
        p = self.completed_local()
        flow = self.flow

        def amend(cluster, inputs, record, verify, checkpoint):
            verify()
            checks.evidence.attach(p, flow.task, checks.evidence.TEST)
            verify()
            self.fail("A different evidence revision cannot authorize the second Job")

        self.remote.side_effect = amend
        with p.studio():
            body = approval(p.get(self.recheck))
            p.post(self.recheck, 409, **body)
            current = p.get(flow.route)
            self.assertNotEqual(current["receipt"], self.prior["receipt"])
            self.assertEqual((current["digest"], current["items"]), ("", []))
            previous = p.get(flow.path)["deliveryReview"]["followups"]["previous"]
            self.assertEqual([(item["id"], item["state"]) for item in previous], [
                (self.original["id"], "completed"), (body["requestId"], "failed"),
            ])
            self.assertEqual(previous[0]["observation"], checks.OBSERVATION)
            self.assertIsNone(previous[1]["observation"])
            p.post(self.recheck, 409, **body)
            self.remote.assert_called_once()
            flow.model.assert_called_once()

    def test_new_document_proposal_only_runs_on_the_previewed_destination(self):
        flow = self.flow
        p = flow.fixture(checks.documents.DirectStudio)
        self.destination.return_value = DESTINATION
        with p.studio():
            flow.start(p, document=True)
            flow.model.return_value = document.PROPOSAL, checks.USAGE
            proposal = p.post(flow.route, **flow.request)
            (item,) = proposal["items"]
            self.assertEqual((item["state"], item["usage"]), ("proposed", checks.USAGE))
            self.assertEqual(item["environment"]["kubernetes"], DESTINATION.public())
            self.assertNotIn("parent", item)
            self.assertNotIn(DESTINATION.namespace, flow.model.call_args.args[0])
            self.remote.assert_not_called()
        for cluster in (None, replace(DESTINATION, ca_digest="b" * 64)):
            self.destination.return_value = cluster
            with p.studio():
                p.post(flow.authorize, 409, **checks.run(proposal))
                self.assertEqual(p.get(flow.route), proposal)
                self.remote.assert_not_called()
        self.destination.return_value = DESTINATION
        with p.studio():
            listing = p.post(flow.authorize, **checks.run(proposal))
            self.assertEqual(listing, p.post(flow.authorize, **checks.run(proposal)))
            (completed,) = listing["items"]
            self.assertEqual(completed["state"], "completed")
            self.assertEqual(completed["usage"], checks.USAGE)
            self.assertIsNone(completed["observation"]["original"])
            self.assertEqual(completed["observation"]["candidate"], document.OBSERVATION["candidate"])
            self.assertIsNone(self.remote.call_args.args[1].original)
            self.assertEqual(self.remote.call_args.args[2]["proposal"]["test"], document.PROPOSAL["test"])
            self.remote.assert_called_once()
            flow.observer.assert_not_called()
            flow.model.assert_called_once()
