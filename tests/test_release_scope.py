"""Freeze the known overlap until release ownership changes are intentional."""

import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_release_scope as scope
from check_release_scope import Key

POLICIES = {
    Key("admissionregistration.k8s.io", kind, "", topic + "-reviews.hybridteam.local")
    for kind in ("ValidatingAdmissionPolicy", "ValidatingAdmissionPolicyBinding")
    for topic in ("case", "component")
}
RUNTIME = {
    Key("api.kagent.dev", kind, "kagent", "hybridteam-" + suffix)
    for kind in ("Agent", "AgentTemplate")
    for suffix in ("ci-reader", "ci-supplied", "engineering", "engineering-compatible")
} | {
    Key("api.kagent.dev", "ModelConfig", "kagent", "hybridteam-" + suffix)
    for suffix in ("ci-ollama", "engineering-ollama", "engineering-compatible")
} | {
    Key("api.kagent.dev", "RemoteMCPServer", "kagent", "hybridteam-ci-report"),
    Key("", "Secret", "kagent", "hybridteam-ci-access"),
}


class RenderTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = scope.check(scope.CHART)

    def test_exact_shared_identities(self):
        for mode, expected in (("workflow", POLICIES | RUNTIME), ("workflowOff", POLICIES)):
            pair = self.report[mode]
            self.assertEqual({Key(**key) for key in pair["shared"]}, expected)
            self.assertEqual(pair["collisions"], len(expected))

    def test_project_namespaces_do_not_collide(self):
        pair = self.report["projectControl"]
        self.assertGreater(pair["alpha"], 0)
        self.assertEqual(pair["alpha"], pair["beta"])
        self.assertEqual(pair["sameNamePairs"], 50)
        self.assertEqual(pair["shared"], [])

    def test_strict_gate_detects_even_one_returning_collision(self):
        left = {Key("", "Secret", "project-a", "access")}
        right = {Key("", "Secret", "project-b", "access")}
        with redirect_stdout(StringIO()), patch.object(scope, "check", return_value=self.report):
            self.assertEqual(scope.main([]), 0)
            self.assertEqual(scope.main(["--require-disjoint"]), 1)
        # Compare two synthetic projects, then introduce a shared cluster owner.
        clean = scope.compare(left, right)
        one = scope.compare(left | {min(POLICIES)}, right | {min(POLICIES)})
        for off, code in ((clean, 0), (one, 1)):
            with redirect_stdout(StringIO()), patch.object(scope, "check", return_value={
                    "workflow": clean, "workflowOff": off, "projectControl": clean}):
                self.assertEqual(scope.main(["--require-disjoint"]), code)


class InventoryTest(unittest.TestCase):
    secret = "apiVersion: v1\nkind: Secret\nmetadata: {name: access}\nstringData: {test: omit-this}\n"

    def test_namespace_defaults_and_content_exclusion(self):
        a = scope.inventory(self.secret, "a")
        b = scope.inventory(self.secret, "b")
        self.assertEqual(a, {Key("", "Secret", "a", "access")})
        self.assertFalse(a & b)
        self.assertNotIn("omit-this", str(scope.compare(a, a)))

    def test_versions_do_not_disambiguate_cluster_ownership(self):
        doc = ("apiVersion: rbac.authorization.k8s.io/v1\nkind: ClusterRole\n"
               "metadata: {name: shared}")
        old = scope.inventory(doc.replace("/v1", "/v1beta1"), "a")
        current = scope.inventory(doc, "b")
        self.assertEqual(scope.compare(old, current)["collisions"], 1)

    def test_incomplete_or_ambiguous_inputs_fail_closed(self):
        for doc in ("", "---", "kind: [", "kind: ConfigMap", self.secret + "---\n" + self.secret,
                    self.secret.replace("Secret", "NewKind"), self.secret.replace("v1", "other/v1")):
            with self.subTest(doc=doc), self.assertRaises(ValueError):
                scope.inventory(doc, "a")
        with self.assertRaises(ValueError):
            scope.compare(set(), RUNTIME)

    def test_failed_render_never_echoes_values(self):
        error = StringIO()
        with patch.object(scope.subprocess, "run") as run, redirect_stderr(error):
            run.return_value.stdout = run.return_value.stderr = "omit-this"
            run.return_value.returncode = 1
            self.assertEqual(scope.main([]), 2)
            self.assertEqual(run.call_args.args[0][1], "template")
            self.assertEqual(run.call_args.kwargs["env"]["KUBECONFIG"], "/dev/null")
        self.assertNotIn("omit-this", error.getvalue())
