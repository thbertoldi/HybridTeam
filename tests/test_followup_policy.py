"""Offline RBAC and admission checks for the optional per-project follow-up runner."""

import sys
import unittest
from copy import deepcopy
from functools import cache
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import yaml

try:
    import celpy
except ModuleNotFoundError as exc:
    if exc.name != "celpy":
        raise
    celpy = None


ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy/followup"
DISPATCHER = "cth-check-dispatcher"
WORKLOADS = "cth-check-workloads.hybridteam.local"
INPUTS = "cth-check-inputs.hybridteam.local"
SELECTOR = {"followup.hybridteam.local/enforce": "v1"}
PSA = "pod-security.kubernetes.io/enforce"
RUNTIME = "followup.hybridteam.local/runtime"
NAMESPACE = yaml.safe_load((DEPLOY / "namespace.yaml").read_text())
AGENTS = DEPLOY.parent / "agents"
AGENT_LABELS = yaml.safe_load((AGENTS / "namespace.yaml").read_text())["metadata"]["labels"]
ADMISSION = list(yaml.safe_load_all((DEPLOY / "admission.yaml").read_text()))


class Installation(unittest.TestCase):
    def test_primary_channel_adds_only_namespaced_port_forward_permissions(self):
        self.assertEqual(AGENT_LABELS, {
            **NAMESPACE["metadata"]["labels"], "followup.hybridteam.local/maximum-seconds": "2400",
        })
        role, binding = yaml.safe_load_all((AGENTS / "channel.yaml").read_text())
        self.assertEqual((role["kind"], binding["kind"]), ("Role", "RoleBinding"))
        self.assertEqual(role["rules"], [
            {"apiGroups": [""], "resources": ["pods/portforward"], "verbs": ["get", "create"]},
        ])
        self.assertEqual(binding["roleRef"], {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role",
                                              "name": role["metadata"]["name"]})
        self.assertEqual(binding["subjects"], [{"kind": "ServiceAccount", "name": DISPATCHER}])
        for resource in (role, binding):
            self.assertNotIn("namespace", resource["metadata"])

    def test_namespace_is_opted_in_and_all_pods_are_isolated(self):
        self.assertEqual(NAMESPACE["kind"], "Namespace")
        self.assertEqual(NAMESPACE["metadata"]["labels"], {**SELECTOR, PSA: "restricted"})
        objects = list(yaml.safe_load_all((DEPLOY / "dispatcher.yaml").read_text()))
        self.assertCountEqual([o["kind"] for o in objects], ["NetworkPolicy", "ServiceAccount", "Role", "RoleBinding"])
        self.assertTrue(all("namespace" not in o["metadata"] for o in objects))
        policy = next(o for o in objects if o["kind"] == "NetworkPolicy")
        self.assertEqual(policy["metadata"]["name"], "cth-check-isolation")
        self.assertEqual(policy["spec"], {
            "podSelector": {}, "ingress": [], "egress": [], "policyTypes": ["Ingress", "Egress"],
        })

    def test_exact_dispatcher_grants(self):
        objects = {o["kind"]: o for o in yaml.safe_load_all((DEPLOY / "dispatcher.yaml").read_text())}
        for kind in ("ServiceAccount", "Role", "RoleBinding"):
            self.assertEqual(objects[kind]["metadata"]["name"], DISPATCHER)
        self.assertIs(objects["ServiceAccount"]["automountServiceAccountToken"], False)
        binding = objects["RoleBinding"]
        self.assertEqual(binding["roleRef"], {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": DISPATCHER})
        self.assertEqual(binding["subjects"], [{"kind": "ServiceAccount", "name": DISPATCHER}])
        self.assertCountEqual(objects["Role"]["rules"], [
            {"apiGroups": ["networking.k8s.io"], "resources": ["networkpolicies"],
             "resourceNames": ["cth-check-isolation"], "verbs": ["get"]},
            {"apiGroups": ["networking.k8s.io"], "resources": ["networkpolicies"], "verbs": ["list"]},
            {"apiGroups": ["batch"], "resources": ["jobs"], "verbs": ["create", "get", "delete"]},
            {"apiGroups": [""], "resources": ["serviceaccounts", "secrets"], "verbs": ["create"]},
            {"apiGroups": [""], "resources": ["pods"], "verbs": ["get", "list"]},
            {"apiGroups": [""], "resources": ["pods/log"], "verbs": ["get"]},
        ])

    def test_bindings_only_enforce_the_selected_namespaces(self):
        def rule(group, *resources):
            return {"apiGroups": [group], "apiVersions": ["v1"], "operations": ["CREATE"],
                    "resources": list(resources), "scope": "Namespaced"}

        expected = {WORKLOADS: [rule("batch", "jobs"), rule("", "pods")],
                    INPUTS: [rule("", "serviceaccounts", "secrets")]}
        self.assertCountEqual([(obj["kind"], obj["metadata"]["name"]) for obj in ADMISSION],
                              [(kind, name) for name in expected
                               for kind in ("ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding")])
        for obj in ADMISSION:
            name, spec = obj["metadata"]["name"], obj["spec"]
            self.assertEqual(obj["apiVersion"], "admissionregistration.k8s.io/v1")
            if obj["kind"] == "ValidatingAdmissionPolicyBinding":
                self.assertEqual(spec, {
                    "policyName": name, "validationActions": ["Deny"],
                    "matchResources": {"namespaceSelector": {"matchLabels": SELECTOR}},
                })
                continue
            self.assertEqual(spec["failurePolicy"], "Fail")
            self.assertEqual(spec["matchConstraints"], {"resourceRules": expected[name]})
            if name == WORKLOADS:
                self.assertNotIn("matchConditions", spec)
            marker = "CTH_JOB_IDENTITY" if name == WORKLOADS else "CTH_JOB_INPUT"
            probe, = [v for v in spec["validations"] if marker in v["message"]]
            self.assertEqual(probe["reason"], "Invalid")


@cache
def program(expression):
    env = celpy.Environment()
    return env.program(env.compile(expression))


@unittest.skipUnless(celpy, "Install cel-python to evaluate the admission expressions offline.")
class Admission(unittest.TestCase):
    """Exercise the actual CEL with synthetic requests, independent of kubectl and the API server."""

    @classmethod
    def setUpClass(cls):
        with patch.object(sys, "path", [str(ROOT / "workspace"), str(ROOT / "tools"), *sys.path]):
            import followup_payload

            from lab import followup_jobs

        cls.policies = {p["metadata"]["name"]: p["spec"] for p in ADMISSION if p["kind"] == "ValidatingAdmissionPolicy"}
        cls.namespace = NAMESPACE["metadata"]["name"]
        cls.user = f"system:serviceaccount:{cls.namespace}:{DISPATCHER}"
        cls.controller = "system:serviceaccount:kube-system:job-controller"
        name = "cth-check-" + "a" * 32 + "-b"
        cluster = SimpleNamespace(namespace=cls.namespace, deadline=120, runtime="")
        cls.cluster = cluster
        cls.runner = followup_jobs
        files = (("delivery_document.py", "ARTIFACT = 'test'"),)
        parts, command = followup_payload.prepare(files, "class Check:\n    def test_value(self): pass", ["Check.test_value"])
        cls.job = followup_jobs.job(cluster, name, command, len(parts))
        api = Mock(cluster=cluster)
        api.core = "/api/v1/namespaces/" + cls.namespace
        api.request.side_effect = lambda method, path, body: body
        followup_jobs.provision(api, name, "test-uid", parts)
        cls.secret, cls.account = (call.args[2] for call in api.request.call_args_list)
        cls.pod = deepcopy(cls.job["spec"]["template"])
        cls.pod.update(kind="Pod", apiVersion="v1")
        cls.pod["metadata"].update(name=name + "-x723f", ownerReferences=[
            {**cls.account["metadata"]["ownerReferences"][0], "controller": True}
        ])

    def denials(self, obj, user=None, labels=None):
        kind = obj["kind"]
        resource = {"Secret": "secrets", "ServiceAccount": "serviceaccounts", "Job": "jobs", "Pod": "pods"}[kind]
        policy = self.policies[INPUTS if kind in ("Secret", "ServiceAccount") else WORKLOADS]
        request = {"namespace": self.namespace, "userInfo": {"username": user or self.user},
                   "resource": {"resource": resource}}
        namespace = {"metadata": {"labels": labels or NAMESPACE["metadata"]["labels"]}}
        context = {"object": celpy.json_to_cel(obj), "request": celpy.json_to_cel(request),
                   "namespaceObject": celpy.json_to_cel(namespace), "variables": celpy.celtypes.MapType()}

        def evaluate(item):
            return program(item["expression"]).evaluate(context)

        if not all(evaluate(m) for m in policy.get("matchConditions", [])):
            return []
        for item in policy["variables"]:
            context["variables"][item["name"]] = evaluate(item)
        return [item["message"] for item in policy["validations"] if not evaluate(item)]

    def test_dispatcher_and_controller_can_create_their_own_resources(self):
        for obj in (self.job, self.secret, self.account):
            self.assertEqual(self.denials(obj), [])
            self.assertTrue(self.denials(obj, user="system:serviceaccount:other:" + DISPATCHER))
            self.assertTrue(self.denials(obj, labels={PSA: "baseline", **SELECTOR}))
        self.assertEqual(self.denials(self.pod, self.controller), [])
        self.assertTrue(self.denials(self.pod, self.user))
        for name in ("default", DISPATCHER):
            self.assertEqual(self.denials({"kind": "ServiceAccount", "metadata": {"name": name}}, "operator"), [])

    def test_preflight_rejections_are_unambiguous(self):
        api = Mock(cluster=self.cluster, core="/api", jobs="/jobs")

        def admit(method, path, body, *, params, deny_probe=None):
            self.assertEqual((method, params), ("POST", {"dryRun": "All"}))
            if deny_probe:
                policy, marker = deny_probe
                self.assertEqual(policy, WORKLOADS if body["kind"] == "Job" else INPUTS)
                denial, = self.denials(body)
                self.assertIn(marker, denial)
                return
            self.assertEqual(self.denials(body), [])
            return {**body, "metadata": {**body["metadata"], "uid": "test-uid"}}

        api.request.side_effect = admit
        self.runner.check_policy(api, self.job)
        api.isolation.assert_called_once()
        self.assertEqual(api.request.call_count, 3)

    def test_no_tokens_credentials_or_different_owner(self):
        for obj in (self.secret, self.account):
            other = deepcopy(obj)
            other["metadata"]["ownerReferences"][0]["name"] = "cth-check-" + "b" * 32 + "-a"
            self.assertTrue(self.denials(other))
        self.assertTrue(self.denials({**self.secret, "type": "kubernetes.io/service-account-token"}))
        for changes in ({"automountServiceAccountToken": True}, {"secrets": [{"name": "other"}]},
                        {"imagePullSecrets": [{"name": "other"}]}):
            self.assertTrue(self.denials({**self.account, **changes}))

    def test_deadline_retries_and_runtime_are_operator_bounded(self):
        for changes in ({"parallelism": 2}, {"completions": 2}, {"backoffLimit": 1}, {"suspend": True},
                        {"ttlSecondsAfterFinished": 9999}, {"podReplacementPolicy": "TerminatingOrFailed"}):
            with self.subTest(changes=changes):
                self.assertTrue(self.denials({**self.job, "spec": {**self.job["spec"], **changes}}))
        for seconds in (0, 601):
            invalid = deepcopy(self.job)
            invalid["spec"]["activeDeadlineSeconds"] = seconds
            invalid["spec"]["template"]["spec"]["activeDeadlineSeconds"] = seconds
            self.assertTrue(self.denials(invalid))
        for seconds in (601, 2400, 2401):
            primary = deepcopy(self.job)
            primary["spec"]["activeDeadlineSeconds"] = seconds
            primary["spec"]["template"]["spec"]["activeDeadlineSeconds"] = seconds
            self.assertTrue(self.denials(primary))
            self.assertEqual(bool(self.denials(primary, labels=AGENT_LABELS)), seconds > 2400)
        chosen = deepcopy(self.job)
        chosen["spec"]["template"]["spec"]["runtimeClassName"] = "sandbox"
        self.assertTrue(self.denials(chosen))
        labels = {**NAMESPACE["metadata"]["labels"], RUNTIME: "sandbox"}
        self.assertEqual(self.denials(chosen, labels=labels), [])
        self.assertTrue(self.denials(chosen, labels={**labels, RUNTIME: "other"}))

    def test_reject_unsafe_templates_and_mutated_pods(self):
        for path, value in [
            (("serviceAccountName",), "default"), (("automountServiceAccountToken",), True),
            (("hostNetwork",), True), (("hostIPC",), True), (("hostPID",), True),
            (("securityContext", "runAsUser"), 0), (("initContainers",), [{"name": "injected"}]),
            (("containers", 0, "image"), "other"), (("containers", 0, "securityContext", "privileged"), True),
            (("containers", 0, "securityContext", "capabilities", "add"), ["NET_ADMIN"]),
            (("containers", 0, "resources", "limits", "cpu"), "10"),
            (("containers", 0, "envFrom"), [{"secretRef": {"name": "other"}}]),
            (("containers", 0, "env"), [{"name": "X", "valueFrom": {"secretKeyRef": {"name": "other"}}}]),
            (("containers", 0, "volumeMounts", 0, "readOnly"), False),
            (("volumes", 1), {"name": "scratch", "hostPath": {"path": "/"}}),
            (("volumes", 0, "projected", "sources"), [{"serviceAccountToken": {"path": "token"}}]),
            (("volumes", 0, "projected", "sources", 0, "secret", "name"), "cth-check-" + "b" * 32 + "-a-input-0"),
        ]:
            for obj, user in ((self.job, self.user), (self.pod, self.controller)):
                with self.subTest(kind=obj["kind"], path=path):
                    invalid = deepcopy(obj)
                    target = invalid["spec"] if obj is self.pod else invalid["spec"]["template"]["spec"]
                    for key in path[:-1]:
                        target = target[key]
                    target[path[-1]] = value
                    self.assertTrue(self.denials(invalid, user))


if __name__ == "__main__":
    unittest.main()
