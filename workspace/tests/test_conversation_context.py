"""Offline checks of exactly what the owner can preview and share for clarification."""

import unittest
from copy import deepcopy

from hybridteam_workspace.evidence import review
from lab.conversation_context import private, sources

FIRST = "workspace/hybridteam_workspace/count.py"
SECOND = "charts/hybridteam-catalog/files/count.py"
PATCH = f"--- a/{FIRST}\n+++ b/{FIRST}\n@@ -1 +1 @@\n-count = 1\n+count = 0\n"
EXTRA = f"--- a/{SECOND}\n+++ b/{SECOND}\n@@ -1 +1 @@\n-old = True\n+old = False\n"


def task(acceptance, **run):
    return {
        "metadata": {"uid": "private-task", "generation": 1},
        "spec": {
            "request": "private-request", "requestedBy": "private-owner",
            "requirements": {"source": "brief", "materials": "private-materials"},
            "brief": {"outcome": "private-goal", "context": "private-context", "acceptance": acceptance},
        },
        "status": {
            "phase": "Succeeded", "observedGeneration": 1, "executionId": "private-execution",
            "plan": {
                "check": {"module": "test_counts", "dependencies": [{"path": "private-dependency"}]},
                "origin": {"url": "private-origin"}, "memoryReference": {"body": "private-reference"},
            },
            "run": {
                "executionId": "private-execution", "model": "private-model", "prompt": "private-prompt",
                "usage": {"inputTokens": 737373}, "skills": [{"instructions": "private-instructions"}],
                **run,
            },
            "evaluation": {"comment": "private-decision"}, "opinions": ["private-review"],
        },
    }


def document(text, **fields):
    return task(
        "Identify the batch.\nExplain the inspection.",
        document={
            "summary": "Intake procedure", "artifact": text,
            "limits": ["Inspector unconfirmed.", "No date set."],
            "reviewCriteria": ["Check the seal.", "Review the records."], **fields,
        },
        result="private-duplicate-rendering",
        checks=[{"label": name, "passed": True} for name in ("Confirmed inputs", "Document format", "Saved proposal")],
    )


