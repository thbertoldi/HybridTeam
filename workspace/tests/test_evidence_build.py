"""Offline checks of the committed inputs and the packaged Node entrypoint."""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
from evidence_build import git, prepare_studio
from evidence_job import TrialError, read_record


class EvidenceBuildTest(unittest.TestCase):
    def test_only_the_selected_full_head_can_be_built(self):
        with patch("evidence_build.git", return_value=b"a" * 40 + b"\n") as command:
            for revision in ("HEAD", "a" * 7, "b" * 40):
                with self.subTest(revision), self.assertRaises(TrialError):
                    prepare_studio(ROOT, revision, None)
            self.assertTrue(all(call.args[1] == "rev-parse" for call in command.call_args_list))

    @unittest.skipUnless(
        (ROOT / ".git").exists()
        and shutil.which("npm")
        and shutil.which("node")
        and (ROOT / "workspace/ui/node_modules/vite").exists()
        and (ROOT / "tests/rancher-ui/node_modules/playwright").exists(),
        "Requires the local Git checkout and installed Studio build dependencies.",
    )
    def test_stage_and_dispatch_rebuild_the_same_commit_without_worktree_sources(self):
        revision = git(ROOT, "rev-parse", "HEAD").decode().strip()
        temp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        checkout = temp / "checkout"
        for path in ("workspace/ui/node_modules", "tests/rancher-ui/node_modules"):
            (checkout / path).parent.mkdir(parents=True)
            (checkout / path).symlink_to(ROOT / path)
        (checkout / "workspace/ui/index.html").write_text("uncommitted UI")
        external = temp / "outside"
        external.mkdir()
        (external / "index.html").write_text("unrelated build")
        with (
            patch("evidence_build.git", side_effect=lambda _, *args: git(ROOT, *args)),
            patch.dict(os.environ, HT_STUDIO_DIST=str(external), HT_STATIC=str(external)),
        ):
            source = prepare_studio(checkout, revision, temp / "one")
            self.assertEqual(source, prepare_studio(checkout, revision, temp / "two"))
        self.assertEqual(source["revision"], revision)
        self.assertEqual(source, json.loads((temp / "one/lab/runner-source.json").read_text()))
        index = (temp / "one/ui/dist/index.html").read_text()
        self.assertNotIn("uncommitted UI", index)
        self.assertNotIn("unrelated build", index)
        self.assertEqual(
            source["entrypointSHA256"],
            hashlib.sha256(
                git(ROOT, "cat-file", "blob", revision + ":workspace/lab/runner-job.cjs")
            ).hexdigest(),
        )
        for path in ("tools/draft_case.py", "charts/hybridteam-catalog/files/component_review.py",
                     "charts/hybridteam-catalog/files/task_scope.py"):
            file = temp / "one/hybridteam_workspace" / Path(path).name
            self.assertFalse(file.is_symlink())
            self.assertEqual(file.read_bytes(), git(ROOT, "cat-file", "blob", revision + ":" + path))

    @unittest.skipUnless(shutil.which("node"), "Requires Node to run the packaged entrypoint.")
    def test_entrypoint_checks_packaged_bytes_and_reports_its_own_revision(self):
        workspace = Path(self.enterContext(tempfile.TemporaryDirectory()))
        lab = workspace / "lab"
        lab.mkdir()
        (workspace / "hybridteam_workspace").mkdir()
        (workspace / "ui/dist/assets").mkdir(parents=True)
        index = workspace / "ui/dist/index.html"
        index.write_text("test UI")
        for file in ("runner-job.cjs", "evidence-lab.cjs", "source_fixture.py"):
            shutil.copyfile(ROOT / "workspace/lab" / file, lab / file)
        # Exercise the real digest, framing and collection code without a browser.
        (lab / "rehearse-source.cjs").write_text("""
exports.chromium = { launch: async () => ({ version: () => 'test', close: async () => {} }) }
exports.exercise = async (_, folder) => {
  for (const name of ['01-draft', '02-observed'])
    require('node:fs').writeFileSync(folder + '/' + name + '.png', 'fixture')
}
""")
        env = {"PATH": os.environ["PATH"], "KUBECONFIG": os.devnull}
        build = subprocess.check_output(
            ["node", "-e", "console.log(require('./evidence-lab.cjs').buildDigest())"],
            cwd=lab,
            env=env,
            text=True,
        ).strip()
        entrypoint = lab / "runner-job.cjs"
        source = {
            "build": build,
            "revision": "c" * 40,
            "entrypointSHA256": hashlib.sha256(entrypoint.read_bytes()).hexdigest(),
        }

        def run():
            return subprocess.run(
                ["node", str(entrypoint), build, "a" * 32, "b" * 64, "C1", "source-changed"],
                env=env,
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            )

        self.assertNotEqual(run().returncode, 0)
        (lab / "runner-source.json").write_text(json.dumps(source))
        record = read_record(run().stdout)
        self.assertEqual(record["source"], source)
        self.assertEqual(record["content"]["build"], build)
        index.write_text("changed UI")
        self.assertNotEqual(run().returncode, 0)
        index.write_text("test UI")
        entrypoint.write_text(entrypoint.read_text() + "\n")
        self.assertNotEqual(run().returncode, 0)
