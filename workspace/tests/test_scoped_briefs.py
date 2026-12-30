"""Exercise the HTTP boundary for scoped code and unchanged document and CRD inputs."""

import json
import unittest
from functools import partial
from unittest.mock import patch
from uuid import uuid4

from hybridteam_workspace.app import TASK_REQUEST_BYTES

if __package__:
    from . import test_intake_issues as intake
    from . import test_task_inputs as managed
else:
    import test_intake_issues as intake
    import test_task_inputs as managed


class ScopedBrief(intake.IntakeFixture):
    scoped = True

    def setUp(self):
        application = partial(intake.fixtures.application, documents=True)
        with patch.object(intake.fixtures, "application", application):
            super().setUp()

    def test_start_reply_preview_and_confirm_preserve_complete_code_brief(self):
        request = "Count every reported result. " * 400 + "Include zero."
        reply = "Keep the count for each category. " * 200 + "Preserve zero."
        task = self.pilot.act(self.start(request), "reply", answer=reply)
        self.assertEqual(task["spec"]["request"], request)
        self.assertEqual(task["status"]["brief"]["outcome"], reply)
        lines = [f"Preserve the reported count for category {i}." for i in range(120)]
        brief = {
            "outcome": reply,
            "context": request,
            "constraints": "Keep existing fields. " * 250 + "Do not round.",
            "acceptance": "\n".join(lines),
        }
        path = "tasks/" + task["metadata"]["name"]
        view = self.pilot.post(path + "/review-preview", outcome=reply, acceptance=brief["acceptance"])
        self.assertEqual([row["text"] for row in view["criteria"]], lines)
        self.assertEqual(view["criteria"][-1]["id"], "C120")
        plan = self.pilot.act(task, "plan", brief=brief, requirements=task["status"]["suggestedRequirements"])
        self.assertEqual(plan["status"]["phase"], "Planned")
        self.assertEqual(plan["spec"]["brief"], brief)
        self.model.assert_not_called()

    def test_document_in_same_project_keeps_its_limits(self):
        self.pilot.post("tasks", 422, request="x" * 8001, key=str(uuid4()))
        task = self.pilot.post("tasks", 201, request="Write a procedure.", key=str(uuid4()))
        self.pilot.act(task, "reply", 422, answer="x" * 5001)
        task = self.pilot.act(task, "reply", answer="Explain the input.")
        path = "tasks/" + task["metadata"]["name"]
        self.pilot.post(path + "/review-preview", 422, outcome="Explain", acceptance="x" * 3001)
        brief = dict(task["status"]["brief"], acceptance="x" * 3001)
        self.pilot.act(task, "plan", 422, brief=brief, requirements=task["status"]["suggestedRequirements"])
        self.assertEqual(self.pilot.get(path)["metadata"]["resourceVersion"], task["metadata"]["resourceVersion"])

    def test_http_limit_counts_encoded_bytes_and_preserves_the_saved_revision(self):
        task = self.pilot.act(self.start("Report counts."), "reply", answer="Include zero.")
        path = "tasks/" + task["metadata"]["name"]
        preview = "/api/" + path + "/review-preview"
        data = json.dumps({"outcome": "Preserve", "acceptance": "Café"}, ensure_ascii=False).encode()
        boundary = data + b" " * (TASK_REQUEST_BYTES - len(data))
        headers = {"Content-Type": "application/json"}
        client = self.pilot.client
        self.assertEqual(client.post(preview, content=boundary, headers=headers).status_code, 200)
        response = client.post(preview, content=iter([boundary, b" "]), headers=headers)
        self.assertEqual(response.status_code, 413)
        self.assertIn("3 MiB", response.json()["detail"])
        self.pilot.post("tasks", 413, request="é" * (TASK_REQUEST_BYTES // 2), key=str(uuid4()))
        brief = dict(task["status"]["brief"], acceptance="x" * TASK_REQUEST_BYTES)
        self.pilot.act(task, "plan", 413, brief=brief, requirements=task["status"]["suggestedRequirements"])
        self.assertEqual(self.pilot.get(path)["metadata"]["resourceVersion"], task["metadata"]["resourceVersion"])

    def test_scoped_schema_still_checks_authority_revision_and_required_fields(self):
        self.pilot.post("tasks", 422, request=" ", key=str(uuid4()))
        task = self.start("Preserve counts.")
        path = "/api/tasks/" + task["metadata"]["name"] + "/actions"
        body = {"uid": task["metadata"]["uid"], "revision": "old", "action": "reply", "answer": "a" * 5001}
        client = self.pilot.client
        self.assertEqual(client.post(path, json=body, headers={"Origin": "https://wrong.invalid"}).status_code, 403)
        self.assertEqual(client.post(path, json=body).status_code, 409)
        self.assertEqual(client.post(path, json=dict(body, delivery=True)).status_code, 422)
        client.cookies.clear()
        self.assertEqual(client.post(path, json=body).status_code, 401)


class ManagedBrief(unittest.TestCase):
    def test_imported_activity_in_managed_studio_remains_crd_bounded(self):
        project = managed.TaskInputs()
        self.addCleanup(project.doCleanups)
        project.setUp()
        project.post("tasks", project.draft(request="x" * 8001), 422)
        task = project.post("tasks", project.draft(), 201)
        path = "tasks/" + task["metadata"]["name"]
        project.post(path + "/review-preview", {"outcome": "x" * 3001, "acceptance": "OK"}, 422)
        body = {"uid": task["metadata"]["uid"], "revision": "1"}
        project.post(path + "/actions", dict(body, action="reply", answer="x" * 5001), 422)
        brief = {"outcome": "OK", "context": "test", "constraints": "test", "acceptance": "x" * 3001}
        project.post(path + "/actions", dict(body, action="plan", brief=brief), 422)