class ConversationContext(unittest.TestCase):
    def test_free_text_privacy_indicators_allow_discussion_of_tokens_and_code(self):
        for text in ("token=example", "Bearer value", "Call (11) 98765-4321.", "123.456.789-00",
                     "https://example.invalid/path", "name@example.invalid", "/home/operator/customer"):
            with self.subTest(text=text):
                self.assertTrue(private(text))
        self.assertFalse(private("Does the @property change how token samples are counted?"))
        self.assertFalse(private(PATCH))

    def preview(self, current, report=None):
        report = report or review(current, None)
        before = deepcopy((current, report))
        rows = sources(current, report)
        self.assertEqual(rows, sources(*before))
        self.assertEqual((current, report), before)
        self.assertNotIn("private-", str(rows))
        self.assertNotIn("737373", str(rows))
        self.assertEqual(len(rows), len({row["id"] for row in rows}))
        for row in rows:
            self.assertEqual(set(row), {"id", "kind", "criterion", "title", "text"})
            self.assertTrue(all(isinstance(value, str) for value in row.values()))
            self.assertIn(row["kind"], ("summary", "criterion", "test", "patch", "diagram",
                                        "document", "limitation", "attachment"))
            self.assertIn(row["criterion"], ["", *(c["id"] for c in report["criteria"])])
        return {row["id"]: row for row in rows}

    def test_scoped_comparisons_are_distinct_from_module_result_and_author_suggestions(self):
        evidence = [
            {
                "criterion": cid, "change": "Change for " + cid, "verify": "Inspect " + cid,
                "limitation": "Only local " + cid, "originalPassed": before, "candidatePassed": after,
            }
            for cid, before, after in (("C1", False, True), ("C2", None, None), ("C3", True, True))
        ]
        diagram = {"title": "Count flow", "criterion": "C2", "steps": [
            {"label": "Read", "detail": "Find a sample", "alternative": "Missing sample"},
            {"label": "Count", "detail": "Include zero", "alternative": ""},
        ]}
        current = task(
            "Include zero.\nMissing data.\nPreserve totals.",
            result="Keep zero.\n\n```evidence-plan\nC1 | test | private-duplicate\n```\n\n```diff\n" + PATCH + EXTRA + "```",
            codeChange={"changedFiles": [FIRST, SECOND]},
            delivery={"evidence": evidence, "diagram": diagram, "suitePassed": True},
        )
        rows = self.preview(current)
        self.assertEqual(rows["summary"]["text"], "Keep zero.")
        for key, path, diff in (("patch-1", FIRST, PATCH), ("patch-2", SECOND, EXTRA)):
            self.assertEqual((rows[key]["criterion"], rows[key]["title"], rows[key]["text"]), ("", path, diff))
        self.assertEqual(rows["test-module"]["criterion"], "")
        self.assertIn("Original failed. Proposed version passed.", rows["test-C1"]["text"])
        self.assertIn("Original passed. Proposed version passed.", rows["test-C3"]["text"])
        self.assertIn("No automated comparison", rows["test-C2"]["text"])
        self.assertNotIn("passed", rows["test-C2"]["text"])
        self.assertIn("Author's suggested check — Inspect C2", rows["test-C2"]["text"])
        self.assertEqual(rows["limitation-C2"]["text"], "Only local C2")
        self.assertEqual(rows["diagram-C2"]["criterion"], "C2")
        self.assertIn("Alternative — Missing sample", rows["diagram-C2"]["text"])
        self.assertIn("Author", rows["diagram-C2"]["title"])
        for cid in ("C1", "C2", "C3"):
            self.assertEqual(rows[cid]["criterion"], cid)
        self.assertIn("Local check", rows["test-C1"]["text"])
        current["status"]["run"]["workerPool"] = "Kubernetes"
        cluster = self.preview(current)
        self.assertIn("Kubernetes test module", cluster["test-module"]["title"])
        self.assertIn("Kubernetes check", cluster["test-C1"]["text"])
        self.assertNotIn("Kubernetes check", cluster["test-C2"]["text"])

    def test_legacy_original_reproduced_the_failure_and_advice_is_separate(self):
        current = task(
            "Include zero.", result="Keep zero.\n\n```diff\n" + PATCH + "```",
            codeChange={"changedFiles": [FIRST]},
            checks=[
                {"label": "Original · test_counts", "passed": True, "observed": "Assertion failed"},
                {"label": "Candidate · test_counts", "passed": True, "observed": "Passed"},
            ],
        )
        report = review(current, None)
        report["proposals"] = [{"kind": "plan", "rows": [["C1", "test", "Compare counts."]]}]
        row = self.preview(current, report)["test-C1"]
        self.assertEqual(row["criterion"], "C1")
        self.assertIn("Original — Assertion failed", row["text"])
        self.assertIn("Proposed version — Passed", row["text"])
        self.assertIn("Author's suggested check — Compare counts.", row["text"])
        current["status"]["run"]["workerPool"] = "Kubernetes"
        self.assertIn("Kubernetes regression", self.preview(current, report)["test-C1"]["title"])
        current["spec"]["brief"]["acceptance"] += "\nCheck another input."
        self.assertEqual(self.preview(current)["test-module"]["criterion"], "")

    def test_complete_document_and_only_unique_review_passages(self):
        text = "Record the batch.\n" * 8000 + "Inspect the seal."
        current = document(text, criterionLinks=[
            {"criterion": "C1", "quote": "Record the batch."},
            {"criterion": "C2", "quote": "Inspect the seal."},
            {"criterion": "C3", "quote": "private-invalid"},
        ])
        rows = self.preview(current)
        self.assertEqual(rows["document"]["text"], text)
        self.assertNotIn("passage-C1", rows)
        self.assertEqual(rows["passage-C2"]["text"], "Inspect the seal.")
        self.assertEqual(rows["passage-C2"]["criterion"], "C2")
        self.assertIn("Document format — passed", rows["document-checks"]["text"])
        self.assertIn("still need review", rows["document-checks"]["text"])
        self.assertIn("No date set.", rows["document-limits"]["text"])
        self.assertIn("Review the records.", rows["document-limits"]["text"])
        current["status"]["run"]["workerPool"] = "Kubernetes"
        self.assertEqual(self.preview(current)["document-checks"]["title"], "Kubernetes integrity checks")
        self.assertEqual(rows["document-limits"]["criterion"], "")
        historical = self.preview(document("# C1 Identification\nRecord batch."))
        self.assertIn("Section", historical["passage-C1"]["title"])
        self.assertNotIn("passage-C2", historical)

    def test_owner_material_shares_only_observations_and_never_describes_images_or_fetches_links(self):
        current = document("Inspect the seal.")
        report = review(current, None)
        captures = {"before": "private-png", "after": "private-hash"}
        contents = [
            {"kind": "screenshots", **captures},
            {"kind": "test", "expected": "Intact", "observed": "Broken"},
            {"kind": "flow", "steps": ["Receive", "Inspect"]},
            {"kind": "measurement", "before": 15, "after": 22, "unit": "ms"},
            {"kind": "github-issue", "url": "https://github.com/private-project/issues/2"},
            {"kind": "lab", **captures, "scenario": "source-changed", "scope": "feature",
             "environment": "private-environment", "httpStatus": 200, "draftPreserved": False, "submissions": 1},
        ]
        report["items"] = [
            {"id": str(index) * 64, "criterion": "C2", "title": "private-title", "by": "private-person",
             "note": "private-note", "content": content}
            for index, content in enumerate(contents)
        ]
        rows = self.preview(current, report)
        items = [rows[item["id"]] for item in report["items"]]
        self.assertTrue(all(s["kind"] == "attachment" and s["criterion"] == "C2" for s in items))
        self.assertIn("images are excluded", items[0]["text"])
        self.assertIn("Observed — Broken", items[1]["text"])
        self.assertIn("Receive → Inspect", items[2]["text"])
        self.assertIn("22 ms", items[3]["text"])
        self.assertIn("unverified", items[4]["text"])
        self.assertIn("Reported HTTP 200", items[5]["text"])
        self.assertIn("images are excluded", items[5]["text"])

    def test_explicit_omission_also_covers_a_passage_inside_a_sensitive_value(self):
        current = document(
            "token=private-value", criterionLinks=[{"criterion": "C1", "quote": "private-value"}],
            summary="Contact private-person@example.invalid", limits=["Call +55 (11) 98765-4321."],
        )
        report = review(current, None)
        report["items"] = [{
            "id": "a" * 64, "criterion": "C2",
            "content": {"kind": "test", "expected": "Intact", "observed": "See https://private-host/path"},
        }]
        rows = self.preview(current, report)
        for key in ("document", "passage-C1", "summary", "document-limits", "a" * 64):
            self.assertIn("withheld", rows[key]["text"])
        self.assertIn("Review the records.", rows["document-limits"]["text"])

    def test_omission_of_contact_line_preserves_unrelated_text_and_links(self):
        current = document(
            "Identify the batch.\nContact private-name@example.invalid\nInspect the seal.",
            criterionLinks=[
                {"criterion": "C1", "quote": "private-name"},
                {"criterion": "C2", "quote": "Inspect the seal."},
            ],
        )
        rows = self.preview(current)
        self.assertIn("withheld", rows["document"]["text"])
        self.assertIn("Identify the batch.", rows["document"]["text"])
        self.assertIn("withheld", rows["passage-C1"]["text"])
        self.assertEqual(rows["passage-C2"]["text"], "Inspect the seal.")
