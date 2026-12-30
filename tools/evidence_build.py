"""Build the Studio portion of a local evidence image from one committed snapshot."""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
from pathlib import Path

from ephemeral_kube import TrialError

REVISION = r"[0-9a-f]{40}"
HASH = r"[0-9a-f]{64}"
LAB = ("source_fixture.py", "rehearse-source.cjs", "evidence-lab.cjs", "runner-job.cjs")
INPUTS = (
    "workspace/ui",
    "workspace/hybridteam_workspace",
    # These Python modules are symlinks in the Studio package.
    "charts/hybridteam-catalog/files/component_review.py",
    "charts/hybridteam-catalog/files/task_scope.py",
    "charts/hybridteam-catalog/files/task_granularity.py",
    "tools/draft_case.py",
    *("workspace/lab/" + name for name in LAB),
)


def git(root, *args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args],
        cwd=root,
        timeout=15,
        env={
            "PATH": os.environ["PATH"],
            "KUBECONFIG": os.devnull,
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_ALLOW_PROTOCOL": "",
        },
    )


def prepare_studio(root, revision, target):
    """Stage only the runtime files. Reuse this before dispatch to verify the expected build."""
    head = git(root, "rev-parse", "--verify", "HEAD^{commit}").decode().strip()
    if not re.fullmatch(REVISION, revision) or head != revision:
        raise TrialError("The authorized Studio revision must be the full local HEAD commit.")
    archive = git(root, "archive", "--format=tar", revision, *INPUTS)
    with tempfile.TemporaryDirectory(prefix="ht-studio-source-") as folder:
        try:
            with tarfile.open(fileobj=io.BytesIO(archive)) as source:
                source.extractall(folder, filter="data")
        except tarfile.TarError as exc:
            raise TrialError("Cannot extract the committed Studio inputs.") from exc
        workspace = Path(folder) / "workspace"
        ui = workspace / "ui"
        (ui / "node_modules").symlink_to(root / "workspace/ui/node_modules")
        env = {"HOME": folder, "PATH": os.environ["PATH"], "KUBECONFIG": os.devnull}
        subprocess.run(
            ["npm", "--offline", "--no-update-notifier", "run", "build"],
            cwd=ui,
            env=env,
            stdout=subprocess.DEVNULL,
            check=True,
            timeout=90,
        )
        lab = target / "lab"
        lab.mkdir(parents=True)
        for name in LAB:
            shutil.copyfile(workspace / "lab" / name, lab / name)
        api = target / "hybridteam_workspace"
        api.mkdir()
        for file in (workspace / api.name).glob("*.py"):
            shutil.copyfile(file, api / file.name)
        dist = target / "ui/dist"
        shutil.copytree(ui / "dist/assets", dist / "assets")
        shutil.copyfile(ui / "dist/index.html", dist / "index.html")
        # Use the lab's digest over the exact files going into the image.
        build = subprocess.check_output(
            ["node", "-e", "console.log(require('./evidence-lab.cjs').buildDigest())"],
            cwd=lab,
            env={**env, "NODE_PATH": str(root / "tests/rancher-ui/node_modules")},
            text=True,
            timeout=15,
        ).strip()
        if not re.fullmatch(HASH, build):
            raise TrialError("Could not identify the staged Studio build.")
        receipt = {
            "revision": revision,
            "build": build,
            "entrypointSHA256": hashlib.sha256((lab / "runner-job.cjs").read_bytes()).hexdigest(),
        }
        (lab / "runner-source.json").write_text(json.dumps(receipt) + "\n")
        return receipt
