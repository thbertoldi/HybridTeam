"""Synthetic, offline checks for the external skill review copy."""

import hashlib
import json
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
