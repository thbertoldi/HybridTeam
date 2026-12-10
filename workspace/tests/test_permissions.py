"""Project role assignment and catalog revision boundaries."""

import unittest
from copy import deepcopy
from unittest.mock import Mock

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace.component_review import component_catalog
from hybridteam_workspace.permissions import RBAC, register_access


class ProjectAccess(unittest.TestCase):
    def setUp(self):
        self.app = FastAPI()
        self.rancher = Mock(namespace="engineering", apis="/k8s/clusters/demo/apis")
        self.token = "project-test-session"
        self.rancher.permitted.return_value = True
        self.binding = {
            "metadata": {
                "name": "hybridteam-members-reviewer",
                "namespace": "engineering",
                "uid": "existing-binding",
                "resourceVersion": "21",
            },
            "roleRef": {"apiGroup": RBAC, "kind": "ClusterRole", "name": "hybridteam-catalog-reviewer"},
            "subjects": [{"apiGroup": RBAC, "kind": "User", "name": "existing-person"}],
        }
        self.url = "/k8s/clusters/demo/apis/rbac.authorization.k8s.io/v1/namespaces/engineering/rolebindings/hybridteam-members-reviewer"

        def kube(method, url, token, body=None, patch=False):
            self.assertEqual(url, self.url)
            self.assertEqual(token, self.token)
            if method == "PATCH":
                self.assertTrue(patch)
                self.assertEqual(
                    body["metadata"],
                    {
                        "uid": "existing-binding",
                        "resourceVersion": self.binding["metadata"]["resourceVersion"],
                    },
                )
                self.binding["subjects"] = body["subjects"]
                self.binding["metadata"]["resourceVersion"] = str(
                    int(self.binding["metadata"]["resourceVersion"]) + 1
                )
            return deepcopy(self.binding)

        self.rancher.call.side_effect = kube
        register_access(
            self.app,
            self.rancher,
            lambda: {"owner": "member-manager", "token": self.token},
            "hybridteam-catalog",
        )
        self.client = TestClient(self.app)
        self.change = {
            "uid": "existing-binding",
            "revision": "21",
            "username": "new-person",
            "assigned": True,
        }

    def submit(self, **changes):
        return self.client.post("/api/access/reviewer", json={**self.change, **changes})

    def test_grant_and_remove_using_the_same_project_session(self):
        self.assertEqual(self.submit().status_code, 200)
        self.assertEqual([u["name"] for u in self.binding["subjects"]], ["existing-person", "new-person"])
        self.assertEqual(self.submit(revision="22", assigned=False).status_code, 200)
        self.assertEqual([u["name"] for u in self.binding["subjects"]], ["existing-person"])
        self.rancher.permitted.assert_called_with(
            self.token, "patch", "rolebindings", "hybridteam-members-reviewer", RBAC
        )

    def test_already_assigned_is_idempotent(self):
        self.assertEqual(self.submit(username="existing-person").status_code, 200)
        self.rancher.call.assert_called_once_with("GET", self.url, self.token)

    def test_stale_or_replaced_binding_conflicts_and_changed_role_ref_is_refused(self):
        for kwargs in ({"revision": "19"}, {"uid": "previous-uid"}):
            with self.subTest(kwargs=kwargs):
                self.assertEqual(self.submit(**kwargs).status_code, 409)
        self.binding["roleRef"]["name"] = "cluster-admin"
        self.assertEqual(self.submit().status_code, 409)
        self.assertTrue(all(c.args[0] == "GET" for c in self.rancher.call.call_args_list))

    def test_direct_access_is_checked_again_by_the_destination(self):
        self.rancher.permitted.return_value = False
        self.assertEqual(self.submit().status_code, 403)
        self.rancher.call.assert_not_called()
        self.rancher.permitted.return_value = True
        self.rancher.call.side_effect = [
            self.binding,
            HTTPException(403, "Kubernetes denied the role grant."),
        ]
        self.assertEqual(self.submit().status_code, 403)

    def test_no_other_scope_or_subject_kind_can_be_supplied(self):
        self.assertEqual(self.client.post("/api/access/admin", json=self.change).status_code, 404)
        self.assertEqual(self.submit(namespace="other").status_code, 422)
        self.assertEqual(self.submit(username="system:serviceaccount:engineering:workflow").status_code, 422)
        self.rancher.call.assert_not_called()

    def test_reader_sees_own_effective_access_and_no_managed_membership(self):
        self.rancher.permitted.side_effect = lambda token, verb, obj, *args, **kwargs: (
            obj == "catalogentries" and verb == "list"
        )
        self.rancher.manages_sources.return_value = False
        view = self.client.get("/api/access")
        self.assertEqual(view.status_code, 200)
        result = view.json()
        self.assertEqual(result["identity"], "member-manager")
        self.assertTrue(result["effective"]["Read catalog"])
        self.assertFalse(result["effective"]["Review catalog revisions"])
        self.assertTrue(all("users" not in r and not r["canEdit"] for r in result["roles"]))
        self.rancher.call.assert_not_called()


class CatalogEligibility(unittest.TestCase):
    def setUp(self):
        self.entry = {
            "metadata": {
                "name": "write-guide",
                "namespace": "engineering",
                "generation": 2,
                "uid": "skill-uid",
            },
            "spec": {
                "category": "Skill",
                "version": "1.1",
                "enabled": True,
                "capabilities": ["a", "b"],
                "settings": {"instructions": "Write the guide."},
            },
        }

    def eligible(self, baseline=None, guard=True):
        catalog = component_catalog({"write-guide": self.entry}, "engineering", baseline or {}, guard)
        return bool(catalog)

    def test_only_exact_unmodified_blueprint_spec_runs_without_human_review(self):
        baseline = {"write-guide": deepcopy(self.entry["spec"])}
        self.assertTrue(self.eligible(baseline, guard=False))
        self.entry["spec"]["capabilities"].reverse()
        self.assertTrue(self.eligible(baseline))
        self.entry["spec"]["settings"]["instructions"] = "Revised instructions"
        self.entry["metadata"]["labels"] = {"app.kubernetes.io/managed-by": "Helm"}
        self.assertFalse(self.eligible(baseline))

    def test_new_skill_needs_review_for_current_generation_and_an_active_guard(self):
        self.entry["spec"]["reviewRequired"] = True
        self.assertFalse(self.eligible())
        review = {"decision": "Approved", "approvedBy": "fixture-reviewer", "observedGeneration": 2}
        self.entry["status"] = review.copy()
        self.assertTrue(self.eligible())
        self.assertFalse(self.eligible(guard=False))
        for edit in (
            {"observedGeneration": 1},
            {"decision": "Rejected"},
            {"approvedBy": "system:controller"},
        ):
            with self.subTest(edit=edit):
                self.entry["status"] = {**review, **edit}
                self.assertFalse(self.eligible())
        self.entry["status"] = review
        self.entry["spec"].pop("reviewRequired")
        self.assertFalse(self.eligible())

    def test_disabled_wrong_namespace_or_deleted_entries_cannot_supply_skills(self):
        baseline = {"write-guide": deepcopy(self.entry["spec"])}
        self.entry["metadata"]["namespace"] = "other"
        self.assertFalse(self.eligible(baseline))
        self.entry["metadata"]["namespace"] = "engineering"
        self.entry["metadata"]["deletionTimestamp"] = "2026-01-01T00:00:00Z"
        self.assertFalse(self.eligible(baseline))
        del self.entry["metadata"]["deletionTimestamp"]
        self.entry["spec"]["enabled"] = False
        self.assertFalse(self.eligible(baseline))
