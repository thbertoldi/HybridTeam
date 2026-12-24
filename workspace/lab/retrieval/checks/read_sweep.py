"""Secondary check. Appended to the read fixture by the replay runner."""

import unittest

from check import CALL, ITEM, read


class MoreCorrelation(unittest.TestCase):
    def test_preserve_qualified_call_and_reject_bad_siblings(self):
        # The adapter also records qualified tool names.
        other = {"id": "c2", "name": "project__read_ci_report"}
        proof = dict(ITEM, toolCallId="c2", receiptId="r2")
        for bad in (None, 0, [], {}, " ", "\t", True, 5, "e2", "e1 "):
            with self.subTest(bad=bad):
                noise = {"name": None, "id": bad}
                stale = dict(ITEM, modelChoice={"executionId": bad})
                self.assertEqual(
                    read(calls=[noise, CALL, other], evidence=[stale, proof]), ["r2"]
                )

    def test_duplicate_excludes_only_one_call(self):
        other = {"id": "c2", "name": "read_ci_report"}
        proof = dict(ITEM, toolCallId="c2", receiptId="r2")
        for duplicate in (
            {"id": "c1"},
            {"id": "c1", "name": "other"},
            dict(CALL, pending=True),
        ):
            with self.subTest(duplicate=duplicate):
                self.assertEqual(
                    read(calls=[other, CALL, duplicate], evidence=[ITEM, proof]), ["r2"]
                )
