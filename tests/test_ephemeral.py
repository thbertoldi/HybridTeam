"""Exercise the local trial boundary against a synthetic API. Never connect to a cluster."""

from contextlib import redirect_stderr, redirect_stdout
from copy import deepcopy
from io import StringIO
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import ephemeral as pilot
import ephemeral_kube as kube
import ephemeral_smoke as smoke


def config():
    return {"current-context": kube.CONTEXT,
            "contexts": [{"name": kube.CONTEXT, "context": {"cluster": kube.CONTEXT, "user": kube.CONTEXT}}],
            "clusters": [{"name": kube.CONTEXT, "cluster": {"server": "https://127.0.0.1:1234",
                                                          "certificate-authority-data": "DATA+OMITTED"}}],
            "users": [{"name": kube.CONTEXT, "user": {"client-certificate-data": "DATA+OMITTED",
                                                     "client-key-data": "DATA+OMITTED"}}]}


class LocalBoundaryTest(unittest.TestCase):
    def test_offline_default_and_exact_opt_in(self):
        args = ["--task", "task-1", "--owner", "team"]
        with patch("ephemeral.LocalKind") as client, patch("ephemeral.subprocess.check_output", return_value="a" * 40):
            names = set()
            for mode in ([], ["--dry-run"]):
                with redirect_stdout(StringIO()) as output:
                    self.assertEqual(pilot.main(args + mode), 0)
                plan = json.loads(output.getvalue())
                self.assertEqual(plan["mode"], "plan")
                meta = plan["namespace"]["metadata"]
                self.assertRegex(meta["name"], "^ht-trial-[0-9a-f]{32}$")
                self.assertEqual(meta["labels"]["pod-security.kubernetes.io/enforce"], "restricted")
                self.assertEqual(plan["job"]["metadata"]["namespace"], meta["name"])
                names.add(meta["name"])
            self.assertEqual(len(names), 2)
            for extra in (["--r"], ["--namespace", "existing"], ["--context", "other"],
                          ["--image", "example"], ["--owner", "../other"], ["--run", "--dry-run"]):
                with self.subTest(extra=extra), redirect_stderr(StringIO()), self.assertRaises(SystemExit):
                    pilot.main(args + extra)
            client.assert_not_called()

    def test_refuse_ambiguous_credentials_or_nonlocal_targets(self):
        self.assertEqual(kube.local_server(config()), "https://127.0.0.1:1234")
        for endpoint in ("http://127.0.0.1:443", "https://localhost:443", "https://127.0.0.1:443/path",
                         "https://127.0.0.1:1234@other", "https://example.org:443", "https://127.0.0.1:65536"):
            view = config()
            view["clusters"][0]["cluster"]["server"] = endpoint
            with self.subTest(endpoint=endpoint), self.assertRaises(kube.TrialError):
                kube.local_server(view)
        for target, key, value in (("root", "current-context", "other"), ("cluster", "proxy-url", "http://proxy"),
                                   ("cluster", "insecure-skip-tls-verify", True), ("user", "exec", {}),
                                   ("context", "cluster", "other")):
            view = config()
            section = view if target == "root" else view[target + "s"][0][target]
            section[key] = value
            with self.subTest(key=key), self.assertRaises(kube.TrialError):
                kube.local_server(view)

    def test_node_and_cache_are_required_before_any_create(self):
        ready = {"metadata": {"name": kube.NODE, "labels": {"kubernetes.io/hostname": kube.NODE}},
                 "spec": {}, "status": {"conditions": [{"type": "Ready", "status": "True"}],
                                        "images": [{"names": [smoke.IMAGE]}]}}
        for fault in ("empty", "multiple", "name", "unready", "digest"):
            node = deepcopy(ready)
            nodes = [node]
            if fault == "empty":
                nodes = []
            elif fault == "multiple":
                nodes.append(ready)
            elif fault == "name":
                node["metadata"]["name"] = "another"
            elif fault == "unready":
                node["status"]["conditions"][0]["status"] = "False"
            else:
                node["status"]["images"][0]["names"] = ["python:3.12-alpine"]
            api = kube.LocalKind("fixture")
            with self.subTest(fault=fault), patch.object(api, "_stamp"), patch.object(
                    api, "_command", return_value=json.dumps(config())), patch.object(
                    api, "request", return_value={"items": nodes}) as request:
                with self.assertRaises(kube.TrialError):
                    api.connect(smoke.IMAGE)
                request.assert_called_once_with("/api/v1/nodes")

    def test_transport_pins_target_redacts_errors_and_sends_delete_body(self):
        api = kube.LocalKind("fixture")
        api.server = kube.local_server(config())
        api.config_stat = 1
        body = {"kind": "DeleteOptions", "preconditions": {"uid": "original", "resourceVersion": "5"}}
        path = "/api/v1/namespaces/ht-trial-" + "a" * 32
        with patch.object(api, "_stamp", return_value=1) as stamp, patch("ephemeral_kube.subprocess.run") as call:
            call.return_value = subprocess.CompletedProcess([], 0, '{}', '')
            for target, data in ((path, None), (path, {"preconditions": {"uid": "original"}}),
                                 ("/api/v1/namespaces/default", body)):
                with self.assertRaises(kube.TrialError):
                    api.request(target, "delete", data)
            call.assert_not_called()
            api.request(path, "delete", body)
            cmd = call.call_args.args[0]
            self.assertIn(str(kube.CONFIG), cmd)
            self.assertIn(kube.CONTEXT, cmd)
            self.assertIn(api.server, cmd)
            self.assertEqual(cmd[-4:], ["delete", "--raw=" + path, "-f", "-"])
            self.assertEqual(json.loads(call.call_args.kwargs["input"]), body)
            call.return_value = subprocess.CompletedProcess([], 1, '', '(Conflict) private detail')
            with self.assertRaises(kube.TrialError) as error:
                api.request("/api/v1/nodes")
            self.assertNotIn("private detail", str(error.exception))
            stamp.return_value = 2
            with self.assertRaisesRegex(kube.TrialError, "changed"):
                api.request("/api/v1/nodes")
            self.assertEqual(call.call_count, 2)

    def test_restricted_job_has_one_fixed_container(self):
        job = pilot.Trial("task", "team", "a" * 40).plan()["job"]["spec"]
        self.assertEqual((job["completions"], job["parallelism"], job["backoffLimit"]), (1, 1, 0))
        self.assertLessEqual(job["activeDeadlineSeconds"], 60)
        self.assertLessEqual(job["ttlSecondsAfterFinished"], 300)
        pod = job["template"]["spec"]
        self.assertFalse(pod["automountServiceAccountToken"])
        self.assertFalse(pod["enableServiceLinks"])
        self.assertEqual(pod["restartPolicy"], "Never")
        self.assertTrue(pod["securityContext"]["runAsNonRoot"])
        self.assertEqual(pod["securityContext"]["seccompProfile"]["type"], "RuntimeDefault")
        self.assertTrue({"volumes", "hostNetwork", "hostPID", "initContainers"}.isdisjoint(pod))
        container, = pod["containers"]
        self.assertRegex(container["image"], "^docker.io/library/python@sha256:[0-9a-f]{64}$")
        self.assertEqual(container["imagePullPolicy"], "Never")
        self.assertEqual(container["resources"]["limits"],
                         {"cpu": "100m", "memory": "48Mi", "ephemeral-storage": "16Mi"})
        self.assertEqual(container["securityContext"], {"capabilities": {"drop": ["ALL"]},
                         "allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True})

    def test_inventory_rejects_discovery_gaps_and_other_resources(self):
        api = kube.LocalKind("fixture")
        kinds = "pods jobs.batch configmaps serviceaccounts secrets deployments.apps"
        defaults = "configmap/kube-root-ca.crt\nserviceaccount/default"
        with patch.object(api, "_command", side_effect=[kinds, defaults]):
            api.check_inventory("ht-trial-test")
        for responses in (["pods"], [kinds, defaults + "\ndeployment.apps/other"]):
            with patch.object(api, "_command", side_effect=responses), self.assertRaises(kube.TrialError):
                api.check_inventory("ht-trial-test")


class FakeCluster:
    def __init__(self, trial):
        self.trial = trial
        self.namespace = self.job = self.pod = None
        self.writes = []
        self.fault = None
        self.cancelled = False

    def connect(self, image):
        return {"imageCached": True}

    def check_inventory(self, namespace):
        if self.fault == "foreign" and self.job:
            raise kube.TrialError("Foreign resource")

    @staticmethod
    def listed(kind, obj):
        items = [] if obj is None else [{k: v for k, v in deepcopy(obj).items() if k != "kind"}]
        return {"kind": kind + "List", "items": items}

    def request(self, path, method="get", body=None):
        if method == "get":
            if path == pilot.NAMESPACES + "?fieldSelector=metadata.name%3D" + self.trial.name:
                return self.listed("Namespace", self.namespace)
            if path == pilot.jobs_path(self.trial):
                return self.listed("Job", self.job)
            if path == pilot.NAMESPACES + "/" + self.trial.name + "/pods":
                return self.listed("Pod", self.pod)
        self.writes.append((method, path, body))
        if method == "create" and path == pilot.NAMESPACES:
            self.namespace = deepcopy(body)
            self.namespace["metadata"].update(uid="ns-id", resourceVersion="1")
            if self.fault == "lost-create":
                raise TimeoutError()
            self.cancelled = self.fault == "cancel-setup"
            return deepcopy(self.namespace)
        if method == "create" and path == pilot.jobs_path(self.trial):
            if self.fault == "job-create":
                raise kube.TrialError("Job rejected")
            self.job = deepcopy(body)
            self.job["metadata"]["uid"] = "job-id"
            condition = "Failed" if self.fault == "failed" else "Complete"
            self.job["status"] = {"conditions": [{"type": condition, "status": "True"}], "succeeded": 1,
                                  "startTime": "start", "completionTime": "end"}
            self.pod = deepcopy(self.job["spec"]["template"])
            self.pod["metadata"].update(uid="pod-id", namespace=self.trial.name, ownerReferences=[
                {"kind": "Job", "name": smoke.NAME, "uid": "job-id", "controller": True}])
            self.pod["spec"]["nodeName"] = kube.NODE
            self.pod["status"] = {"containerStatuses": [{"name": smoke.NAME, "imageID": smoke.IMAGE,
                                  "state": {"terminated": {"exitCode": 0}}}]}
            self.namespace["metadata"]["resourceVersion"] = "2"
            response = deepcopy(self.job)
            self.cancelled = self.fault == "cancel-test"
            if self.fault == "namespace-uid":
                self.namespace["metadata"]["uid"] = "new-id"
            if self.fault == "label":
                self.namespace["metadata"]["labels"].clear()
            if self.fault == "owner":
                self.namespace["metadata"]["annotations"][pilot.LABEL + "owner"] = "other"
            if self.fault == "job-uid":
                self.job["metadata"]["uid"] = "other"
            if self.fault == "pod-uid":
                self.pod["metadata"]["ownerReferences"][0]["uid"] = "other"
            if self.fault == "exit":
                self.pod["status"]["containerStatuses"][0]["state"]["terminated"]["exitCode"] = 1
            if self.fault == "pending":
                self.job["status"] = {}
            return response
        if method == "delete" and path == pilot.NAMESPACES + "/" + self.trial.name:
            meta = self.namespace["metadata"]
            if self.fault == "race":
                meta["uid"] = "replacement"
            if body["preconditions"] != {k: meta[k] for k in ("uid", "resourceVersion")}:
                raise kube.TrialError("Conflict")
            if self.fault == "exit-before-delete":
                raise SystemExit("Process lost during cleanup")
            if self.fault == "lost-delete-pending":
                meta["deletionTimestamp"] = "2026-01-01T00:00:00Z"
            elif self.fault != "stuck":
                self.namespace = self.job = self.pod = None
            if self.fault in ("lost-delete", "lost-delete-pending"):
                raise TimeoutError()
            if self.fault == "exit-after-delete":
                raise SystemExit("Process lost during cleanup")
            return {}
        raise AssertionError("Unexpected API request")


class TrialLifecycleTest(unittest.TestCase):
    def run_cli(self, api, handlers, output):
        with patch("ephemeral.Trial", return_value=api.trial), patch("ephemeral.tempfile.TemporaryDirectory"), \
                patch("ephemeral.subprocess.check_output", return_value=api.trial.revision), \
                patch("ephemeral.signal.signal", side_effect=handlers.__setitem__), \
                patch("ephemeral.LocalKind", return_value=api), redirect_stdout(output):
            return pilot.main(["--task", "task", "--owner", "team", "--run"])

    def test_sigterm_during_namespace_creation_still_records_and_cleans_the_uid(self):
        trial = pilot.Trial("task", "team", "a" * 40)
        api = FakeCluster(trial)
        request = api.request
        handlers = {}

        def interrupt(path, method="get", body=None):
            response = request(path, method, body)
            if method == "create" and path == pilot.NAMESPACES:
                handlers[pilot.signal.SIGTERM]()
            return response

        output = StringIO()
        with patch.object(api, "request", side_effect=interrupt):
            code = self.run_cli(api, handlers, output)
        receipt = json.loads(output.getvalue().splitlines()[-1])
        self.assertEqual(code, 130)
        self.assertEqual(receipt["setup"]["state"], "cancelled")
        self.assertEqual(receipt["cleanup"]["preconditions"]["uid"], "ns-id")
        self.assertIsNone(api.namespace)

    def test_expired_lease_cannot_create_resources(self):
        trial = pilot.Trial("task", "team", "a" * 40)
        api = FakeCluster(trial)
        with patch("ephemeral.now", return_value=trial.expiry):
            receipt = pilot.execute(api, trial, lambda: False)
        self.assertEqual(receipt["setup"]["state"], "failed")
        self.assertEqual(api.writes, [])

    def simulate(self, fault):
        trial = pilot.Trial("task", "team", "a" * 40)
        api = FakeCluster(trial)
        api.fault = fault
        if fault == "existing":
            api.namespace = trial.namespace()
            api.namespace["metadata"]["uid"] = "existing"
        with patch("ephemeral.time.sleep"), patch("ephemeral.time.monotonic", side_effect=range(0, 1000, 20)):
            receipt = pilot.execute(api, trial, lambda: api.cancelled)
        return api, receipt

    def test_success_uses_create_only_and_a_conditional_delete_then_confirms_absence(self):
        api, receipt = self.simulate(None)
        self.assertEqual([w[0] for w in api.writes], ["create", "create", "delete"])
        self.assertEqual(receipt["setup"]["namespaceUID"], "ns-id")
        self.assertEqual(receipt["test"]["state"], "passed")
        self.assertEqual(receipt["test"]["exitCode"], 0)
        self.assertEqual(receipt["cleanup"]["state"], "absent")
        self.assertEqual(api.writes[-1][2]["preconditions"], {"uid": "ns-id", "resourceVersion": "2"})
        self.assertIsNone(api.namespace)

    def test_setup_failure_cancel_and_test_failure_clean_up(self):
        for fault, phase, state in (("job-create", "setup", "failed"), ("cancel-setup", "setup", "cancelled"),
                                    ("cancel-test", "test", "cancelled"), ("failed", "test", "failed"),
                                    ("exit", "test", "failed"), ("pending", "test", "failed")):
            with self.subTest(fault=fault):
                api, receipt = self.simulate(fault)
                self.assertEqual(receipt[phase]["state"], state)
                self.assertEqual(receipt["cleanup"]["state"], "absent")
                self.assertIsNone(api.namespace)
                if fault == "cancel-setup":
                    self.assertEqual(len(api.writes), 2)

    def test_no_adoption_no_unverified_cleanup(self):
        for fault in ("existing", "lost-create", "namespace-uid", "label", "owner", "job-uid", "pod-uid", "foreign"):
            with self.subTest(fault=fault):
                api, receipt = self.simulate(fault)
                self.assertIsNotNone(api.namespace)
                self.assertNotIn("delete", [w[0] for w in api.writes])
                if fault == "existing":
                    self.assertEqual(api.writes, [])
                    self.assertEqual(receipt["cleanup"]["state"], "not-created")
                else:
                    self.assertEqual(receipt["cleanup"]["state"], "unconfirmed")

    def test_delete_race_and_stuck_finalization_are_not_success(self):
        for fault in ("race", "stuck"):
            with self.subTest(fault=fault):
                api, receipt = self.simulate(fault)
                self.assertEqual(receipt["test"]["state"], "passed")
                self.assertEqual(receipt["cleanup"]["state"], "unconfirmed")
                self.assertEqual([w[0] for w in api.writes].count("delete"), 1)
                self.assertIsNotNone(api.namespace)

    def inspect_namespace(self, server, name):
        """Give a new read-only client the current server snapshot and only the recorded name."""
        self.assertEqual(name, server.trial.name)
        reader = Mock(spec_set=["request"])
        reader.request.return_value = FakeCluster.listed("Namespace", server.namespace)
        current = pilot.read_namespace(reader, SimpleNamespace(name=name))
        reader.request.assert_called_once_with(pilot.NAMESPACES + "?fieldSelector=metadata.name%3D" + name)
        self.assertEqual([w[0] for w in server.writes], ["create", "create", "delete"])
        self.assertEqual(server.writes[-1][2]["preconditions"], {"uid": "ns-id", "resourceVersion": "2"})
        return current

    def test_lost_delete_response_leaves_an_unconfirmed_receipt_even_if_absent_later(self):
        for fault in ("lost-delete", "lost-delete-pending"):
            with self.subTest(fault=fault):
                api = FakeCluster(pilot.Trial("task", "team", "a" * 40))
                api.fault = fault
                output = StringIO()
                self.assertEqual(self.run_cli(api, {}, output), 2)
                _, receipt = map(json.loads, output.getvalue().splitlines())
                self.assertEqual(receipt["test"]["state"], "passed")
                self.assertEqual(receipt["cleanup"], {"state": "unconfirmed", "reason": "TimeoutError"})
                current = self.inspect_namespace(api, receipt["namespace"])
                if fault == "lost-delete":
                    self.assertIsNone(current)
                else:
                    api.trial.verify(current, "Namespace", receipt["setup"]["namespaceUID"])
                    self.assertIn("deletionTimestamp", current["metadata"])

    def test_incomplete_follow_up_read_cannot_confirm_absence(self):
        api, receipt = self.simulate("lost-delete")
        reader = Mock(spec_set=["request"])
        reader.request.return_value = {"kind": "NamespaceList", "items": [], "metadata": {"continue": "next"}}
        with self.assertRaisesRegex(kube.TrialError, "full Namespace inventory"):
            pilot.read_namespace(reader, SimpleNamespace(name=receipt["namespace"]))
        reader.request.assert_called_once_with(pilot.NAMESPACES + "?fieldSelector=metadata.name%3D" + api.trial.name)

    def test_same_name_and_trial_labels_cannot_authorize_a_replacement_after_lost_response(self):
        api, receipt = self.simulate("lost-delete")
        self.assertIsNone(api.namespace)
        api.namespace = api.trial.namespace()
        api.namespace["metadata"].update(uid="replacement", resourceVersion="3")
        current = self.inspect_namespace(api, receipt["namespace"])
        with self.assertRaisesRegex(kube.TrialError, "Unverified Namespace"):
            api.trial.verify(current, "Namespace", receipt["setup"]["namespaceUID"])
        self.assertEqual(api.namespace["metadata"]["uid"], "replacement")

    def test_process_loss_during_delete_leaves_only_the_plan_without_a_creation_uid(self):
        for fault in ("exit-before-delete", "exit-after-delete"):
            with self.subTest(fault=fault):
                api = FakeCluster(pilot.Trial("task", "team", "a" * 40))
                api.fault = fault
                output = StringIO()
                with self.assertRaisesRegex(SystemExit, "Process lost during cleanup"):
                    self.run_cli(api, {}, output)
                plan, = output.getvalue().splitlines()
                meta = json.loads(plan)["namespace"]["metadata"]
                self.assertNotIn("uid", meta)
                current = self.inspect_namespace(api, meta["name"])
                if fault == "exit-after-delete":
                    self.assertIsNone(current)
                else:
                    self.assertEqual(current["metadata"]["uid"], "ns-id")
                    with self.assertRaisesRegex(kube.TrialError, "Unverified Namespace"):
                        api.trial.verify(current, "Namespace", meta.get("uid"))
