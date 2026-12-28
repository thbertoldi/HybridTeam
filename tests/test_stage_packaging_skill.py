"""Synthetic, offline checks for the external skill review copy."""

import hashlib
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools import stage_packaging_skill as stage


class PackagingReviewTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.source = self.root / "source"
        self.out = self.root / "review"
        entries = {
            "LICENSE": b"fixture",
            "README.md": b"guide",
            "skills/opensuse-packaging/SKILL.md": "Review ä".encode(),
            "skills/opensuse-packaging/scripts/sample": b"#!/bin/sh\nexit 1\n",
        }
        for key, data in entries.items():
            path = self.source / key
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.script = self.source / stage.SKILL / "scripts/sample"
        self.script.chmod(0o755)
        manifest = {k: hashlib.sha256(v).hexdigest() for k, v in entries.items()}
        digest = hashlib.sha256(
            json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        )
        self.enterContext(patch.object(stage, "EXPECTED", digest.hexdigest()))

    def test_check_and_copy_without_execution_or_overwrite(self):
        (self.source / "other").write_text("Outside the distribution")
        report = stage.check(self.source, self.out)
        self.assertEqual(report["skillFiles"], 2)
        self.assertEqual(report["entryCharacters"], 8)
        self.assertEqual(stage.check(self.out), report)
        self.assertFalse((self.out / "other").exists())
        self.assertEqual(
            (self.out / stage.SKILL / "scripts/sample").stat().st_mode & 0o777, 0o600
        )
        with self.assertRaises(FileExistsError):
            stage.check(self.source, self.out)

    def test_modified_script_extra_reference_and_missing_license_fail_before_copy(self):
        extra = self.source / stage.SKILL / "new"
        extra.write_text("Extra instructions")
        with self.assertRaises(ValueError):
            stage.check(self.source, self.out)
        extra.unlink()
        script = self.script.read_bytes()
        self.script.write_bytes(script + b"changed")
        with self.assertRaises(ValueError):
            stage.check(self.source, self.out)
        self.script.write_bytes(script)
        (self.source / "LICENSE").unlink()
        with self.assertRaises(ValueError):
            stage.check(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_link_to_identical_content_is_refused(self):
        other = self.script.rename(self.root / "elsewhere")
        self.script.symlink_to(other)
        with self.assertRaisesRegex(ValueError, "link"):
            stage.check(self.source, self.out)
        self.assertFalse(self.out.exists())

    def test_candidate_diff_lists_all_files_and_changes_never_replace_the_pin(self):
        candidate = self.root / "candidate"
        shutil.copytree(self.source, candidate)
        self.assertEqual(stage.compare(self.source, candidate)["changes"], [])
        (candidate / "LICENSE").unlink()
        (candidate / "README.md").write_text("Edited")
        (candidate / stage.SKILL / "scripts/sample").write_text("private text")
        (candidate / stage.SKILL / "SKILL.md").write_text("Edited")
        (candidate / stage.SKILL / "entry").write_text("#!/bin/sh\n")
        (candidate / stage.SKILL / "agents").mkdir()
        (candidate / stage.SKILL / "agents/delegate.md").write_text("Instructions")
        result = stage.compare(self.source, candidate)
        self.assertIsNone(result["catalogImpact"])
        self.assertNotIn("private text", json.dumps(result))
        self.assertNotEqual(result["candidateManifestSha256"], stage.EXPECTED)
        self.assertEqual(
            [
                (item["path"], item["change"], item["executionSensitive"])
                for item in result["changes"]
            ],
            [
                ("LICENSE", "removed", False),
                ("README.md", "modified", False),
                ("skills/opensuse-packaging/SKILL.md", "modified", True),
                ("skills/opensuse-packaging/agents/delegate.md", "added", True),
                ("skills/opensuse-packaging/entry", "added", True),
                ("skills/opensuse-packaging/scripts/sample", "modified", True),
            ],
        )
        with self.assertRaises(ValueError):
            stage.check(candidate, self.out)
        self.assertFalse(self.out.exists())
        with self.assertRaises(ValueError):
            stage.compare(candidate, self.source)

    def test_recheck_detects_mode_only_and_content_drift_before_handoff(self):
        stage.check(self.source, self.out)
        candidate = self.root / "candidate"
        shutil.copytree(self.out, candidate)
        stage.check(candidate, check_copy=True)
        target = candidate / stage.SKILL / "scripts/sample"
        target.chmod(0o700)
        result = stage.compare(self.out, candidate)
        self.assertEqual(result["candidateManifestSha256"], stage.EXPECTED)
        (change,) = result["changes"]
        self.assertTrue(change["executionSensitive"])
        self.assertEqual(change["change"], "mode-only")
        with self.assertRaisesRegex(ValueError, "Executable"):
            stage.check(candidate, check_copy=True)
        target.chmod(0o600)
        target.write_text("Changed")
        with self.assertRaisesRegex(ValueError, "pinned"):
            stage.check(candidate, check_copy=True)
        target.unlink()
        target.symlink_to(self.script)
        with self.assertRaisesRegex(ValueError, "link"):
            stage.compare(self.out, candidate)

    def test_catalog_counts_citations_separately_from_exact_project_pins(self):
        catalog = self.root / "export.json"

        def record(name, category, namespace="alpha", **fields):
            return {
                "kind": "CatalogEntry",
                "metadata": {"name": name, "namespace": namespace},
                "spec": {"category": category, "version": "2.0", **fields},
            }

        pins = {"components": ["upstream"], "componentVersions": {"upstream": "2.0"}}
        entries = [
            record("upstream", "Skill", reference="sha256:" + stage.EXPECTED),
            record(
                "plan",
                "Skill",
                reference="fixture",
                settings={"instructions": "See " + stage.REVISION},
            ),
            record("reviewer", "Agent", **pins),
            record("elsewhere", "Agent", "beta", **pins),
            record(
                "stale",
                "Agent",
                components=["upstream"],
                componentVersions={"upstream": "1.0"},
            ),
            record("missing", "Agent", componentVersions={"upstream": "2.0"}),
            record(
                "planner",
                "Agent",
                components=["plan"],
                componentVersions={"plan": "2.0"},
            ),
        ]
        catalog.write_text(json.dumps({"kind": "List", "items": entries}))
        result = stage.compare(self.source, self.source, [catalog])["catalogImpact"]
        self.assertEqual([s["name"] for s in result["sourceCitations"]], ["plan"])
        self.assertEqual([s["name"] for s in result["packageSkills"]], ["upstream"])
        self.assertEqual([s["agent"] for s in result["profilePins"]], ["reviewer"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            stage.compare(self.source, self.source, [catalog, catalog])

    def test_cli_emits_review_json_but_exits_nonzero_for_changed_candidate(self):
        stage.check(self.source, self.out)
        with (
            patch.object(
                sys, "argv", ["stage", str(self.source), "--compare", str(self.out)]
            ),
            patch("sys.stdout", new_callable=io.StringIO) as output,
            self.assertRaises(SystemExit) as exit_code,
        ):
            stage.main()
        self.assertEqual(exit_code.exception.code, 1)
        self.assertEqual(
            json.loads(output.getvalue())["changes"][0]["change"], "mode-only"
        )
