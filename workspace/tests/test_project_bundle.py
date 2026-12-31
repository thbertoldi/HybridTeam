"""An offline project delivery with synthetic provider and Kubernetes observations."""

import io
import json
import runpy
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch
from uuid import uuid4

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace.evidence import REVIEWED, binding, fingerprint
from hybridteam_workspace.store import now
from lab.pilot_project import ACCOUNT, PilotProject, agent_protocol, worker

from lab import project_bundle, project_work

COUNTS = "workspace/hybridteam_workspace/counts.py"
RANK = "charts/hybridteam-catalog/files/rank.py"
HELPER = "workspace/hybridteam_workspace/helper.py"
FILES = {COUNTS: "from .helper import default\ncount = 1\n", RANK: "rank = 1\n", HELPER: "default = 'private data'\n"}
TEST = """import unittest
from hybridteam_workspace import counts
import rank

class Counts(unittest.TestCase):
    def test_c1_zero(self):
        self.assertEqual(counts.count, 0)
        self.assertEqual(rank.rank, 0)
"""
TARGET = {"namespace": "test-only", "target": "offline", "image": "image@sha256:" + "a" * 64, "workerSha256": "a" * 64}


class ProjectBundle(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("No processes")))
        self.blob = self.enterContext(patch.object(worker, "blob", side_effect=lambda _, name, **kw: FILES[name]))
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE sessions(id, owner, expires);
            CREATE TABLE pilot_tasks(name TEXT PRIMARY KEY, data TEXT);
            CREATE TABLE pilot_runs(grant TEXT PRIMARY KEY, execution TEXT UNIQUE);
        """)
        self.user = {"id": "session", "owner": ACCOUNT, "token": "fixture"}
        self.db.execute("INSERT INTO sessions VALUES ('session', ?, ?)", (ACCOUNT, now() + 120))
        policy = {"kind": "project", "key": "main", "project": "fixture/example", "modules": [COUNTS, RANK],
                  "model": "test-model", "effort": "high"}
        self.project = project = SimpleNamespace(
            scope=policy, grant=worker.digest(policy), project_work=True, entries={},
            batch=Path(self.enterContext(tempfile.TemporaryDirectory())),
            store=SimpleNamespace(db=lambda **_: self.db, artifacts=None),
            who=lambda _: ACCOUNT, permitted=Mock(return_value=True), check_scope=Mock(), read=PilotProject.read,
            requirements={"requiredSkills": [*worker.SKILLS, worker.codex_delivery.SKILL]},
            agent_cluster=SimpleNamespace(allowed_dependencies=(HELPER,), public=lambda: TARGET),
        )
        project.verify_delivery = partial(PilotProject.verify_delivery, project)
        project_work.install(project)
        app = FastAPI()
        project_work.register(app, project, lambda: self.user)
        self.client = self.enterContext(TestClient(app))

    def deliver(self, request="Review the two modules for the internal request."):
        uid = str(uuid4())
        self.name = "studio-" + uid
        self.url = f"/api/tasks/{self.name}/bundle"
        self.folder = self.project.batch / self.name
        self.folder.mkdir()
        self.base = "f" * 40
        annotations = PilotProject.code_annotations(self.project, self.name, request)
        brief = {"outcome": "Count", "context": "Internal context", "constraints": "Keep types",
                 "acceptance": "Count zero.\nReviewer agrees."}
        task = {"metadata": {"name": self.name, "uid": uid, "annotations": {**annotations, project_work.BASE: self.base}},
                "spec": {"brief": brief, "request": request}}
        origin = project_work.request_origin(self.project, task)
        inputs = project_work.identity(self.project, task, origin, project_work.profile(self.project), brief,
                                       [COUNTS, RANK], None)
        item = {"test": TEST, "summary": "Internal summary", "coverage": {"C1": "C1", "C2": None}, "usage": {},
                "files": [COUNTS, RANK], "dependencies": [HELPER], "brief": brief, "referenceDigest": None}
        task["spec"]["projectCheck"] = item["digest"] = worker.digest([inputs, item])
        self.filename = "test_project_" + item["digest"][:16] + ".py"
        self.db.execute("INSERT INTO pilot_designs(uid,inputs,state,data,created) VALUES(?,?,'ready',?,?)",
                        (uid, inputs, json.dumps(item), now()))
        skills = [{"name": s, "category": "Skill", "version": "1.0.0", "settings": {"instructions": s}}
                  for s in worker.SKILLS]
        with patch.object(worker, "git", return_value=self.base), patch.object(worker, "skill_snapshots", return_value=skills):
            job = project_work.prepare(self.project, self.db, task, origin, None)
        self.task = job.task
        job.task["metadata"].update(task["metadata"])
        job.task["spec"].update(task["spec"], planRevision=1)
        job.task["spec"]["requirements"]["materials"] = ""
        status = job.task["status"]
        plan = status["plan"]
        agent_protocol.bind(plan, TARGET, document=False)
        plan.update(taskUID=uid, origin=origin, planRevision=1, adaptation={"memory": "disabled"},
                    scopeSha256=project_work.task_grant(self.project, task))
        plan["fingerprint"] = fingerprint(plan)
        response = {
            "summary": "Proposed changes.", "diagram": {"title": "Count", "criterion": "C1", "steps": [
                {"label": "Count", "detail": "Preserve zero", "alternative": ""}] * 3},
            "evidence": [{"criterion": key, "change": "Count", "verify": "Test", "limitation": "Unknown"}
                         for key in ("C1", "C2")],
            "edits": [{"path": name, "before": " = 1", "after": " = 0"} for name in (COUNTS, RANK)],
        }
        services = Mock()
        services.check.side_effect = [[False], [True, True]]
        services.execute.return_value = response, {}
        self.assertTrue(worker.work(job, self.folder, services=services))
        self.execution = status["executionId"]
        jobs = []
        for version in ("agent", "original", "candidate"):
            name = agent_protocol.job_name(self.execution, plan["fingerprint"], version)
            jobs.append({"name": name, "version": version, "uid": "uid-" + version, "pod": name + "-pod",
                         "podUID": "pod-" + version, "serviceAccount": name, "imageID": TARGET["image"],
                         "started": "start", "finished": "end", "cleaned": True})
        status["run"].update(kubernetes={**TARGET, "modelAttempted": True, "planFingerprint": plan["fingerprint"],
                                         "jobs": jobs}, toolCalls=agent_protocol.calls(jobs))
        worker.save(self.folder, job.task)
        self.db.execute("INSERT INTO pilot_tasks VALUES (?,?)", (self.name, json.dumps(job.task)))
        self.db.execute("INSERT INTO pilot_runs VALUES (?,?)", (plan["scopeSha256"], self.execution))
        self.db.commit()

    def fetch(self):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200, response.text[:100] if response.status_code != 200 else "")
        self.assertEqual(response.headers["content-type"], "application/zip")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["x-execution-id"], self.execution)
        self.assertEqual(response.headers["content-disposition"], f'attachment; filename="{self.name}-delivery.zip"')
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            self.assertIsNone(archive.testzip())
            self.assertCountEqual(archive.namelist(), ["change.patch", self.filename, "README.md"])
            return {name: archive.read(name) for name in archive.namelist()}

    def rejected(self, expected=409):
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, expected, response.text[:100])
        self.assertNotIn("x-execution-id", response.headers)
        self.assertNotIn("content-disposition", response.headers)
        self.assertNotIn("private data", response.text)

    def test_exact_patch_test_and_language_without_approval_or_other_files(self):
        for request, title, limit in (
                ("Review the two modules for the internal request.", "Project delivery", "does not record acceptance"),
                ("Quero corrigir a contagem de itens.", "Entrega do projeto", "não registra aceite")):
            with self.subTest(title=title):
                self.deliver(request)
                before = self.db.total_changes
                data = self.fetch()
                self.assertEqual(data["change.patch"], (self.folder / "change.patch").read_bytes())
                self.assertEqual(data[self.filename], TEST.encode())
                readme = data["README.md"].decode()
                for term in (title, limit, self.base, self.execution, self.filename, "C2", "git apply --check",
                             "Bubblewrap", "check_files", COUNTS, RANK, HELPER, worker.sha(TEST)):
                    self.assertIn(term, readme)
                for term in (request, "Internal context", "Internal summary", "private data", "test-only"):
                    self.assertNotIn(term, readme)
                self.assertEqual(data, self.fetch())
                self.assertEqual(self.db.total_changes, before)
                self.assertNotIn("evaluation", self.task["spec"])

    def test_readme_rebuilds_the_proposal_and_passes_exact_groups_to_the_isolated_runner(self):
        self.deliver()
        data = self.fetch()
        script = data["README.md"].decode().split("<<'PY'\n", 1)[1].split("\nPY\n", 1)[0]
        example = self.project.batch / "readme_example.py"
        example.write_text(script, encoding="utf-8")
        files = {Path(name): text.encode() for name, text in FILES.items()}
        files.update({Path("delivery") / name: content for name, content in data.items()})
        # Exercise only the trusted README instructions. Neither module nor test is imported.
        with (patch.object(sys, "argv", ["-", "delivery"]), patch.object(sys, "path", sys.path.copy()),
              patch.object(Path, "read_bytes", autospec=True, side_effect=files.__getitem__),
              patch("codex_check.check_files", side_effect=[False, True, True]) as run, patch("builtins.print")):
            runpy.run_path(str(example))
            updated = {name: text.replace(" = 1", " = 0") for name, text in FILES.items()}
            self.assertEqual(run.call_args_list, [call(FILES, TEST, "C1"), call(updated, TEST, "C1"),
                                                  call(updated, TEST)])
            files[Path(HELPER)] = b"changed"
            with self.assertRaises(ValueError):
                runpy.run_path(str(example))
            self.assertEqual(run.call_count, 3)

    def test_project_policy_owner_and_session_must_still_be_current(self):
        self.deliver()
        with patch.dict(self.project.scope, kind="issue"):
            self.rejected(403)
        with patch.dict(self.user, owner="other"):
            self.rejected(403)
        with patch.object(self.project, "check_scope", side_effect=HTTPException(403)):
            self.rejected(403)
        with patch.object(self.project, "grant", "b" * 64):
            self.rejected()
        with patch.dict(self.project.scope, modules=[COUNTS]):
            self.rejected()
        with patch.object(self.project, "permitted", return_value=False):
            self.rejected(403)
        with self.db:
            self.db.execute("UPDATE sessions SET expires=0")
        self.rejected(403)

    def save_task(self):
        with self.db:
            self.db.execute("UPDATE pilot_tasks SET data=? WHERE name=?", (json.dumps(self.task), self.name))

    def test_failed_execution_invalid_review_or_wrong_claim_cannot_be_downloaded(self):
        self.deliver()
        for value in ("Planned", "Running", "Failed"):
            with self.subTest(phase=value), patch.dict(self.task["status"], phase=value):
                self.save_task()
                self.rejected()
        decision = {"verdict": "needs-work", "comment": "Review another case."}
        self.task["spec"]["evaluation"] = decision
        self.task["status"]["evaluation"] = {**decision, "by": ACCOUNT, "at": worker.now()}
        self.task["metadata"]["annotations"][REVIEWED] = "b" * 64
        self.save_task()
        self.rejected()
        self.task["metadata"]["annotations"][REVIEWED] = fingerprint([binding(self.task), []])
        self.save_task()
        self.fetch()
        self.assertEqual(self.project.read(self.db, self.name)["status"]["evaluation"]["verdict"], "needs-work")
        with self.db:
            self.db.execute("DELETE FROM pilot_runs")
        self.rejected()

    def test_tampering_with_the_design_receipt_or_original_stops_the_download(self):
        self.deliver()
        self.blob.side_effect = lambda *_args, **_kwargs: "different = 2\n"
        self.rejected()
        self.blob.side_effect = lambda _, name, **kw: FILES[name]
        with self.db:
            self.db.execute("UPDATE pilot_designs SET data=json_set(data,'$.test','rewritten test')")
        self.rejected()
        self.deliver()
        (self.folder / "task.json").write_text("{}")
        self.rejected()

    def test_patch_substitution_after_verification_and_symlinks_are_rejected(self):
        self.deliver()
        change = self.folder / "change.patch"
        saved = change.read_bytes()
        with patch.object(project_bundle, "read_file", return_value=saved + b"private data") as second_read:
            self.rejected()
            second_read.assert_called_once_with(change)
        change.write_bytes(b"private data")
        self.rejected()
        change.unlink()
        self.rejected()
        other = self.folder / "other.patch"
        other.write_bytes(saved)
        change.symlink_to(other)
        self.rejected()
