"""Run beside a temporary Studio package and the frozen TaskInputs fixture."""

import sys
import unittest
from pathlib import Path
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parent))
from hybridteam_workspace import app
from test_task_inputs import TaskInputs


def draft(item):
    body = {"source": item["id"], "request": "Review this example: " + item["body"], "key": str(uuid4())}
    # Keep exactly the revision offered when the draft was opened, including its absence on older APIs.
    if "sourceRevision" in item:
        body["sourceRevision"] = item["sourceRevision"]
    return body


class ResyncRegression(TaskInputs):
    def test_reviewed_draft(self):
        original = self.original
        submitted = draft(original)
        pending = {**submitted, "key": str(uuid4())}
        self.assertEqual(self.sync(), original)
        created = self.post("tasks", submitted, 201)
        self.assertEqual(created["spec"]["request"], submitted["request"])

        # Only the description changes. A timestamp comparison cannot distinguish these imports.
        self.fields["description"] = "Explain an empty cursor."
        changed = self.sync()
        self.assertEqual((changed["id"], changed["recorded"]), (original["id"], original["recorded"]))
        self.assertEqual(changed["body"], self.fields["description"])
        self.assertNotEqual(changed["body"], original["body"])
        self.assertEqual(self.post("tasks", submitted, 201), created)
        self.assertEqual(len(self.tasks), 1)

        response = self.client.post("/api/tasks", json=pending)
        if response.status_code == 201:
            stale = response.json()
            self.assertNotEqual(stale["metadata"]["uid"], created["metadata"]["uid"])
            self.assertEqual(stale["metadata"]["annotations"]["hybridteam.local/source"], original["id"])
            self.assertEqual(stale["spec"]["request"], pending["request"])
            self.assertEqual(self.tasks[stale["metadata"]["name"]], stale)
        observed = response.status_code, len(self.tasks)
        print(f"stale draft HTTP {observed[0]}, stored tasks {observed[1]}")
        self.assertEqual(observed, (409, 1), "A stale draft with a new key must not create a task")
        self.assertIn("source changed", response.json()["detail"])
        self.assertEqual(self.tasks[created["metadata"]["name"]], created)

        # A fresh confirmation can still create a task under the previously unused key.
        self.assertNotEqual(original["sourceRevision"], changed["sourceRevision"])
        confirmed = self.post("tasks", {**pending, "sourceRevision": changed["sourceRevision"]}, 201)
        self.assertEqual(confirmed["metadata"]["annotations"]["hybridteam.local/source-revision"],
                         changed["sourceRevision"])
        self.assertEqual(confirmed["spec"]["request"], pending["request"])
        self.assertEqual(len(self.tasks), 2)


if __name__ == "__main__":
    if Path(app.__file__).resolve() != Path(__file__).resolve().parent / "hybridteam_workspace/app.py":
        raise RuntimeError("Studio did not load from the isolated snapshot")
    unittest.main(defaultTest="ResyncRegression.test_reviewed_draft")
