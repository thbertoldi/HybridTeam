"""Regression check for identifying the exact source given to the executor."""

import unittest

from hybridteam_workspace.delivery_inputs import delivery_inputs


class FileProvenance(unittest.TestCase):
    def test_inputs_differentiate_planned_and_sent_code(self):
        base, checksum, path = "a" * 40, "b" * 64, "src/main.py"
        files = [{"path": path, "sha256": checksum}]
        plan = {"baseCommit": base, "sourceFiles": files}
        run = {"codeChange": {"baseCommit": base}, "inputDigests": {"files": {path: checksum}}}
        task = {"metadata": {}, "spec": {}, "status": {"plan": plan, "run": run}}

        def rows(matched=True):
            return delivery_inputs(task, matched)

        self.assertEqual(rows(), [{"label": path, "detail": "Git commit " + base, "sha256": checksum, "role": "sent"}])
        self.assertEqual(rows(False)[0]["role"], "planned")
        run["codeChange"]["baseCommit"] = "f" * 40
        self.assertEqual(rows()[0]["role"], "mismatch")
        run["codeChange"]["baseCommit"] = base
        run["inputDigests"]["files"][path] = "d" * 64
        self.assertEqual(rows()[0]["role"], "mismatch")
        run["inputDigests"]["files"] = {}
        self.assertEqual(rows()[0]["role"], "planned")
        plan["sourceFiles"] = [None, {}, {"path": "x", "sha256": "short"}]
        self.assertEqual(rows(), [])
        plan["sourceFiles"] = files
        plan["baseCommit"] = "bad"
        self.assertEqual(rows(), [])
        plan.clear()
        self.assertEqual(rows(), [])
