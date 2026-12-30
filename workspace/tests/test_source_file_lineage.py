"""A source link must point to the exact Git input associated with the task, not its trigger."""

import unittest

from hybridteam_workspace.delivery_inputs import delivery_inputs


class SourceFileLineage(unittest.TestCase):
    def setUp(self):
        self.path = "src/core/display label.py"
        self.commit = "a" * 40
        self.revision = "b" * 64
        self.inputs = {self.path: "c" * 64}
        self.annotations = {"hybridteam.local/source": "1" * 32, "hybridteam.local/source-revision": self.revision}
        self.origin = {"kind": "commit", "key": "d" * 40, "project": "example/demo", "revision": self.revision}
        self.plan = {"baseCommit": self.commit, "sourceFiles": [{"path": self.path, "sha256": self.inputs[self.path]}],
                     "origin": self.origin}
        self.run = {"codeChange": {"baseCommit": self.commit}, "inputDigests": {"files": self.inputs}}
        self.task = {"metadata": {"annotations": self.annotations}, "spec": {},
                     "status": {"plan": self.plan, "run": self.run}}

    def links(self, matched=True):
        return [row["sourceFile"] for row in delivery_inputs(self.task, matched) if "sourceFile" in row]

    def test_exact_base_and_path_only_for_a_confirmed_input(self):
        self.assertEqual(self.links(), [{"path": self.path, "commit": self.commit}])
        self.assertEqual(self.links(False), [])
        self.run["codeChange"]["baseCommit"] = self.origin["key"]
        self.assertEqual(self.links(), [])
        self.run["codeChange"]["baseCommit"] = self.commit
        self.inputs[self.path] = "f" * 64
        self.assertEqual(self.links(), [])

    def test_no_link_for_unbound_or_changed_origin(self):
        for value in [None, {}, "unverified", {**self.origin, "revision": "0" * 64}]:
            self.plan["origin"] = value
            self.assertEqual(self.links(), [])
        self.plan["origin"] = self.origin
        self.annotations.pop("hybridteam.local/source")
        self.assertEqual(self.links(), [])
        self.annotations["hybridteam.local/source"] = "1" * 32
        self.origin["revision"] = self.annotations["hybridteam.local/source-revision"] = "short"
        self.assertEqual(self.links(), [])
