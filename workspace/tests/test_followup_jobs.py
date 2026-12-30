"""Check the Kubernetes transport with synthetic API responses. No ambient credentials or live cluster."""

import json
import os
import sys
import tempfile
import unittest
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

import httpx
import yaml
from lab.followup_cluster import IMAGE, POLICY, SETTING, Api, Cluster, ClusterError

from lab import followup_jobs as jobs

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import codex_followup

COMMAND = ["/usr/bin/python", "-I", "-B", "-S", "-c", "pass"]
TEST = """import unittest
class Example(unittest.TestCase):
    def test_count(self):
        self.assertTrue(True)
"""
PROJECT = "example/project"
UID = "9ae6f774-8498-49ea-9a73-39140382b658"
NAME = "cth-check-" + "1" * 32 + "-a"


class KubernetesRunner(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.ca, self.token = folder / "ca", folder / "token"
        self.ca.write_text("fixture")
        self.token.write_text("one")
        self.config = {
            "project": PROJECT, "namespace": "checks", "target": "cluster", "server": "https://cluster.test:6443",
            "caFile": str(self.ca), "tokenFile": str(self.token), "networkPolicyUID": UID,
        }
        self.path = folder / "destination.json"
        self.path.write_text(json.dumps(self.config))
        self.enterContext(patch.dict(os.environ, {SETTING: str(self.path)}))
        self.cluster = Cluster.configured(PROJECT)
        self.manifest = jobs.job(self.cluster, NAME, COMMAND, 1)
        self.created = deepcopy(self.manifest)
        self.created["metadata"]["uid"] = UID
        self.api = Api(self.cluster, None)
        self.policy = {"metadata": {"namespace": "checks", "name": POLICY, "uid": UID},
                       "spec": {"podSelector": {}, "policyTypes": ["Egress", "Ingress"]}}
        self.listing = {"kind": "NetworkPolicyList", "items": [self.policy]}
        self.inputs = codex_followup.Inputs((("workspace/hybridteam_workspace/count.py", "count = 1"),),
                                          (("workspace/hybridteam_workspace/count.py", "count = 2"),), ())

    def client(self, handler):
        self.api.client = self.enterContext(httpx.Client(
            base_url=self.cluster.server, transport=httpx.MockTransport(handler), trust_env=False))
        return self.api

    def test_destination_is_explicit_pinned_and_redacted(self):
        expected = jobs.environment(self.cluster, self.inputs)
        public = json.dumps(expected)
        for key in ("server", "tokenFile", "caFile", "networkPolicyUID"):
            self.assertNotIn(self.config[key], public)
        self.assertNotIn("count = ", public)
        for key, value in {"deadline": 60, "server": "https://another", "namespace": "other",
                           "runtime": "sandboxed", "policy_uid": "alternate", "ca_digest": "new"}.items():
            other = jobs.environment(replace(self.cluster, **{key: value}), self.inputs)
            self.assertNotEqual(expected["runnerSha256"], other["runnerSha256"])
            with self.assertRaises(ClusterError):
                jobs.observe(self.cluster, self.inputs, {"environment": other}, Mock())
        self.ca.write_text("new CA")
        with self.assertRaisesRegex(ClusterError, "identity"), self.cluster.connect():
            self.fail("The changed CA must not be trusted.")

    def test_admission_and_runner_use_the_python_image_scanned_by_the_distribution(self):
        root = Path(__file__).resolve().parents[2]
        values = yaml.safe_load((root / "charts/hybridteam-catalog/values.yaml").read_text())
        self.assertEqual(IMAGE, values["workflow"]["image"])
        self.assertIn(f"variables.container.image == '{IMAGE}'", (root / "deploy/followup/admission.yaml").read_text())

    def test_misconfiguration_never_selects_a_fallback(self):
        for delta in ({"project": "another"}, {"server": "http://plain"}, {"server": "https://a/b"},
                      {"server": "https://user:secret@host"}, {"namespace": "kube-system"},
                      {"namespace": "default"}, {"namespace": "../other"}, {"target": "bad target"},
                      {"deadlineSeconds": True}, {"runtimeClassName": "system/test"},
                      {"networkPolicyUID": ""}, {"tokenFile": "sibling"}, {"insecure": True},
                      {"allowedCheckDependencies": ["*.py"]}, {"allowedCheckDependencies": "../hidden.py"}):
            self.path.write_text(json.dumps({**self.config, **delta}))
            with self.subTest(delta=delta), self.assertRaises(ValueError):
                Cluster.configured(PROJECT)
        os.environ[SETTING] = ""
        with self.assertRaises(ValueError):
            Cluster.configured(PROJECT)
        del os.environ[SETTING]
        self.assertIsNone(Cluster.configured(PROJECT))

    def test_token_is_reread_and_a_redirect_or_api_error_is_not_followed_or_disclosed(self):
        calls = []

        def handler(request):
            calls.append(request.headers["Authorization"])
            self.assertEqual(request.url.host, "cluster.test")
            return httpx.Response(307 if len(calls) == 1 else 403, headers={"Location": "https://elsewhere.test"},
                                  json={"message": "private controller response"})

        api = self.client(handler)
        for token in ["one", "two"]:
            self.token.write_text(token)
            with self.assertRaises(ClusterError) as err:
                api.isolation()
            self.assertNotIn("private", str(err.exception))
        self.assertEqual(calls, ["Bearer one", "Bearer two"])

    def test_policy_absence_replacement_pagination_and_additional_rules_stop_before_submit(self):
        altered = deepcopy(self.policy)
        altered["metadata"]["uid"] = "other"
        for listing in ({"items": []}, {"items": [altered]}, {"metadata": {"continue": "next"}},
                        {"items": [self.policy, self.policy]}, {"items": [{**self.policy, "spec": {
                            **self.policy["spec"], "egress": [{}]}}]}):
            api = self.client(lambda req, fields=listing: httpx.Response(200, json={**self.listing, **fields}))
            with self.assertRaisesRegex(ClusterError, "isolation"):
                jobs.check_policy(api, self.manifest)

    def test_both_admission_sentinels_and_the_approved_template_are_required(self):
        def check(fail):
            def handler(request):
                if request.method == "GET":
                    return httpx.Response(200, json=self.listing)
                self.assertEqual(request.url.params["dryRun"], "All")
                obj = json.loads(request.content)
                if obj == self.manifest:
                    admitted = deepcopy(self.created)
                    if fail == "modified":
                        admitted["spec"]["template"]["spec"]["containers"][0]["args"] = ["other"]
                    return httpx.Response(201, json=admitted)
                if obj["kind"] == "Job":
                    self.assertEqual(obj["spec"]["template"]["spec"]["serviceAccountName"], "cth-check-dispatcher")
                    reason = "cth-check-workloads.hybridteam.local CTH_JOB_IDENTITY"
                else:
                    self.assertFalse(obj["immutable"])
                    self.assertNotIn("data", obj)
                    reason = "cth-check-inputs.hybridteam.local CTH_JOB_INPUT"
                return httpx.Response(201 if fail == obj["kind"] else 422,
                                      json={"reason": "other" if fail == "unrelated" else reason})
            jobs.check_policy(self.client(handler), self.manifest)

        for failure in ("Job", "Secret", "unrelated", "modified"):
            with self.subTest(failure=failure), self.assertRaises(ClusterError):
                check(failure)
        check(None)

    def test_input_and_service_account_belong_to_job_and_never_receive_a_token(self):
        def create(request):
            obj = json.loads(request.content)
            self.assertEqual(obj["metadata"]["ownerReferences"],
                             [{"apiVersion": "batch/v1", "kind": "Job", "name": NAME, "uid": UID}])
            self.assertEqual(obj["metadata"]["namespace"], "checks")
            if obj["kind"] == "ServiceAccount":
                self.assertFalse(obj["automountServiceAccountToken"])
                self.assertEqual(obj["metadata"]["name"], NAME)
            else:
                self.assertTrue(obj["immutable"])
                self.assertEqual(obj["type"], "Opaque")
                self.assertTrue(obj["metadata"]["name"].startswith(NAME + "-input-"))
            return httpx.Response(201, json=obj)

        api = self.client(create)
        jobs.provision(api, NAME, UID, {"part-000000": "a", "part-000001": "b"})

    def test_private_dependencies_are_local_until_explicitly_listed_for_this_project(self):
        path = self.inputs.candidate[0][0]
        inputs = codex_followup.Inputs(self.inputs.original, self.inputs.candidate, (path,))
        for allowed in ([], ["other/count.py"], [path]):
            self.path.write_text(json.dumps({**self.config, "allowedCheckDependencies": allowed}))
            cluster = Cluster.configured(PROJECT)
            if path in allowed:
                self.assertEqual(jobs.environment(cluster, inputs)["localOnly"], [path])
            else:
                with self.assertRaisesRegex(ClusterError, "dependencies"):
                    jobs.environment(cluster, inputs)

    def test_partial_failure_cleans_only_the_claimed_job_and_never_retries(self):
        calls = []

        def handler(request):
            calls.append((request.method, request.url.path))
            if request.method == "DELETE":
                self.assertEqual(json.loads(request.content)["preconditions"], {"uid": UID})
                return httpx.Response(202, json={})
            if request.method == "GET":
                if request.url.path.endswith("/pods"):
                    return httpx.Response(200, json={"kind": "PodList", "metadata": {}, "items": []})
                return httpx.Response(404)
            if request.url.path.endswith("/jobs"):
                obj = json.loads(request.content)
                obj["metadata"]["uid"] = UID
                return httpx.Response(201, json=obj)
            return httpx.Response(403, json={"message": "never report this"})

        api = self.client(handler)
        trace = []
        with patch.object(jobs, "check_policy"), self.assertRaisesRegex(ClusterError, "permission"):
            jobs.run_version(api, NAME, "original", self.inputs.original, TEST, ["Example.test_count"], Mock(),
                             trace.append)
        self.assertEqual(trace[-1], {"name": NAME, "version": "original", "uid": UID, "cleaned": True})
        self.assertEqual(calls[:3], [("POST", api.jobs), ("POST", api.core + "/secrets"),
                                     ("DELETE", api.jobs + "/" + NAME)])
        self.assertEqual(len(calls), 5)

    def test_admission_mutation_removes_the_new_job_before_sending_inputs(self):
        def handler(request):
            self.assertTrue(request.url.path.endswith("/jobs"))
            obj = json.loads(request.content)
            obj["metadata"]["uid"] = UID
            obj["spec"]["template"]["spec"]["hostPID"] = True
            return httpx.Response(201, json=obj)

        api = self.client(handler)
        trace = []
        with patch.object(jobs, "check_policy"), patch.object(jobs, "cleanup", return_value=False) as cleanup, \
                self.assertRaisesRegex(ClusterError, "workload"):
            jobs.run_version(api, NAME, "original", self.inputs.original, TEST, ["Example.test_count"], Mock(),
                             trace.append)
        cleanup.assert_called_once_with(api, NAME, UID)
        self.assertEqual(trace[-1], {"name": NAME, "version": "original", "uid": UID, "cleaned": False})

    def test_a_collision_cannot_adopt_or_remove_another_job(self):
        api = self.client(lambda _: httpx.Response(409, json={"kind": "Status"}))
        with patch.object(jobs, "check_policy"), patch.object(jobs, "cleanup") as cleanup, self.assertRaises(ClusterError):
            jobs.run_version(api, NAME, "original", self.inputs.original, TEST, ["Example.test_count"], Mock())
        cleanup.assert_not_called()

    def test_result_requires_one_matching_pod_unchanged_through_log_read(self):
        pod = {
            "metadata": {"uid": "pod", "namespace": "checks", "name": NAME + "-abc", "labels": {jobs.LABEL: NAME},
                         "ownerReferences": [{"kind": "Job", "name": NAME, "uid": UID, "controller": True}]},
            "spec": deepcopy(self.manifest["spec"]["template"]["spec"]),
            "status": {"phase": "Succeeded", "containerStatuses": [
                {"name": "check", "restartCount": 0, "imageID": IMAGE,
                 "state": {"terminated": {"exitCode": 0, "startedAt": "start", "finishedAt": "end"}}},
            ]},
        }
        names = ["Example.test_count"]
        response = codex_followup.digest(names) + ":3\n"

        def collect(items, current=None, output=response):
            def handler(request):
                if request.url.path.endswith("/pods"):
                    self.assertEqual(request.url.params["labelSelector"], "batch.kubernetes.io/controller-uid=" + UID)
                    return httpx.Response(200, json={"kind": "PodList", "metadata": {}, "items": items})
                if request.url.path.endswith("/log"):
                    return httpx.Response(200, text=output)
                return httpx.Response(200, json=current or pod)
            return jobs.result(self.client(handler), self.manifest, UID, "original", names)

        states, saved = collect([pod])
        self.assertEqual(states, [{"name": names[0], "state": "failed"}])
        self.assertEqual(saved["podUID"], "pod")
        for items in ([], [pod, pod], [{**pod, "metadata": {**pod["metadata"], "ownerReferences": []}}]):
            with self.assertRaises(ClusterError):
                collect(items)
        with self.assertRaises(ClusterError):
            collect([pod], {"metadata": {"uid": "different"}})
        with self.assertRaises(ValueError):
            collect([pod], output="not a result")
        for field, invalid in [("imageID", "other"), ("restartCount", 1)]:
            changed = deepcopy(pod)
            changed["status"]["containerStatuses"][0][field] = invalid
            with self.assertRaises(ClusterError):
                collect([changed])

    def test_authorized_code_uses_separate_identities_and_documents_only_use_the_delivery(self):
        document = codex_followup.Inputs(None, (("delivery_document.py", "ARTIFACT = 'x'"),), ())
        for inputs, versions in ((self.inputs, ["original", "candidate"]), (document, ["candidate"])):
            record = {"id": "request", "proposalDigest": UID, "proposal": {"test": TEST},
                      "environment": jobs.environment(self.cluster, inputs)}
            with patch.object(Cluster, "connect", return_value=nullcontext(self.api)), patch.object(
                    jobs, "run_version", return_value=([], {})) as run:
                jobs.observe(self.cluster, inputs, record, Mock())
            calls = [call.args for call in run.call_args_list]
            self.assertEqual([c[2] for c in calls], versions)
            self.assertEqual(len({c[1] for c in calls}), len(versions))
            for call in calls:
                self.assertEqual(call[3], getattr(inputs, call[2]))
                self.assertEqual(call[4], TEST)
