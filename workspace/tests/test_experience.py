"""Project-scoped discovery reads the same Case revisions as the task controller."""

import os
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from hybridteam_workspace import experience, retrieval
from hybridteam_workspace.catalog import catalog_router
from hybridteam_workspace.component_review import CASE_GUARD
from hybridteam_workspace.retrieval_service import ProjectIndex

QUERY = "Report token usage by verdict"


def case():
    return {
        "metadata": {"name": "usage", "namespace": "project-a", "generation": 1,
                     "resourceVersion": "3", "uid": "item"},
        "spec": {"category": "Case", "displayName": "Usage by verdict", "enabled": True,
                 "version": "1", "reference": "private-reference", "description": "private narrative",
                 "settings": {"applicability": "Report token usage across deliveries.",
                              "counterexample": "Pricing and invoices", "testDetail": "private evidence"}},
        "status": {"decision": "Approved", "observedGeneration": 1, "approvedBy": "reviewer"},
    }


class Experience(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {}, clear=True))
        self.case = case()
        meta = {"name": CASE_GUARD, "uid": "guard", "generation": 1, "resourceVersion": "4"}
        self.policy = {
            "metadata": meta, "status": {"observedGeneration": 1},
            "spec": {"failurePolicy": "Fail", "validations": [{"expression": "check"}],
                     "matchConstraints": {"resourceRules": [{
                         "operations": ["UPDATE"], "apiGroups": ["hybridteam.local"], "apiVersions": ["v1alpha1"],
                         "resources": ["catalogentries", "catalogentries/status"],
                     }]}},
        }
        self.binding = {"metadata": meta, "spec": {"policyName": CASE_GUARD, "validationActions": ["Deny"]}}
        self.project = Mock(namespace="project-a", project="/project-a", apis="/apis")
        self.project.call.side_effect = self.read
        self.project.items.side_effect = lambda *args: [deepcopy(self.case)]
        self.app = FastAPI()
        session = lambda: {"token": "project-session", "owner": "reader"}
        experience.register_experience(self.app, self.project, session, None)
        self.app.include_router(catalog_router(self.project, session))
        self.client = self.enterContext(TestClient(self.app))

    def read(self, method, path, token):
        self.assertEqual((method, token), ("GET", "project-session"))
        if "validatingadmissionpolicies" in path:
            return self.policy
        if "validatingadmissionpolicybindings" in path:
            return self.binding
        self.assertEqual(path, "/project-a/catalogentries/usage")
        return self.case

    def ask(self, text=QUERY):
        return self.client.post("/api/experience/search", json={"text": text})

    def test_matching_case_is_a_citation_not_a_grant(self):
        with patch.object(experience, "search", wraps=retrieval.search) as rank:
            response = self.ask()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(rank.call_args.kwargs["project"], "project-a")
        self.assertNotIn("private", str(rank.call_args))
        self.assertNotIn("private", response.text)
        item, = response.json()["matches"]
        self.assertEqual((item["kind"], item["approvedBy"], item["generation"]), ("case", "reviewer", 1))
        self.assertFalse(self.ask(QUERY + " for invoices").json()["matches"])
        self.assertFalse(self.ask("Which permission is needed?").json()["matches"])

    def test_scope_and_current_review_required(self):
        for section, fields in (
            ("metadata", {"namespace": "another"}), ("metadata", {"deletionTimestamp": "now"}),
            ("metadata", {"generation": 2}), ("status", {"approvedBy": "system:controller"}),
            ("status", {"decision": "Rejected"}), ("spec", {"enabled": False}),
        ):
            self.case = case()
            self.case[section].update(fields)
            self.assertEqual(self.ask().json()["matches"], [])

    def test_access_review_guard_and_live_revision_rechecked_after_ranking(self):
        def mutate(change):
            def rank(*args, **kwargs):
                ranked = retrieval.search(*args, **kwargs)
                self.assertTrue(ranked["matches"])
                change()
                return ranked
            with patch.object(experience, "search", side_effect=rank):
                return self.ask()

        stale = mutate(lambda: self.case["metadata"].update(resourceVersion="new"))
        self.assertEqual(stale.json()["matches"], [])
        hidden = mutate(lambda: self.policy["status"].update(observedGeneration=0))
        self.assertEqual(hidden.status_code, 409)
        self.policy["status"].update(observedGeneration=1)
        denied = mutate(lambda: setattr(self.project.require, "side_effect", HTTPException(403, "revoked")))
        self.assertEqual(denied.status_code, 403)
        self.assertNotIn("Usage by verdict", denied.text)

    def test_compact_catalog_views_leave_out_content(self):
        self.project.items.side_effect = None
        agent = case()
        agent["spec"].update(category="Agent", displayName="Writer")
        self.project.items.return_value = [self.case, agent]
        for view, count in (("agents", 1), ("labels", 2)):
            response = self.client.get("/api/catalog?view=" + view)
            self.assertEqual(len(response.json()), count)
            self.assertNotIn("private", response.text)
            self.assertNotIn("counterexample", response.text)
        self.assertIn("private narrative", self.client.get("/api/catalog").text)

    def test_tentative_search_never_changes_automatic_suggestions_or_an_explicit_cutoff(self):
        encoder = Mock(dimensions=2, revision="test")
        encoder.name = "BAAI/bge-m3"
        encoder.encode.side_effect = lambda texts, query: [[0.6, 0.8] if query else [1, 0]]
        index = ProjectIndex(encoder, 0.625)
        doc = {"title": "Restore backup", "applies": "Check recovery in isolation.",
               "exception": "Pricing", "digest": "a" * 64}
        args = ("Can the database be recovered?", [doc], 1)
        self.assertFalse(index.search(*args)["matches"])
        found = index.search(*args, explore=True)
        self.assertEqual(found["matches"][0]["method"], "semantic")
        eligible, _ = retrieval.candidates(*args)
        with self.assertRaises(retrieval.Rejected):
            retrieval.checked(found, eligible, 1)
        self.assertEqual(retrieval.checked(found, eligible, 1, explore=True), found)
        with patch.dict(os.environ, {"HYBRIDTEAM_RETRIEVAL_MIN_SCORE": "0.625"}):
            self.assertFalse(index.search(*args, explore=True)["matches"])


if __name__ == "__main__":
    unittest.main()
