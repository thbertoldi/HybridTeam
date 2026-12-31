"""Inject transport failures and competing writes at the controller's actual status boundary."""

import http.client
import json
import os
import sys
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError, URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog/files"))
with patch.dict(sys.modules), patch.dict(os.environ, PROJECT_NAMESPACE="recovery"):
    import workflow


SECRET = "fixture-secret-do-not-log"
PLAN = {"ready": True, "fingerprint": "pinned-revision", "source": "brief"}


def error(code):
    # StatusStore replaces kube(), which has already closed the HTTP response.
    with HTTPError("https://offline", code, SECRET, {}, None) as failure:
        return failure


def task():
    return {
        "apiVersion": "hybridteam.local/v1alpha1", "kind": "EngineeringTask",
        "metadata": {"name": "review", "uid": "first-uid", "namespace": workflow.NAMESPACE,
                     "generation": 3, "resourceVersion": "10"},
        "spec": {"action": "run", "requestedBy": "owner", "request": "Review this API."},
        "status": {"phase": "Planned", "observedGeneration": 2, "plan": deepcopy(PLAN),
                   "fit": {"classification": "engineering"}, "confirmedBy": "owner"},
    }


class StatusStore:
    """The only accepted write is a UID and resourceVersion matched status PUT."""

    def __init__(self):
        self.current = task()
        self.reads = 0
        self.writes = []
        self.before, self.after, self.on_read = {}, {}, {}

    def bump(self):
        meta = self.current["metadata"]
        meta["resourceVersion"] = str(int(meta["resourceVersion"]) + 1)

    @staticmethod
    def fault(events, index, snapshot):
        event = events.get(index)
        if isinstance(event, BaseException):
            raise event
        if event:
            event(snapshot)

    def __call__(self, path, method="GET", body=None):
        base = workflow.API + "/engineeringtasks/review"
        if method == "GET" and path == base:
            self.reads += 1
            self.fault(self.on_read, self.reads, self.current)
            return deepcopy(self.current)
        if method != "PUT" or path != base + "/status":
            raise AssertionError((method, path))
        self.writes.append(deepcopy(body))
        number = len(self.writes)
        self.fault(self.before, number, self.current)
        if any(body["metadata"][k] != self.current["metadata"][k]
               for k in ("uid", "namespace", "name", "resourceVersion")):
            raise error(409)
        self.current["status"] = deepcopy(body["status"])
        self.bump()
        response = deepcopy(self.current)
        self.fault(self.after, number, response)
        return response


class KubeTransportTest(unittest.TestCase):
    def test_failed_response_is_closed_before_retry(self):
        for code in (404, 409, 429, 503):
            with self.subTest(code=code), BytesIO(SECRET.encode()) as body:
                failure = HTTPError("https://offline", code, "test", {}, body)
                with (
                    patch.object(workflow, "cluster_tls") as tls,
                    patch.object(Path, "read_text", return_value="offline"),
                    patch.object(workflow.urllib.request, "urlopen", side_effect=failure) as dispatch,
                    self.assertRaises(HTTPError) as caught,
                ):
                    workflow.kube("/status")
                self.assertIs(dispatch.call_args.kwargs["context"], tls.return_value)
                self.assertEqual(caught.exception.code, code)
                self.assertTrue(body.closed)


