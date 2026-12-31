"""Offline checks for immutable task origins and explicit legacy associations."""

import json
import tempfile
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch
from uuid import uuid4

from cryptography.fernet import Fernet
from hybridteam_workspace.provenance import associate_tasks, provenance, record_source
from hybridteam_workspace.rancher import Rancher
from hybridteam_workspace.sources import activity_revision
from hybridteam_workspace.store import Store, digest

if __package__:
    from . import test_task_inputs as inputs
else:
    import test_task_inputs as inputs

PROJECT = "thbertoldi/HybridTeam"
ROOT = "https://github.com/" + PROJECT
COMMIT = "50b2bceaed764e6dae42883e308397c7efc50139"
PREFIX = "hybridteam.local/"


class Provenance(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("Network forbidden")))
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        self.key = Fernet.generate_key()
        self.scope = "https://project.invalid/cluster/engineering"
        self.store = Store(self.folder, self.key, self.scope)

    def write(self, sql, *args):
        with self.store.db(write=True) as db:
            db.execute(sql, args)

    def imported(self, site="github", project=PROJECT, kind="issue", key="42", url=ROOT + "/issues/42"):
        connection = uuid4().hex
        self.write("""INSERT INTO connections(id,name,site,project,ref,owner) VALUES(?,?,?,?,?,?)""",
                   connection, connection, site, project, connection, "connection-manager")
        item = digest(json.dumps([connection, kind, key]))[:32]
        self.write("INSERT INTO activity VALUES(?,?,?,?,?,?,?,?,?)", item, connection, kind, key,
                   "Keep zero counts", "Private issue details", url, "2026-12-19T10:30:00+00:00", '["run-id"]')
        event = self.store.one("SELECT * FROM activity WHERE id=?", (item,))
        annotations = {PREFIX + "source": item, PREFIX + "connection": connection,
                       PREFIX + "source-revision": activity_revision(event)}
        task = {"metadata": {"name": "studio-" + str(uuid4()), "namespace": "engineering",
                             "uid": str(uuid4()), "annotations": annotations},
                "spec": {"request": "Edited text", "requestedBy": "owner"}}
        return task, event, self.store.connections(connection)[0]

    def test_reopen_change_pause_and_removal_preserve_the_original_source(self):
        task, event, cfg = self.imported()
        record_source(self.store, task, event, cfg)
        self.store = Store(self.folder, self.key, self.scope)
        result = provenance(self.store, task)
        source = {"id": event["id"], "revision": activity_revision(event), "key": "42", "kind": "issue",
                  "title": event["title"], "recorded": event["recorded"], "project": PROJECT,
                  "url": event["url"], "provider": "github"}
        self.assertEqual(result, {"state": "current", "binding": "studio", "source": source, "enabled": True})
        saved = self.store.one("SELECT * FROM task_sources")
        for value in (event["body"], "run-id", cfg["owner"], task["spec"]["request"]):
            self.assertNotIn(value, str(saved))
        self.write("UPDATE connections SET enabled=0")
        self.assertEqual(provenance(self.store, task), dict(result, enabled=False))
        self.write("UPDATE activity SET body='Different body'")
        self.assertEqual(provenance(self.store, task), dict(result, state="changed", enabled=False))
        self.write("UPDATE activity SET title='Later title', url='https://other.invalid'")
        self.assertEqual(provenance(self.store, task)["source"], source)
        self.write("DELETE FROM activity")
        self.assertEqual(provenance(self.store, task), dict(result, state="unavailable", enabled=False))
        self.write("DELETE FROM connections")
        self.assertEqual(provenance(self.store, task),
                         {"state": "unavailable", "binding": "studio", "source": source})

    def test_sync_during_creation_and_replays_cannot_rewrite_or_backfill_a_different_revision(self):
        task, event, cfg = self.imported()
        self.write("UPDATE activity SET title='New title'")
        changed = self.store.one("SELECT * FROM activity")
        record_source(self.store, task, changed, cfg)
        self.assertFalse(self.store.rows("SELECT * FROM task_sources"))
        record_source(self.store, task, event, cfg)
        altered = deepcopy(task)
        altered["metadata"]["annotations"][PREFIX + "source-revision"] = activity_revision(changed)
        for replay, row in [(task, event), (altered, changed)]:
            record_source(self.store, replay, row, cfg)
        self.assertEqual(provenance(self.store, task)["source"]["title"], event["title"])
        self.assertEqual(provenance(self.store, altered), {"state": "unverified"})
        self.assertEqual(len(self.store.rows("SELECT * FROM task_sources")), 1)

    def test_namespace_name_uid_annotations_and_connection_scope_are_bound(self):
        task, event, cfg = self.imported()
        other, later, connection = self.imported()
        for invalid in [{"namespace": "another"}, {"uid": ""}, {"annotations": other["metadata"]["annotations"]}]:
            record_source(self.store, {"metadata": {**task["metadata"], **invalid}}, event, cfg)
        record_source(self.store, task, event, connection)
        for field in ("site", "project", "ref"):
            record_source(self.store, task, event, {**cfg, field: "wrong"})
        self.assertFalse(self.store.rows("SELECT * FROM task_sources"))
        record_source(self.store, task, event, cfg)
        for altered in [{"name": "other"}, {"namespace": "other"}, {"annotations": {}},
                        {"annotations": other["metadata"]["annotations"]}]:
            result = provenance(self.store, {"metadata": {**task["metadata"], **altered}})
            self.assertEqual(result, {"state": "unverified"})
        replacement = deepcopy(task)
        replacement["metadata"]["uid"] = "recreated"
        self.assertEqual(provenance(self.store, replacement)["binding"], "annotations")
        record_source(self.store, replacement, later, connection)
        self.assertEqual(len(self.store.rows("SELECT * FROM task_sources")), 1)
        self.write("UPDATE connections SET project='unrelated/project'")
        self.assertEqual(provenance(self.store, task), {"state": "unverified"})

    def test_direct_missing_and_legacy_annotations_never_certify_the_source(self):
        task, event, cfg = self.imported()
        self.assertEqual(provenance(self.store, {"metadata": {}}), {"state": "direct"})
        legacy = deepcopy(task)
        legacy["metadata"]["annotations"].pop(PREFIX + "source-revision")
        record_source(self.store, legacy, event, cfg)
        self.assertEqual(provenance(self.store, legacy), {"state": "unverified"})
        self.assertEqual(provenance(self.store, task)["binding"], "annotations")
        self.write("UPDATE activity SET title='Do not substitute this'")
        self.assertEqual(provenance(self.store, task),
                         {"state": "changed", "binding": "annotations", "enabled": True})
        self.write("DELETE FROM activity")
        self.assertEqual(provenance(self.store, task),
                         {"state": "unavailable", "binding": "annotations", "enabled": True})
        self.assertFalse(self.store.rows("SELECT * FROM task_sources"))

    def test_direct_code_requires_the_local_project_and_a_matching_plan_when_present(self):
        origin = {"kind": "project", "key": COMMIT, "project": PROJECT, "revision": digest("request"),
                  "url": ROOT + "/commit/" + COMMIT}
        resolve = Mock(return_value=origin)
        annotations = {PREFIX + "project-code": "true", PREFIX + "project-base": COMMIT,
                       PREFIX + "source-revision": origin["revision"]}
        meta = {"name": "studio-" + str(uuid4()), "namespace": "engineering", "uid": str(uuid4()),
                "annotations": annotations}
        task = {"metadata": meta, "status": {"classification": "engineering"}}
        expected = {"state": "direct", "binding": "project", "source": {**origin, "provider": "github"}}
        invalid = {"state": "unverified"}
        self.assertEqual(provenance(self.store, task), invalid)
        self.assertEqual(provenance(self.store, task, project_origin=resolve), expected)
        plan = task["status"]["plan"] = {"origin": origin, "taskUID": meta["uid"], "baseCommit": COMMIT}
        self.assertEqual(provenance(self.store, task, project_origin=resolve), expected)
        for record, fields in (
            (meta, {"namespace": "other"}),
            (annotations, {PREFIX + "connection": "ambiguous"}),
            (annotations, {PREFIX + "source-revision": "0" * 64}),
            (annotations, {PREFIX + "project-base": "a" * 40}),
            (plan, {"origin": {**origin, "project": "another/project"}}),
            (plan, {"baseCommit": "b" * 40}),
            (plan, {"taskUID": str(uuid4())}),
            (origin, {"url": "https://example.org/" + COMMIT}),
        ):
            with self.subTest(fields=fields), patch.dict(record, fields):
                self.assertEqual(provenance(self.store, task, project_origin=resolve), invalid)

    def test_project_code_cannot_replace_or_create_an_import_binding(self):
        task, event, cfg = self.imported()
        resolve = Mock()
        with patch.dict(task["metadata"]["annotations"], {PREFIX + "project-code": "true"}):
            record_source(self.store, task, event, cfg)
            associate_tasks(self.store, [event], [task])
            self.assertNotIn("tasks", event)
            self.assertFalse(self.store.rows("SELECT * FROM task_sources"))
            self.assertEqual(provenance(self.store, task, project_origin=resolve), {"state": "unverified"})
        record_source(self.store, task, event, cfg)
        task["metadata"]["annotations"] = {PREFIX + "project-code": "true"}
        task["status"] = {"classification": "engineering"}
        self.assertEqual(provenance(self.store, task, project_origin=resolve), {"state": "unverified"})
        resolve.assert_not_called()

    def test_activity_links_batch_by_uid_and_keep_run_references_separate(self):
        task, event, connection = self.imported()
        _, other, _ = self.imported()
        record_source(self.store, task, event, connection)
        newer = {**event, "title": "New title"}
        self.write("UPDATE activity SET title=? WHERE id=?", newer["title"], event["id"])
        revision = activity_revision(newer)
        event = {**newer, "sourceRevision": revision, "refs": [{"task": "other-run"}]}
        other["sourceRevision"] = activity_revision(other)
        second = deepcopy(task)
        second["metadata"].update(uid="second", name="second", generation=2)
        second["metadata"]["annotations"][PREFIX + "source-revision"] = revision
        second["status"] = {"phase": "Planned", "observedGeneration": 2}
        record_source(self.store, second, newer, connection)
        legacy = deepcopy(second)
        legacy["metadata"].update(uid="legacy", name="legacy")
        legacy["metadata"]["annotations"].pop(PREFIX + "source-revision")
        declared = deepcopy(second)
        declared["metadata"].update(uid="declared", name="declared")
        with patch.object(self.store, "rows", wraps=self.store.rows) as queries:
            associate_tasks(self.store, [event, other], [task, second, legacy, declared])
            self.assertEqual(queries.call_count, 1)
        self.assertEqual(event["refs"], [{"task": "other-run"}])
        self.assertNotIn("tasks", other)
        self.assertEqual(event["tasks"], [
            {"name": task["metadata"]["name"], "phase": "Processing", "binding": "studio", "current": False},
            {"name": "second", "phase": "Planned", "binding": "studio", "current": True},
            {"name": "legacy", "phase": "Planned", "binding": "annotations", "current": None},
            {"name": "declared", "phase": "Planned", "binding": "annotations", "current": True},
        ])

    def test_activity_excludes_reassigned_annotations_and_other_projects(self):
        task, first, connection = self.imported()
        other, second, _ = self.imported()
        record_source(self.store, task, first, connection)
        first["sourceRevision"] = activity_revision(first)
        second["sourceRevision"] = activity_revision(second)
        tampered = deepcopy(task)
        tampered["metadata"]["annotations"] = other["metadata"]["annotations"]
        foreign = deepcopy(other)
        foreign["metadata"]["namespace"] = "another-project"
        mismatch = deepcopy(other)
        mismatch["metadata"]["annotations"][PREFIX + "connection"] = first["connection"]
        associate_tasks(self.store, [second], [tampered, foreign, mismatch])
        self.assertNotIn("tasks", second)
        self.write("UPDATE connections SET ref='unrelated' WHERE id=?", connection["id"])
        associate_tasks(self.store, [first], [task])
        self.assertNotIn("tasks", first)

    def test_legacy_pilot_commit_preserves_the_plan_link_without_inventing_an_old_title(self):
        url = ROOT + "/commit/" + COMMIT
        task, event, cfg = self.imported(kind="commit", key=COMMIT, url=url)
        origin = {"kind": "commit", "key": COMMIT, "project": PROJECT, "url": url,
                  "revision": activity_revision(event), "connectionRevision": cfg["revision"]}
        task["status"] = {"plan": {"origin": origin}}
        result = provenance(self.store, task)
        self.assertEqual((result["binding"], result["state"], result["source"]["title"]),
                         ("plan", "current", event["title"]))
        self.write("UPDATE activity SET title='Do not substitute this'")
        partial = dict(result["source"], title="", recorded="")
        self.assertEqual(provenance(self.store, task), dict(result, state="changed", source=partial))
        self.write("DELETE FROM activity")
        self.assertEqual(provenance(self.store, task), dict(result, state="unavailable", source=partial))
        for mismatch in ({"key": "0" * 40}, {"project": "unrelated/project"}, {"revision": "0" * 64}):
            task["status"]["plan"]["origin"] = {**origin, **mismatch}
            self.assertEqual(provenance(self.store, task), {"state": "unverified"})
        task["status"]["plan"]["origin"] = {**origin, "url": "https://other.invalid"}
        self.assertEqual(provenance(self.store, task)["source"]["url"], "")

    def test_only_exact_project_pages_get_external_links(self):
        for site, project, kind, key, url, settings in [
            ("github", PROJECT, "pull request", "42", ROOT + "/pull/42", {}),
            ("public-gitlab", "team/sub/repo", "merge request", "12",
             "https://gitlab.com/team/sub/repo/-/merge_requests/12", {}),
            ("tracker", "ENG", "issue", "ENG-7", "https://tracker.invalid/browse/ENG-7",
             {"kind": "jira", "base": "https://tracker.invalid"}),
            ("jira", "team/ENG", "issue", "ENG-7", "https://team.atlassian.net/browse/ENG-7",
             {"tenantProject": True}),
            ("forge", PROJECT, "pull request", "8", "https://code.invalid:8443/team/" + PROJECT + "/pulls/8",
             {"kind": "gitea", "base": "https://code.invalid:8443/team/api/v1/"}),
            ("forge", PROJECT, "issue", "7", "https://code.invalid/" + PROJECT + "/issues/7",
             {"kind": "forgejo", "base": "https://code.invalid"}),
        ]:
            with self.subTest(site=site):
                task, event, cfg = self.imported(site, project, kind, key, url)
                record_source(self.store, task, event, {**cfg, **settings})
                source = provenance(self.store, task)["source"]
                self.assertEqual((source["url"], source["project"], source["provider"]),
                                 (url, project, settings.get("kind", site.removeprefix("public-"))))

    def test_unsafe_unrelated_and_unsupported_links_never_leave_the_database(self):
        for url in ["http://github.com/" + PROJECT + "/issues/42",
                    "https://github.com.evil.invalid/" + PROJECT + "/issues/42",
                    "https://github.com@other.invalid/" + PROJECT + "/issues/42",
                    "https://user:password@github.com/" + PROJECT + "/issues/42",
                    "https://github.com/another/repo/issues/42", ROOT + "/issues/43", ROOT + "/pull/42",
                    ROOT + "/issues/42?token=secret", ROOT + "/issues/42#note", ROOT + "/issues/42\n",
                    "javascript:alert(1)"]:
            with self.subTest(url=url):
                task, event, cfg = self.imported(url=url)
                self.assertEqual(provenance(self.store, task)["source"]["url"], "")
                record_source(self.store, task, event, cfg)
                self.assertEqual(provenance(self.store, task)["source"]["url"], "")
        for site, project, key, url, extra in [
            ("git", "private-alias", "42", ROOT + "/issues/42", {}),
            ("unrecognized", PROJECT, "42", ROOT + "/issues/42", {}),
            ("github", "../repo", "42", "https://github.com/../repo/issues/42", {}),
            ("gitlab", PROJECT, "42", ROOT + "/issues/42", {}),
            ("github", PROJECT, "42", ROOT + "/issues/42", {"base": "https://other.invalid"}),
            ("gitea", PROJECT, "42", ROOT + "/issues/42", {"base": "https://user@github.com"}),
            ("jira", "ENG", "ENG-7", "https://u:p@tracker.invalid/browse/ENG-7",
             {"base": "https://u:p@tracker.invalid"}),
        ]:
            task, event, cfg = self.imported(site, project, "issue", key, url)
            record_source(self.store, task, event, {**cfg, **extra})
            source = provenance(self.store, task)["source"]
            self.assertEqual((source["url"], source["project"], source["id"]), ("", "", event["id"]))
        self.assertEqual(self.store.rows("SELECT * FROM task_sources WHERE url!=''"), [])


class DetailIntegration(unittest.TestCase):
    def test_activity_permission_and_conflict_replay(self):
        api = inputs.TaskInputs()
        self.addCleanup(api.doCleanups)
        api.setUp()
        draft = api.draft()
        with patch("hybridteam_workspace.app.record_source", wraps=record_source) as observe:
            created = api.post("tasks", draft, 201)
            self.assertEqual(api.post("tasks", draft, 201), created)
            self.assertEqual(observe.call_count, 1)
        path = "/api/tasks/" + created["metadata"]["name"]
        result = api.client.get(path).raise_for_status().json()["provenance"]
        self.assertEqual((result["binding"], result["state"]), ("studio", "current"))
        self.assertEqual(result["source"]["url"], "https://tracker.invalid/browse/ENG-7")
        with patch.object(Rancher, "permitted", return_value=False):
            self.assertNotIn("provenance", api.client.get(path).raise_for_status().json())
        api.fields["summary"] = "Newer import"
        api.sync()
        self.assertEqual(api.post("tasks", draft, 201), created)
        self.assertEqual(api.client.get(path).raise_for_status().json()["provenance"], dict(result, state="changed"))
