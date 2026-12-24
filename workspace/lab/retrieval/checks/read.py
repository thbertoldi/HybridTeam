"""Receipt attribution. Missing IDs cannot establish equality."""

import unittest

from hybridteam_workspace.delivery_inputs import project_reads

PLAN = {
    "components": [
        {
            "category": "KnowledgeSource",
            "name": "records",
            "settings": {"resource": "demo/ci", "record": "report"},
        }
    ]
}
CALL = {"id": "c1", "name": "read_ci_report"}
ITEM = {
    "operation": "read_ci_report",
    "httpStatus": 200,
    "outcome": "Allowed",
    "toolCallId": "c1",
    "receiptId": "r1",
    "uid": "resource",
    "resourceVersion": "1",
    "namespace": "demo",
    "resource": "ci",
    "sha256": "a" * 64,
    "modelChoice": {"executionId": "e1"},
}


def read(execution="e1", calls=None, evidence=None):
    run = {
        "executionId": execution,
        "toolCalls": [CALL] if calls is None else calls,
        "evidence": [ITEM] if evidence is None else evidence,
    }
    return [row["receipt"] for row in project_reads(PLAN, run, "report")]


class Correlation(unittest.TestCase):
    def test_match(self):
        self.assertEqual(read(), ["r1"])
        self.assertEqual(read(calls=[dict(CALL, pending=True)]), [])
        self.assertEqual(read(evidence=[dict(ITEM, httpStatus=403)]), [])
        self.assertEqual(read(evidence=[dict(ITEM, resource="other")]), [])
        self.assertEqual(read("different"), [])

    def test_missing_identity(self):
        for value in (None, "", "  ", 42, True):
            with self.subTest(value=value):
                self.assertEqual(
                    read(
                        value, evidence=[dict(ITEM, modelChoice={"executionId": value})]
                    ),
                    [],
                )
                self.assertEqual(
                    read(
                        calls=[dict(CALL, id=value)],
                        evidence=[dict(ITEM, toolCallId=value)],
                    ),
                    [],
                )

    def test_ambiguous(self):
        for second in (
            CALL,
            dict(CALL, pending=True),
            dict(CALL, name="something_else"),
        ):
            with self.subTest(second=second):
                self.assertEqual(read(calls=[CALL, second]), [])
        self.assertEqual(read(calls=[CALL, dict(CALL, id="c2")]), ["r1"])

    def test_malformed(self):
        try:
            self.assertEqual(
                read(
                    calls=[None, 1, dict(CALL, id=[]), CALL],
                    evidence=[
                        None,
                        False,
                        dict(ITEM, modelChoice=None),
                        dict(ITEM, toolCallId={}),
                        ITEM,
                    ],
                ),
                ["r1"],
            )
        except (TypeError, AttributeError, KeyError) as exc:
            self.fail(f"Malformed record interrupted processing: {type(exc).__name__}")