class RecoveryTest(unittest.TestCase):
    def setUp(self):
        self.api = StatusStore()
        self.receipt = {"taskId": "remote-task", "sessionId": "remote-session", "checks": [{"passed": True}],
                        "state": "TASK_STATE_COMPLETED",
                        "evidence": [{"outputContract": "artifact-and-missing-input"}], "result": "Review"}
        self.enterContext(patch.object(workflow, "catalog", return_value={}))
        self.enterContext(patch.object(workflow, "resolve_plan", return_value=PLAN))
        self.enterContext(patch.object(workflow, "kube", self.api))
        self.enterContext(patch.object(workflow.time, "sleep"))
        self.log = self.enterContext(patch("builtins.print"))
        self.dispatch = self.enterContext(patch("run_substrate.run_task", side_effect=self.submit))

    def submit(self, spec, plan, namespace, execution_id):
        self.assertEqual(self.api.current["status"]["executionId"], execution_id)
        self.assertEqual(self.api.current["status"]["phase"], "Running")
        return {**self.receipt, "executionId": execution_id}

    def step(self):
        workflow.reconcile(deepcopy(self.api.current))
        self.assertNotIn(SECRET, repr(self.log.mock_calls))
        self.assertNotIn(SECRET, json.dumps(self.api.current))
        return self.api.current["status"]

    def assert_unknown(self, status):
        self.assertEqual(status["phase"], "Failed")
        self.assertEqual(status["effectStatus"], "unknown")
        self.assertEqual(status["executionId"], self.api.writes[0]["status"]["executionId"])
        self.assertEqual((status["confirmedBy"], status["startedBy"]), ("owner", "owner"))
        self.assertNotIn("run", status)
        self.assertNotIn("finishedAt", status)

    def test_lost_claim_response_never_authorizes_dispatch(self):
        self.api.after[1] = TimeoutError(SECRET)
        claimed = self.step()
        self.assertEqual(claimed["phase"], "Running")
        self.assertEqual(claimed["effectStatus"], "unknown")
        self.assertEqual(len(self.api.writes), 1)
        self.assert_unknown(self.step())
        self.dispatch.assert_not_called()

    def test_concurrent_running_snapshot_preserves_the_live_receipt(self):
        entered, resume = threading.Event(), threading.Event()

        def dispatch(*args):
            entered.set()
            self.assertTrue(resume.wait(5))
            return self.submit(*args)

        self.dispatch.side_effect = dispatch
        planned = deepcopy(self.api.current)
        with ThreadPoolExecutor(max_workers=1) as pool:
            owner = pool.submit(self.step)
            try:
                self.assertTrue(entered.wait(5))
                running = deepcopy(self.api.current["status"])
                self.assertEqual(running["phase"], "Running")
                self.api.bump()  # An unrelated metadata update does not change the live execution.
                self.assertEqual(self.step(), running)
                workflow.reconcile(planned)
                self.assertEqual(len(self.api.writes), 1)
            finally:
                resume.set()
            result = owner.result(timeout=5)
        self.assertEqual(result["phase"], "Succeeded")
        self.assertEqual(result["effectStatus"], "receipt-recorded")
        self.assertEqual(result["run"]["executionId"], running["executionId"])
        self.dispatch.assert_called_once()

    def test_claim_is_live_before_acknowledgement_and_through_receipt_retry(self):
        # Simulate a concurrent observer after the claim becomes visible and
        # again when the worker rereads Running to retry the receipt write.
        self.api.after[1] = lambda saved: workflow.reconcile(deepcopy(saved))
        self.api.before[2] = error(409)
        self.api.on_read[1] = lambda fresh: workflow.reconcile(deepcopy(fresh))
        result = self.step()
        self.assertEqual(result["phase"], "Succeeded")
        self.assertEqual([write["status"]["phase"] for write in self.api.writes],
                         ["Running", "Succeeded", "Succeeded"])
        self.dispatch.assert_called_once()

    def test_live_reservation_only_protects_the_same_uid_and_execution(self):
        def observe(saved):
            for section, field in (("metadata", "uid"), ("status", "executionId")):
                other = StatusStore()
                other.current = deepcopy(saved)
                other.current[section][field] = "other"
                with patch.object(workflow, "kube", other):
                    workflow.reconcile(deepcopy(other.current))
                self.assertEqual(other.current["status"]["phase"], "Failed")
                self.assertEqual(other.current["status"]["effectStatus"], "unknown")

        self.api.after[1] = observe
        self.assertEqual(self.step()["phase"], "Succeeded")
        self.dispatch.assert_called_once()

    def test_unrelated_or_unacknowledged_claim_cannot_start_a_run(self):
        for change in (lambda t: t["metadata"].update(uid="other"),
                       lambda t: t["metadata"].update(generation=4),
                       lambda t: t["status"].update(executionId="other"),
                       lambda t: t["status"]["plan"].update(fingerprint="other")):
            with self.subTest(change=change):
                self.api.current = task()
                self.api.after[len(self.api.writes) + 1] = change
                self.step()
        self.dispatch.assert_not_called()

    def test_controller_crash_after_submission_preserves_claim_and_never_replays(self):
        self.dispatch.side_effect = SystemExit()
        with self.assertRaises(SystemExit):
            self.step()
        self.assertEqual(self.api.current["status"]["phase"], "Running")
        self.assert_unknown(self.step())
        for action in ("run", "plan", "elicit"):
            self.api.current["spec"]["action"] = action
            self.assert_unknown(self.step())
        self.assertEqual(len(self.api.writes), 2)
        self.dispatch.assert_called_once()

    def test_lost_executor_response_records_uncertainty_without_error_contents(self):
        self.dispatch.side_effect = URLError(SECRET)
        self.assert_unknown(self.step())
        self.assert_unknown(self.step())
        self.dispatch.assert_called_once()

    def test_lost_success_response_is_confirmed_by_read_without_another_write(self):
        self.api.after[2] = http.client.IncompleteRead(b"partial")
        result = self.step()
        self.assertEqual(result["phase"], "Succeeded")
        self.assertEqual(result["effectStatus"], "receipt-recorded")
        self.assertEqual(result["run"], {**self.receipt, "executionId": result["executionId"]})
        self.assertEqual((len(self.api.writes), self.api.reads), (2, 1))
        self.dispatch.assert_called_once()

    def test_transient_write_and_read_failures_retry_only_the_receipt(self):
        self.api.before[2] = error(503)
        self.api.on_read[1] = TimeoutError(SECRET)
        result = self.step()
        self.assertEqual(result["phase"], "Succeeded")
        self.assertEqual((len(self.api.writes), self.api.reads), (3, 2))
        self.assertEqual(self.api.writes[1], self.api.writes[2])
        self.assertEqual(result["run"]["sessionId"], "remote-session")
        self.dispatch.assert_called_once()

    def test_retry_limit_leaves_the_persisted_claim_intact(self):
        self.api.before[2] = error(429)
        self.api.on_read.update({i: URLError(SECRET) for i in range(1, 4)})
        running = self.step()
        self.assertEqual((len(self.api.writes), self.api.reads), (2, 3))
        self.assertEqual(running, self.api.writes[0]["status"])
        self.assert_unknown(self.step())
        self.dispatch.assert_called_once()

    def test_metadata_only_conflict_preserves_new_annotation_and_original_receipt(self):
        def annotate(current):
            current["metadata"]["annotations"] = {"review": "note"}
            self.api.bump()

        self.api.before[2] = annotate
        result = self.step()
        self.assertEqual(result["phase"], "Succeeded")
        self.assertEqual(self.api.current["metadata"]["annotations"], {"review": "note"})
        self.assertEqual(self.api.writes[1]["status"], self.api.writes[2]["status"])
        self.assertNotEqual(self.api.writes[1]["metadata"], self.api.writes[2]["metadata"])
        self.dispatch.assert_called_once()

    def test_conflict_stops_at_deletion_recreation_or_a_different_revision(self):
        for field, change in (
            ("metadata", {"deletionTimestamp": "now"}), ("metadata", {"uid": "replacement"}),
            ("metadata", {"namespace": "other"}), ("metadata", {"generation": 4}),
            ("spec", {"requestedBy": "another-owner"}), ("status", {"executionId": "other"}),
            ("status", {"plan": {**PLAN, "fingerprint": "changed"}}),
            ("status", {"phase": "Succeeded", "run": {"taskId": "winning-receipt"}}),
            ("status", {"phase": "Failed", "effectStatus": "unknown"}),
        ):
            with self.subTest(field=field, change=change):
                self.api.current = task()
                self.dispatch.reset_mock()
                final = len(self.api.writes) + 2

                def change_record(current):
                    current[field].update(change)
                    self.api.bump()

                self.api.before[final] = change_record
                self.step()
                self.assertEqual(len(self.api.writes), final)
                self.assertEqual({k: self.api.current[field][k] for k in change}, change)
                self.dispatch.assert_called_once()

    def test_deleted_record_cannot_be_recreated_by_finalization(self):
        self.api.before[2] = error(409)
        self.api.on_read[1] = error(404)
        self.step()
        self.assertEqual((len(self.api.writes), self.api.reads), (2, 1))
        self.dispatch.assert_called_once()

    def test_stale_planned_snapshot_cannot_repeat_an_already_recorded_effect(self):
        stale = deepcopy(self.api.current)
        result = deepcopy(self.step())
        workflow.reconcile(stale)
        self.assertEqual(self.api.current["status"], result)
        self.dispatch.assert_called_once()

    def test_partial_results_keep_the_receipt_but_never_pass(self):
        self.receipt["checks"].append({"passed": False})
        result = self.step()
        self.assertEqual(result["phase"], "Failed")
        self.assertEqual(result["effectStatus"], "receipt-recorded")
        self.assertEqual(result["run"]["checks"], self.receipt["checks"])
        self.assertEqual(result["run"]["executionId"], result["executionId"])

    def test_foreign_receipt_cannot_be_attached(self):
        self.dispatch.side_effect = None
        self.dispatch.return_value = {**self.receipt, "executionId": "another-task"}
        self.assert_unknown(self.step())

    def test_missing_execution_id_is_never_supplied_by_the_controller(self):
        self.dispatch.side_effect = None
        self.dispatch.return_value = self.receipt
        self.assert_unknown(self.step())

    def test_nonterminal_result_with_passing_checks_stays_failed(self):
        self.receipt["state"] = "TASK_STATE_INPUT_REQUIRED"
        status = self.step()
        self.assertEqual(status["phase"], "Failed")
        self.assertEqual(status["run"]["state"], "TASK_STATE_INPUT_REQUIRED")


if __name__ == "__main__":
    unittest.main()
