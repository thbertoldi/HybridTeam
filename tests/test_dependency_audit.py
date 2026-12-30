"""Exercise lock policy and fail-closed checks without installing dependencies or using the network."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import dependency_audit as audit


class TemporaryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name).resolve()


class InventoryTest(TemporaryTest):
    def setUp(self):
        super().setUp()
        self.root = self.tmp / "repo"
        for directory, names in [
            ("workspace", ("pyproject.toml", "uv.lock")),
            *[(d, ("package.json", "package-lock.json")) for d in audit.SCRIPTS],
            *[(d, ("requirements.in", lock)) for d, lock in audit.PIP.items()],
        ]:
            (self.root / directory).mkdir(parents=True, exist_ok=True)
            for filename in names:
                shutil.copy(audit.ROOT / directory / filename, self.root / directory)

    def check(self, message, files=b""):
        with (
            patch.object(subprocess, "check_output", return_value=files),
            self.assertRaisesRegex(audit.AuditError, message),
        ):
            audit.inventory(self.root, self.tmp / "locks")

    def test_checkout_includes_all_five_locks(self):
        inventory = audit.inventory(audit.ROOT, self.tmp)
        self.assertEqual(
            {name for name, _ in inventory.values()},
            {
                "workspace/uv.lock",
                "workspace/ui/package-lock.json",
                "tests/rancher-ui/package-lock.json",
                "deploy/retrieval/requirements.lock",
                "workspace/lab/retrieval/requirements.txt",
            },
        )
        self.assertTrue(all(packages for _, packages in inventory.values()))
        self.assertTrue((self.tmp / "deploy/retrieval/requirements.txt").is_file())

    def test_new_manifest_needs_coverage(self):
        self.check("Uncovered", b"another/pyproject.toml\0")

    def test_no_linked_lock(self):
        lock = self.root / "workspace/uv.lock"
        lock.unlink()
        lock.symlink_to(audit.ROOT / "workspace/uv.lock")
        self.check("linked")

    def test_root_and_transitive_scripts_need_review(self):
        manifest = self.root / "workspace/ui/package.json"
        original = manifest.read_text()
        data = json.loads(original)
        data["scripts"]["preinstall"] = "unexpected"
        manifest.write_text(json.dumps(data))
        self.check("scripts")
        manifest.write_text(original)
        lock = self.root / "workspace/ui/package-lock.json"
        data = json.loads(lock.read_text())
        data["packages"]["node_modules/esbuild"]["hasInstallScript"] = False
        lock.write_text(json.dumps(data))
        self.check("install scripts")

    def test_npm_lock_source_integrity_and_direct_versions(self):
        lock = self.root / "workspace/ui/package-lock.json"
        original = lock.read_text()
        for key, value, message in [
            ("integrity", "sha1-abc", "integrity"),
            ("resolved", "file:/tmp/archive", "registry"),
            ("version", "1.2.3", "direct pins"),
            ("hasInstallScript", True, "install scripts"),
        ]:
            with self.subTest(key=key):
                data = json.loads(original)
                data["packages"]["node_modules/vue"][key] = value
                lock.write_text(json.dumps(data))
                self.check(message)

    def test_ambiguous_json_is_rejected(self):
        with self.assertRaises(audit.AuditError):
            json.loads('{"scripts":1,"scripts":2}', object_pairs_hook=audit.unique_keys)

    def test_requirements_have_hashes_and_match_direct_inputs(self):
        for text in ("", "abc==1.0", "abc==1.0 --hash=sha256:bad", "-r elsewhere.txt", "abc>=1.0"):
            with self.subTest(text=text), self.assertRaises(audit.AuditError):
                audit.requirements(text, hashed=True)
        (self.root / "deploy/retrieval/requirements.in").write_text("missing==1.2.3\n")
        self.check("Stale")

    def test_uv_registry_hash_and_manifest_drift(self):
        lock = self.root / "workspace/uv.lock"
        original = lock.read_text()
        for previous, replacement, message in [
            ("https://pypi.org/simple", "https://example.invalid", "registry"),
            ("sha256:", "sha1:", "artifact"),
            ("[package.metadata.requires-dev]", "[package.metadata.unused]", "groups"),
        ]:
            with self.subTest(previous=previous):
                lock.write_text(original.replace(previous, replacement, 1))
                self.check(message)


class DatabaseTest(TemporaryTest):
    def archive(self, ids=("MAL-1", "GHSA-1")):
        path = self.tmp / "all.zip"
        with zipfile.ZipFile(path, "w") as file:
            for key in ids:
                row = {"id": key, "affected": [{"package": {"ecosystem": "PyPI"}}]}
                file.writestr(key + ".json", json.dumps(row))
        return path

    def test_wrong_ecosystem_stale_or_incomplete_feed(self):
        path = self.archive()
        audit.check_database(path, "PyPI")
        with self.assertRaisesRegex(audit.AuditError, "Unexpected"):
            audit.check_database(path, "npm")
        os.utime(path, (0, 0))
        with self.assertRaisesRegex(audit.AuditError, "stale"):
            audit.check_database(path, "PyPI")
        with self.assertRaisesRegex(audit.AuditError, "Missing MAL"):
            audit.check_database(self.archive(("GHSA-1",)), "PyPI")

    def test_corrupt_archive(self):
        path = self.archive()
        path.write_bytes(path.read_bytes()[:-40])
        with self.assertRaises(zipfile.BadZipFile):
            audit.check_database(path, "PyPI")

    def test_wrong_binary_is_never_run(self):
        (self.tmp / "osv-scanner").write_bytes(b"corrupt")
        with patch.object(subprocess, "run") as run, self.assertRaisesRegex(audit.AuditError, "checksum"):
            audit.scan(self.tmp, self.tmp, {})
        run.assert_not_called()

    def test_download_error_blocks_without_leaking_details_or_scanning(self):
        error = StringIO()
        with (
            patch.object(audit, "urlopen", side_effect=OSError("omit-me")),
            patch.object(audit, "scan") as scan,
            redirect_stderr(error),
        ):
            self.assertEqual(audit.main([]), 2)
        scan.assert_not_called()
        self.assertNotIn("omit-me", error.getvalue())


class ReportTest(unittest.TestCase):
    def setUp(self):
        self.expected = {Path("/lock"): ("source", {("npm", "a", "1.0.0")})}
        self.row = {"package": {"name": "a", "version": "1.0.0", "ecosystem": "npm"}}
        self.result = {"source": {"path": "/lock"}, "packages": [self.row]}

    def parse(self, status, results, stderr=""):
        data = json.dumps({"results": results})
        process = subprocess.CompletedProcess([], status, data, stderr)
        return audit.findings(process, self.expected)

    def test_known_malware_and_vulnerabilities(self):
        self.assertEqual(self.parse(0, [self.result]), [])
        self.row["vulnerabilities"] = [{"id": "MAL-1"}, {"id": "GHSA-1"}]
        self.assertEqual([alert[-1] for alert in self.parse(1, [self.result])], ["GHSA-1", "MAL-1"])
        with self.assertRaises(audit.AuditError):
            self.parse(0, [self.result])

    def test_database_error_or_partial_report_cannot_pass(self):
        for status, results, stderr in [
            (127, [self.result], ""),
            (1, [self.result], ""),
            (0, [self.result], "scanner error"),
            (0, [], ""),
            (0, [self.result, self.result], ""),
            (0, [dict(self.result, packages=[])], ""),
        ]:
            with self.subTest(status=status, results=results), self.assertRaises(audit.AuditError):
                self.parse(status, results, stderr)
        self.row["package"]["version"] = "2.0.0"
        with self.assertRaisesRegex(audit.AuditError, "coverage"):
            self.parse(0, [self.result])


if __name__ == "__main__":
    unittest.main()
