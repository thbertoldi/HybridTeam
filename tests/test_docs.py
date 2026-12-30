"""Offline documentation regressions and the current checkout."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import check_docs


class ProductDocsTest(unittest.TestCase):
    def test_checkout(self):
        self.assertEqual(check_docs.check(), [])

    def fixture(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        (root / "docs").mkdir()
        (root / "README.md").write_text("[Guide](docs/guide.md)\n")
        (root / "docs/guide.md").write_text(
            "[Metrics](usage.md#run-metrics) [Home](../README.md) [Web](https://example.org/)\n"
            "```sh\n# Example\n[Example](absent.md)\n```\n`[Example](absent.md)`\n"
        )
        (root / "docs/usage.md").write_text(
            "## Run metrics\n| `hybridteam_calls{agent}` | Calls |\n"
        )
        exporter = root / "workspace/hybridteam_workspace/metrics.py"
        exporter.parent.mkdir(parents=True)
        exporter.write_text('"# HELP hybridteam_calls Calls."\n')
        return root

    def test_linked_guide_with_examples_and_cycle(self):
        self.assertEqual(check_docs.check(self.fixture()), [])

    def test_workspace_links_and_illustrations(self):
        root = self.fixture()
        workspace = root / "workspace/README.md"
        (root / "README.md").write_text(
            "[Guide](docs/guide.md) [Studio](workspace/README.md)\n"
        )
        workspace.write_text(
            "[Install](../docs/guide.md#missing) ![Screen](../docs/images/ui.png)\n"
        )
        (root / "docs/images").mkdir()
        (root / "docs/images/ui.png").touch()
        (root / "docs/diagrams").mkdir()
        (root / "docs/diagrams/old.svg").touch()
        self.assertCountEqual(
            check_docs.check(root),
            [
                "workspace/README.md:1 missing heading ../docs/guide.md#missing",
                "docs/diagrams/old.svg has no link from a reachable guide",
            ],
        )

    def test_missing_link_anchor_and_orphan(self):
        root = self.fixture()
        (root / "docs/guide.md").write_text("[Image](old.png) [Usage](usage.md#old)\n")
        (root / "docs/notes.md").write_text("[Self](notes.md)\n")
        self.assertCountEqual(
            check_docs.check(root),
            [
                "docs/guide.md:1 invalid local link old.png",
                "docs/guide.md:1 missing heading usage.md#old",
                "docs/notes.md is unreachable from README.md",
            ],
        )

    def test_exporter_and_guide_diverge(self):
        root = self.fixture()
        (root / "docs/usage.md").write_text(
            "## Run metrics\n| `hybridteam_old` | Calls |\n"
        )
        self.assertCountEqual(
            check_docs.check(root),
            [
                "docs/usage.md is missing exported metric hybridteam_calls",
                "docs/usage.md describes unknown metric hybridteam_old",
            ],
        )

    def test_missing_guide_reports_both_broken_link_and_metric_check(self):
        root = self.fixture()
        (root / "docs/usage.md").unlink()
        self.assertCountEqual(
            check_docs.check(root),
            [
                "docs/guide.md:1 invalid local link usage.md#run-metrics",
                "Missing docs/usage.md",
            ],
        )


if __name__ == "__main__":
    unittest.main()
