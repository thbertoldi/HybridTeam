"""Keep each delivery's discussion, checks, review and learning on its confirmed code scope."""

import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from functools import partial
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient
from hybridteam_workspace.draft_case import InvalidDraft
from hybridteam_workspace.evidence import REVIEWED, fingerprint
from hybridteam_workspace.provenance import provenance
from hybridteam_workspace.sources import activity_revision
from hybridteam_workspace.store import now
from lab.pilot_project import ACCOUNT, PilotProject, worker

from lab import pilot_conversation as guide
from lab import (
    pilot_followup,
    pilot_learning,
    pilot_lesson,
    pilot_memory,
    pilot_opinion,
    project_work,
)


class ProjectContinuity(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("No network")))
        self.enterContext(patch.object(subprocess, "Popen", side_effect=AssertionError("No processes")))
        self.enterContext(patch.object(subprocess, "check_output", return_value=worker.CLI_VERSION))
        self.enterContext(patch.dict(os.environ, HT_CODEX_CONVERSATION="1", HT_CODEX_FOLLOWUP="1",
                                     HT_CODEX_OPINION="1", HT_CODEX_LEARNING="1"))
        self.enterContext(patch.object(pilot_followup.Cluster, "configured", return_value=None))
        self.model = self.enterContext(patch.object(guide.codex_exec, "execute"))
        self.blobs = {}
        self.enterContext(patch.object(worker, "blob", side_effect=lambda rev, path, **_: self.blobs[rev, path]))
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.addCleanup(self.db.close)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE sessions(id, owner, expires);
            CREATE TABLE task_sources(uid TEXT PRIMARY KEY);
            CREATE TABLE pilot_tasks(name TEXT PRIMARY KEY, data TEXT);
            CREATE TABLE pilot_runs(grant TEXT PRIMARY KEY, execution TEXT UNIQUE);
        """)
        self.db.execute("INSERT INTO sessions VALUES ('session', ?, ?)", (ACCOUNT, now() + 60))
        policy = {"kind": "project", "project": "thbertoldi/HybridTeam", "key": "main", "model": "test-model",
                  "effort": "high", "modules": ["workspace/hybridteam_workspace/"]}
        self.events = {}
        cfg = {"project": policy["project"], "revision": fingerprint("connection")}
        project = self.project = SimpleNamespace(
            scope=policy, grant=fingerprint(policy), entries={}, memory=True, has_code=True, project_work=True,
            batch=Path(self.enterContext(tempfile.TemporaryDirectory())),
            store=SimpleNamespace(db=lambda **_: self.db, artifacts=None, namespace="engineering",
                                  one=lambda sql, args: self.db.execute(sql, args).fetchone()),
            read=PilotProject.read,
            who=lambda _: ACCOUNT, permitted=lambda *_: True, check_scope=Mock(), check_reference=Mock(),
            source=lambda db, task: (cfg, self.events[task["metadata"]["uid"]]), origin_for=PilotProject.origin_for,
        )
        project.origin = partial(PilotProject.origin, project)
        project.verify_delivery = partial(PilotProject.verify_delivery, project)
        project.conversation = guide.install(project)
        project.opinion = pilot_opinion.install(project)
        project.followup = pilot_followup.install(project)
        app = FastAPI()

        def reader():
            return {"id": "session", "owner": ACCOUNT, "token": "fixture"}

        for module in (guide, pilot_followup, pilot_opinion, pilot_learning):
            module.register(app, project, reader)
        self.client = self.enterContext(TestClient(app))

    def delivery(self, module, kind, *, edits=None, **plan_overrides):
        uid = str(uuid4())
        base = fingerprint(module)[:40]
        primary = f"workspace/hybridteam_workspace/{module}.py"
        dependency = f"workspace/hybridteam_workspace/{module}_helper.py"
        edits = edits or [module]
        files = {name: f"workspace/hybridteam_workspace/{name}.py" for name in [module, *edits]}
        for name, path in files.items():
            self.blobs[base, path] = f"{name} = 1\n"
        self.blobs[base, dependency] = "private_dependency = True\n"
        test = f"def test_c1_{module}(): pass\n"
        check = fingerprint([uid, test])
        row = {"name": module, "file": primary, "test": "test_project_" + check[:16], "request": "Private request",
               "brief": {key: f"Private {module} {key}" for key in ("outcome", "context", "constraints", "acceptance")}}
        skills = [{"name": key, "category": "Skill", "version": "1.0.0", "settings": {"instructions": key}}
                  for key in worker.SKILLS]
        config = {"agent": worker.AGENT, "model": self.project.scope["model"], "effort": "high",
                  "skills": [*worker.SKILLS, "explain-delivery"], "tasks": [row]}
        with patch.object(worker, "git", return_value=base), patch.object(worker, "skill_snapshots", return_value=skills):
            job = worker.prepare(config, base, worker.CLI_VERSION, designed_test=test,
                                 delivery={"files": list(files.values()), "dependencies": [dependency]})[module]
        task = job.task
        status, name = task["status"], "studio-" + uid
        if kind == "project":
            annotations = PilotProject.code_annotations(self.project, name, row["request"])
        else:
            event = self.events[uid] = {
                "id": uid, "connection": "local", "kind": kind, "source_key": "42" if kind == "issue" else base,
                "title": "Imported", "body": "", "url": "https://example.org/" + uid, "recorded": 1, "run_ref": "[]",
            }
            annotations = {"hybridteam.local/source": uid, "hybridteam.local/connection": event["connection"],
                           project_work.REVISION: activity_revision(event)}
        task["metadata"].update(name=name, uid=uid, annotations={**annotations, project_work.BASE: base})
        origin = self.project.origin(self.db, task)
        task["spec"]["requirements"]["materials"] = ""
        task["spec"].update(projectCheck=check, planRevision=1)
        status.update(confirmedAt=worker.now())
        plan = status["plan"]
        plan.update(taskUID=uid, planRevision=1, origin=origin, adaptation={"memory": "enabled"},
                    projectCheck=check, projectPolicy=self.project.grant,
                    scopeSha256=project_work.task_grant(self.project, task))
        plan.update(plan_overrides)
        plan["fingerprint"] = fingerprint(plan)
        response = {
            "summary": "Preserve zero.", "diagram": {"title": "Count", "criterion": "C1", "steps": [
                {"label": "Count", "detail": "Change the count", "alternative": ""}] * 3},
            "evidence": [{"criterion": "C1", "change": "Count", "verify": "Test", "limitation": "Unknown"}],
            "edits": [{"path": files[name], "before": f"{name} = 1", "after": f"{name} = 0"} for name in edits],
        }
        path = self.project.batch / name
        path.mkdir()

        def passes(sources, *_):
            return all(sources[files[name]].endswith("0\n") for name in edits)

        with (patch.object(worker, "execute", return_value=(response, {})),
              patch.object(worker.codex_delivery, "check_files", side_effect=passes)):
            self.assertTrue(worker.work(job, path))
        self.db.execute("INSERT INTO pilot_tasks VALUES (?,?)", (name, json.dumps(task)))
        self.db.execute("INSERT INTO pilot_runs VALUES (?,?)", (plan["scopeSha256"], status["executionId"]))
        self.db.commit()
        return "/api/tasks/" + name, task

    def get(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.text[:240])
        return response.json()

    def ask(self, url):
        info = self.get(url + "/conversation")
        request = {k: info[k] for k in ("receipt", "execution", "preview")}
        request.update(criterion="C1", requestId=str(uuid4()), question="What changed?", confirm=True)
        self.model.return_value = {"text": "The count changed.", "limitation": "", "sources": ["C1"]}, {}
        response = self.client.post(url + "/conversation", json=request)
        self.assertEqual(response.status_code, 200, response.text[:240])
        return request["requestId"]

    def test_two_tasks_keep_their_own_checks_and_originals_without_sharing_the_brief_for_learning(self):
        first, a = self.delivery("metrics", "issue")
        second, b = self.delivery("counts", "commit")
        self.assertNotEqual(a["status"]["plan"]["scopeSha256"], b["status"]["plan"]["scopeSha256"])
        turn = self.ask(first)
        self.assertEqual(self.get(second + "/conversation")["turns"], [])
        self.assertEqual(self.client.get(second + "/followups?turn=" + turn).status_code, 409)
        for url, task, module, exchange in ((second, b, "counts", self.ask(second)), (first, a, "metrics", turn)):
            name = task["metadata"]["name"]
            files = {f"workspace/hybridteam_workspace/{module}.py": f"{module} = 1\n"}
            opinion = self.get(url + "/opinion?criterion=C1")["input"]
            self.assertEqual(opinion["files"], files)
            test = "test_project_" + task["spec"]["projectCheck"][:16]
            self.assertEqual(opinion["check"]["module"], test)
            followup = self.get(url + "/followups?turn=" + exchange)
            self.assertEqual(followup["context"]["originals"], files)
            self.assertEqual(followup["environment"]["localOnly"], [f"workspace/hybridteam_workspace/{module}_helper.py"])
            self.assertNotIn("private_dependency", str(followup["context"]))
            learning = self.get("/api/memory/learning/" + name)
            self.assertEqual(learning["input"], {"file": module + ".py", "test": test,
                                                 "original": "Assertion failed", "candidate": "Passed"})
        self.assertEqual(self.model.call_count, 2)
        self.assertEqual(fingerprint(self.project.scope), self.project.grant)

    def test_direct_project_request_has_no_import_and_retains_its_own_origin(self):
        url, task = self.delivery("metrics", "project")
        self.assertNotIn("hybridteam.local/source", task["metadata"]["annotations"])
        origin = task["status"]["plan"]["origin"]
        trace = provenance(self.project.store, task, project_origin=self.project.origin)
        self.assertEqual(trace, {"state": "direct", "binding": "project", "source": {**origin, "provider": "github"}})
        with patch.dict(task["spec"], request="Another request"):
            self.assertEqual(provenance(self.project.store, task, project_origin=self.project.origin),
                             {"state": "unverified"})
        turn = self.ask(url)
        self.assertEqual(self.get(url + "/opinion?criterion=C1")["origin"], origin["revision"])
        self.assertTrue(self.get(url + "/followups?turn=" + turn)["context"]["originals"])
        self.assertNotIn("Private", str(self.get("/api/memory/learning/" + task["metadata"]["name"])["input"]))
        source, _ = pilot_memory.evidence(self.project, self.db, task)
        self.assertEqual(pilot_memory.eligibility(self.project, self.db, source), "Awaiting owner evaluation")

    def test_policy_grant_or_another_design_cannot_authorize_a_saved_delivery(self):
        for overrides in ({"scopeSha256": self.project.grant}, {"projectCheck": fingerprint("other design")}):
            url, task = self.delivery("metrics", "issue", **overrides)
            self.project.verify_delivery(self.db, task)
            for endpoint in (url + "/conversation", url + "/opinion?criterion=C1", url + "/followups",
                             "/api/memory/learning/" + task["metadata"]["name"]):
                with self.subTest(overrides=overrides, endpoint=endpoint):
                    self.assertEqual(self.client.get(endpoint).status_code, 409)
        self.model.assert_not_called()

    def test_empty_materials_still_require_the_exact_project_design_and_digest(self):
        _, task = self.delivery("metrics", "project")
        spec, status = task["spec"], task["status"]
        plan, run = status["plan"], status["run"]
        self.assertEqual(spec["requirements"]["materials"], "")
        self.assertEqual(run["inputDigests"]["materials"], worker.digest(""))
        pilot_lesson.verify_candidate(task)
        for record, updates in (
            (plan, {"projectPolicy": None, "projectCheck": None}),
            (plan["check"], {"module": "test_another"}),
            (run["inputDigests"], {"materials": worker.digest("different")}),
        ):
            with self.subTest(updates=updates), patch.dict(record, updates), self.assertRaises(InvalidDraft):
                pilot_lesson._check_patch(spec, plan, run)

    def test_reuse_cites_changed_files_and_needs_acceptance_approval_and_current_origin(self):
        _, task = self.delivery("context", "issue", edits=["metrics", "counts"])
        name = task["metadata"]["name"]
        learning = self.get("/api/memory/learning/" + name)["input"]
        self.assertEqual(learning["file"], "metrics.py, counts.py")
        self.assertNotIn("Private", str(learning))
        pilot_memory.initialize(self.project, self.db)
        entries = [pilot_memory.verified_note(row) for row in self.db.execute("SELECT * FROM pilot_notes")]
        self.assertEqual(len(entries), 2)
        paths = task["status"]["run"]["codeChange"]["changedFiles"]
        for entry in entries:
            self.assertEqual(entry["origin"]["changedFiles"], paths)
            self.assertEqual(entry["origin"]["file"], paths[0])
            self.assertIn("metrics.py, counts.py", entry["document"]["body"])
            self.assertNotIn("context.py", str(entry["document"]))
            self.assertEqual(pilot_memory.eligibility(self.project, self.db, entry["origin"]), "Awaiting owner evaluation")
        _, receipt = self.project.verify_delivery(self.db, task)
        task["metadata"]["annotations"][REVIEWED] = receipt
        decision = task["spec"]["evaluation"] = {"verdict": "accepted", "comment": "Verified locally"}
        task["status"]["evaluation"] = {**decision, "at": worker.now(), "by": ACCOUNT}
        self.db.execute("UPDATE pilot_tasks SET data=? WHERE name=?", (json.dumps(task), name))
        self.assertEqual(pilot_memory.projection(self.project, self.db), [])
        digest = entries[0]["digest"]
        self.db.execute("INSERT INTO pilot_reviews VALUES(?,?,?,?)", (digest, "approve", ACCOUNT, worker.now()))
        self.assertIn("metrics.py, counts.py", pilot_memory.reference(self.project, self.db, digest)["body"])
        for change in (patch.dict(self.events[task["metadata"]["uid"]], title="Updated"),
                       patch.object(self.project, "grant", "0" * 64)):
            with change:
                self.assertEqual(pilot_memory.projection(self.project, self.db), [])
        self.model.assert_not_called()

    def test_long_module_lists_keep_distinct_names_and_bounded_titles_in_both_languages(self):
        paths = ["workspace/hybridteam_workspace/counts.py", "charts/hybridteam-catalog/files/counts.py"]
        self.assertEqual(pilot_memory.module_names(paths), "counts.py (workspace), counts.py (charts)")
        paths.extend(f"workspace/hybridteam_workspace/counter_{i}.py" for i in range(10))
        source = {"file": paths[0], "changedFiles": paths, "test": "test_project_0123456789abcdef",
                  "testDigest": "0" * 64, "execution": "ht-" + "1" * 32, "base": "2" * 40, "candidate": "3" * 64}
        for pt in (False, True):
            for doc in pilot_memory.suggestions(source, pt=pt):
                self.assertLessEqual(len(doc["title"]), 160)
                self.assertIn("counts.py (charts)", doc["body"])
                self.assertIn("counter_9.py", doc["body"])
                self.assertNotIn("workspace/", doc["body"])

    def test_origin_withdrawal_and_changed_pins_stop_all_four_previews(self):
        url, task = self.delivery("metrics", "issue")
        turn = self.ask(url)
        self.model.reset_mock()
        meta = task["metadata"]
        urls = (url + "/conversation", url + "/opinion?criterion=C1", url + "/followups?turn=" + turn,
                "/api/memory/learning/" + meta["name"])
        for changes in (patch.dict(self.events[meta["uid"]], title="Withdrawn"),
                        patch.object(self.project, "grant", "0" * 64),
                        patch.object(worker, "blob", return_value="changed\n")):
            with changes:
                for endpoint in urls:
                    with self.subTest(endpoint=endpoint):
                        self.assertEqual(self.client.get(endpoint).status_code, 409)
        self.model.assert_not_called()
