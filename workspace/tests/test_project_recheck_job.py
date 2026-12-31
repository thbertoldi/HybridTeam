"""Exercise a project recheck through the Job lifecycle with an in-memory API."""

import base64
import io
import json
import sys
import unittest
import zipfile
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
from hybridteam_workspace.evidence import fingerprint
from lab.followup_cluster import IMAGE, POLICY, Api, Cluster, ClusterError

from lab import project_recheck_job as recheck

MODULE = "workspace/hybridteam_workspace/counts.py"
HELPER = "workspace/hybridteam_workspace/helper.py"
FILES = {MODULE: "from .helper import value\ncount = value\n", HELPER: "value = 42\n"}
TEST = """import unittest
from hybridteam_workspace import counts

class Counts(unittest.TestCase):
    def test_c1_count(self):
        self.assertEqual(counts.count, 42)

    def test_c2_zero(self):
        self.assertEqual(counts.count, 0)
"""
GROUPS = ["C2", "C1", None]


class ProjectRecheck(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("No local runner")))
        self.cluster = Cluster("offline", "checks", "https://example.invalid", Path("/unused/ca"),
                               Path("/unused/token"), "policy", "a" * 64, "", 30, (HELPER,))
        self.api = Api(self.cluster, None)
        self.connect = self.enterContext(patch.object(Cluster, "connect", return_value=nullcontext(self.api)))
        self.api.request = self.request
        self.request_id = str(uuid4())
        self.name = "cth-check-" + self.request_id.replace("-", "") + "-a"
        self.prepared = recheck.prepare(self.cluster, FILES, TEST, GROUPS)
        self.events, self.reports, self.secrets = [], [], []
        self.output = fingerprint(GROUPS) + ":010\n"
        self.revoke = self.failure = None

    def verify(self):
        self.events.append("verify")
        if self.revoke and self.revoke in self.events:
            raise ClusterError("permission")

    def request(self, method, path, body=None, *, params=None, allow_missing=False, deny_probe=None, log=False):
        if path == self.api.policies:
            self.events.append("isolation")
            return {"kind": "NetworkPolicyList", "items": [{
                "metadata": {"name": POLICY, "namespace": "checks", "uid": "policy"},
                "spec": {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]},
            }]}
        if deny_probe:
            self.assertEqual(params, {"dryRun": "All"})
            self.assertNotIn("data", body)
            return None
        if method == "POST" and path == self.api.jobs:
            created = deepcopy(body)
            created["metadata"]["uid"] = "job-id"
            self.assertEqual(created["metadata"]["name"], self.name)
            if params == {"dryRun": "All"}:
                self.events.append("admission")
                return created
            self.events.append("submit")
            self.job = created
            return created
        if path == self.api.jobs + "/" + self.name:
            if method == "DELETE":
                self.assertEqual(body["preconditions"], {"uid": "job-id"})
                self.events.append("delete")
                return {}
            if allow_missing:
                return None
            return {**self.job, "status": {"conditions": [{"type": "Complete", "status": "True"}], "succeeded": 1}}
        if method == "POST" and path == self.api.core + "/secrets":
            self.events.append("secret")
            if self.failure == "secret":
                raise ClusterError("permission")
            self.assertTrue(body["immutable"])
            self.secrets.extend(body["data"].values())
            return body
        if method == "POST" and path == self.api.core + "/serviceaccounts":
            self.events.append("identity")
            self.assertFalse(body["automountServiceAccountToken"])
            return body
        pods = self.api.core + "/pods"
        pod = self.name + "-abcde"
        if path == pods:
            self.assertEqual(params, {"labelSelector": "batch.kubernetes.io/controller-uid=job-id"})
            item = {
                "metadata": {"name": pod, "namespace": "checks", "uid": "pod-id",
                             "labels": self.job["metadata"]["labels"], "ownerReferences": [
                                 {"name": self.name, "kind": "Job", "uid": "job-id", "controller": True}]},
                "spec": self.job["spec"]["template"]["spec"],
                "status": {"phase": "Succeeded", "containerStatuses": [{
                    "name": "check", "imageID": IMAGE, "restartCount": 0,
                    "state": {"terminated": {"exitCode": 0, "startedAt": "start", "finishedAt": "end"}},
                }]},
            }
            removed = "delete" in self.events and self.failure != "cleanup"
            return {"kind": "PodList", "metadata": {}, "items": [] if removed else [item]}
        if path == pods + "/" + pod + "/log":
            self.assertTrue(log)
            self.assertEqual(params, {"container": "check", "limitBytes": 67 + len(GROUPS)})
            self.events.append("log")
            return self.output
        if path == pods + "/" + pod:
            self.events.append("collected")
            return {"metadata": {"uid": "replacement" if self.failure == "pod" else "pod-id"}}
        self.fail(f"Unexpected request {method} {path}")

    def dispatch(self):
        return recheck.run(self.cluster, self.request_id, self.prepared, self.verify, self.reports.append)

    def test_one_job_bound_to_the_original_inputs_and_ordered_results(self):
        files, groups = FILES.copy(), GROUPS.copy()
        self.prepared = recheck.prepare(self.cluster, files, TEST, groups)
        files.clear()
        groups.reverse()
        self.connect.assert_not_called()
        self.assertEqual(self.dispatch(), [False, True, False])
        self.connect.assert_called_once()
        self.assertEqual(self.events, ["verify", "isolation", "admission", "verify", "submit", "verify",
                                       "secret", "identity", "log", "collected", "verify", "isolation", "delete"])
        raw = b"".join(base64.b64decode(part, validate=True) for part in self.secrets)
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for name, code in FILES.items():
                self.assertEqual(archive.read(name.removeprefix("workspace/")).decode(), code)
            self.assertEqual(archive.read("check.py").decode(), TEST)
            self.assertEqual(json.loads(archive.read("groups.json")), GROUPS)
        self.assertNotIn("value = 42", json.dumps(self.job))
        self.assertNotIn("test_c1_count", json.dumps(self.reports))
        identity = {"name": self.name, "version": "main"}
        owned = {**identity, "uid": "job-id"}
        self.assertEqual(self.reports, [identity, owned, {
            **owned, "pod": self.name + "-abcde", "podUID": "pod-id", "serviceAccount": self.name,
            "imageID": IMAGE, "started": "start", "finished": "end", "cleaned": True,
        }])

    def test_invalid_request_coverage_or_retargeting_cannot_connect(self):
        for groups in ([], [None], ["C1"], ["C1", "C1", None], [None, "C1", None], ["Other", None]):
            with self.subTest(groups=groups), self.assertRaises((ValueError, ClusterError)):
                recheck.prepare(self.cluster, FILES, TEST, groups)
        for request_id in ("not-a-uuid", "00000000-0000-0000-0000-000000000000"):
            with self.subTest(request=request_id), self.assertRaisesRegex(ClusterError, "request"):
                recheck.run(self.cluster, request_id, self.prepared, self.verify, self.reports.append)
        for cluster in (replace(self.cluster, namespace="other"), replace(self.cluster, allowed_dependencies=())):
            with self.assertRaisesRegex(ClusterError, "destination"):
                recheck.run(cluster, self.request_id, self.prepared, self.verify, self.reports.append)
        self.connect.assert_not_called()
        self.assertEqual(self.reports, [])

    def test_revocation_before_submission_prevents_creating_any_resources(self):
        self.revoke = "admission"
        with self.assertRaisesRegex(ClusterError, "permission"):
            self.dispatch()
        self.assertNotIn("submit", self.events)
        self.assertEqual(self.reports, [])

    def test_missing_checkpoint_or_revoked_access_prevents_even_an_admission_probe(self):
        with self.assertRaisesRegex(ClusterError, "authorization"):
            recheck.run(self.cluster, self.request_id, self.prepared, self.verify, None)
        self.revoke = "verify"
        with self.assertRaisesRegex(ClusterError, "permission"):
            self.dispatch()
        self.connect.assert_not_called()
        self.assertEqual(self.reports, [])

    def test_failed_uid_checkpoint_still_cleans_without_sending_inputs(self):
        def checkpoint(record):
            if "uid" in record and "cleaned" not in record:
                raise RuntimeError("checkpoint")
            self.reports.append(record)

        with self.assertRaisesRegex(RuntimeError, "checkpoint"):
            recheck.run(self.cluster, self.request_id, self.prepared, self.verify, checkpoint)
        self.assertNotIn("secret", self.events)
        self.assertEqual(self.events.count("delete"), 1)
        self.assertIs(self.reports[-1]["cleaned"], True)

    def test_revocation_after_submission_cleans_before_sending_any_files(self):
        self.revoke = "submit"
        with self.assertRaisesRegex(ClusterError, "permission"):
            self.dispatch()
        self.assertNotIn("secret", self.events)
        self.assertEqual(self.events.count("delete"), 1)
        self.assertIs(self.reports[-1]["cleaned"], True)

    def test_revocation_after_collection_discards_results_and_cleans(self):
        self.revoke = "collected"
        with self.assertRaisesRegex(ClusterError, "permission"):
            self.dispatch()
        self.assertEqual(self.reports[-1]["podUID"], "pod-id")
        self.assertIs(self.reports[-1]["cleaned"], True)
        self.assertEqual(self.events.count("delete"), 1)

    def test_replaced_pod_or_denied_provisioning_cleans_without_retry(self):
        for problem, reason in (("pod", "pod"), ("secret", "permission")):
            with self.subTest(problem=problem):
                self.events.clear()
                self.failure = problem
                with self.assertRaisesRegex(ClusterError, reason):
                    self.dispatch()
                self.assertEqual(self.events.count("submit"), 1)
                self.assertEqual(self.events.count("delete"), 1)
                self.assertIs(self.reports[-1]["cleaned"], True)

    def test_unbound_report_is_discarded_even_with_the_correct_number_of_results(self):
        self.output = fingerprint(["C1", "C2", None]) + ":111\n"
        with self.assertRaises(ValueError):
            self.dispatch()
        self.assertIs(self.reports[-1]["cleaned"], True)
        self.assertNotIn(self.output, json.dumps(self.reports))

    def test_remaining_pod_prevents_success_despite_passing_results(self):
        self.output = fingerprint(GROUPS) + ":111\n"
        self.failure = "cleanup"
        with self.assertRaisesRegex(ClusterError, "cleanup"):
            self.dispatch()
        self.assertIs(self.reports[-1]["cleaned"], False)
        self.assertEqual(self.events.count("delete"), 1)
