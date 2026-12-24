"""Exercise experiment boundaries without a database server, model or operator account."""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from lab.retrieval import delivery
from lab.retrieval.verify_delivery import merge_candidates, restore

worker = delivery.worker


class DeliveryTrialTest(unittest.TestCase):
    def setUp(self):
        self.config = json.loads((delivery.HERE / "delivery.json").read_text())
        self.project = SimpleNamespace(
            project=object(),
            db=object(),
            gates={},
            docs={"a": SimpleNamespace(digest="a", key="topic")},
            retrieve=Mock(return_value=["topic", "other"]),
        )
        task = {
            "metadata": {"name": "read"},
            "spec": {
                "request": "Check the receipt",
                "brief": {"outcome": "Trace the call"},
                "requirements": {"materials": "Git"},
            },
            "status": {
                "plan": {
                    "components": [],
                    "baseCommit": "b" * 40,
                    "sourceFiles": [{"path": "target.py"}],
                }
            },
        }
        self.job = worker.Job(task, "count = 1\n", "check", "")
        self.job.prompt = worker.request(task, self.job.source)
        task["status"]["plan"]["promptSha256"] = worker.sha(self.job.prompt)

    def test_off_and_empty_retrieval_give_the_same_prompt(self):
        off, offers = delivery.plan_one(self.project, self.job, "read", "off")
        self.assertEqual(offers, [])
        self.project.retrieve.assert_not_called()
        self.project.retrieve.return_value = []
        empty, _ = delivery.plan_one(self.project, self.job, "read", "current")
        self.assertEqual(off.prompt, empty.prompt)
        self.assertEqual(off.task["status"], empty.task["status"])
        self.assertNotIn("referenceDigest", empty.task["spec"])

    def test_same_first_revision_gives_identical_input_and_preserves_template(self):
        with patch.object(
            delivery.memory, "reference", return_value={"digest": "a", "name": "topic"}
        ) as resolve:
            selected = [
                delivery.plan_one(self.project, self.job, "read", arm)[0]
                for arm in ("current", "vector")
            ]
            resolve.assert_called_with(self.project.project, self.project.db, "a")
        self.assertEqual(selected[0].prompt, selected[1].prompt)
        self.assertNotEqual(selected[0].prompt, self.job.prompt)
        self.assertEqual(selected[0].task["spec"]["referenceDigest"], "a")
        self.assertNotIn("referenceDigest", self.job.task["spec"])

    def test_duplicate_comparison_stops_before_preparing_a_task(self):
        self.config["order"][0] = self.config["order"][1]
        with (
            patch.object(delivery, "assignment") as prepare,
            self.assertRaises(ValueError),
        ):
            delivery.build(self.project, {}, self.config)
        prepare.assert_not_called()

    def test_dispatch_requires_matching_digest_fresh_directory_and_current_reference(
        self,
    ):
        plan = {"prepared": "example"}
        self.job.task["spec"]["referenceDigest"] = "a"
        self.job.task["status"]["plan"]["memoryReference"] = {"digest": "a"}
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.object(delivery, "build", return_value=(plan, [self.job])),
            patch.object(
                delivery.subprocess, "check_output", return_value=worker.CLI_VERSION
            ),
            patch.object(delivery.memory, "reference", return_value=None),
            patch.object(worker, "dispatch") as dispatch,
        ):
            out = Path(tmp) / "batch"
            fingerprint = delivery.compare(self.project, {}, None, None)["planSha256"]
            with self.assertRaisesRegex(ValueError, "digest"):
                delivery.compare(self.project, {}, "incorrect", out)
            with self.assertRaisesRegex(ValueError, "fresh"):
                delivery.compare(self.project, {}, fingerprint, Path(tmp))
            self.assertFalse(out.exists())
            with self.assertRaisesRegex(ValueError, "revision changed"):
                delivery.compare(self.project, {}, fingerprint, out)
            dispatch.assert_not_called()

    def test_three_way_merge_distinguishes_context_changes_and_conflicts(self):
        base = "one\ntwo\nthree\n"
        first = "1\ntwo\nthree\n"
        self.assertEqual(merge_candidates(first, base, "one\ntwo\n3\n"), "1\ntwo\n3\n")
        self.assertIsNone(merge_candidates(first, base, "another\ntwo\nthree\n"))

    def test_reconstruction_rejects_extra_patch_and_preserves_newline(self):
        before, after = "count = 1\n", "count = 2\n"
        path = "workspace/hybridteam_workspace/target.py"
        delta = worker.unified_patch(path, before, after)
        self.assertEqual(restore(path, before, delta), after)
        with self.assertRaisesRegex(ValueError, "Unexpected diff"):
            restore(
                path, before, delta + worker.unified_patch("other.py", before, after)
            )
