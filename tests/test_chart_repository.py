"""Check the in-cluster Helm repository without installing its resources."""

import base64
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
RELEASES = ROOT / "deploy/ai-factory/releases"
sys.path.insert(0, str(ROOT / "tools"))
import serve_charts


class ChartRepositoryTest(unittest.TestCase):
    def assert_repository(self, items, legacy=()):
        config, = (obj for obj in items if obj["kind"] == "ConfigMap")
        files = {name: base64.b64decode(value) for name, value in config["binaryData"].items()}
        index = yaml.safe_load(files.pop("index.yaml"))["entries"]
        expected = set()
        for chart in ("hybridteam-catalog", "hybridteam-rancher"):
            version = yaml.safe_load((ROOT / "charts" / chart / "Chart.yaml").read_text())["version"]
            expected.add(f"{chart}-{version}.tgz")
        for version in legacy:
            archive = f"hybridteam-catalog-{version}.tgz"
            expected.add(archive)
            self.assertEqual(files[archive], (RELEASES / archive).read_bytes())
        self.assertEqual(set(files), expected)
        entries = [entry for versions in index.values() for entry in versions]
        self.assertCountEqual([entry["urls"] for entry in entries], [[name] for name in expected])
        for entry in entries:
            self.assertEqual(entry["digest"], hashlib.sha256(files[entry["urls"][0]]).hexdigest())

    def test_default_repository_with_and_without_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            distribution = Path(tmp)
            (distribution / "charts").symlink_to(ROOT / "charts")
            for root in (ROOT, distribution):
                with self.subTest(root=root), patch.object(serve_charts, "ROOT", root), tempfile.TemporaryDirectory() as repo:
                    items = serve_charts.resources(Path(repo), helm=os.environ.get("HELM", "helm"))
                    self.assert_repository(items)

    @unittest.skipUnless(any(RELEASES.glob("*.tgz")), "CI distribution omits historical archives")
    def test_only_requested_catalogs_are_added(self):
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "tools/serve_charts.py"),
             "--legacy-catalog", "0.3.8", "--legacy-catalog", "0.1.0"],
            check=True, capture_output=True, text=True, timeout=60,
        )
        self.assert_repository(json.loads(result.stdout)["items"], legacy=("0.3.8", "0.1.0"))

    def test_reused_directory_cannot_publish_leftover_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            leftover = repo / "unrelated.txt"
            leftover.write_bytes(b"private")
            with self.assertRaises(ValueError):
                serve_charts.resources(repo)
            self.assertEqual(list(repo.iterdir()), [leftover])
            self.assertEqual(leftover.read_bytes(), b"private")

    def test_invalid_missing_and_linked_archives_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(serve_charts, "ROOT", Path(tmp)):
            releases = Path(tmp) / "deploy/ai-factory/releases"
            releases.mkdir(parents=True)
            target = Path(tmp) / "other.tgz"
            target.write_bytes(b"unrelated")
            (releases / "hybridteam-catalog-0.3.8.tgz").symlink_to(target)
            repo = Path(tmp) / "repo"
            repo.mkdir()
            for version in ("../0.3.8", "0.3.*", "0.3.8.tgz", "0.1.0", "0.3.8"):
                with self.subTest(version=version), self.assertRaises(ValueError):
                    serve_charts.resources(repo, legacy_catalogs=(version,))
                self.assertEqual(list(repo.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
