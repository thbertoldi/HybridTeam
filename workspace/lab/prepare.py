"""Prepare isolated, repeatable workspace demo data next to the existing lab."""

import json
import os
import re
import subprocess
from pathlib import Path

from cryptography.fernet import Fernet

WORKSPACE = Path(__file__).resolve().parents[1]
STATE = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "hackweek-26-agents"
DEMO = STATE / "workspace-demo"


def git(repo, *args):
    return (
        subprocess.run(
            [
                "git",
                "-c",
                "user.name=HybridTeam demo fixture",
                "-c",
                "user.email=fixture@example.invalid",
                "-c",
                "commit.gpgsign=false",
                "-C",
                str(repo),
                *args,
            ],
            check=True,
            capture_output=True,
        )
        .stdout.decode()
        .strip()
    )


def fixture(repo, run_id):
    if repo.exists():
        return
    repo.mkdir(mode=0o700)
    git(repo, "init", "-b", "main")
    for title, body in [
        (
            "Prepare the engineering handoff",
            "Synthetic project repository for the workspace demonstration.",
        ),
        (
            "Record the documentation link check",
            "Synthetic evidence link to the completed attached-report demonstration.\ncheck=docs-links result=passed",
        ),
        (
            "Review the CI report before release",
            "Inspect the CI report for the release handoff. A developer should confirm the scope and acceptance.",
        ),
    ]:
        (repo / "handoff.md").write_text(body + "\n")
        git(repo, "add", "handoff.md")
        git(repo, "commit", "-m", title, "-m", body)
        if title == "Record the documentation link check" and run_id:
            git(repo, "notes", "--ref=hybridteam", "add", "-m", "HybridTeam-Run: " + run_id, "HEAD")


def main():
    os.umask(0o077)
    DEMO.mkdir(mode=0o700, parents=True, exist_ok=True)
    receipt = json.loads((STATE / "factory-demo/factory-receipt.json").read_text())
    cluster = receipt["clusterId"]
    namespace = os.environ.get("HYBRIDTEAM_NAMESPACE", "hybridteam-demo")
    data = subprocess.check_output(
        [
            str(WORKSPACE.parent / "lab/sandbox"),
            "kubectl",
            "-n",
            namespace,
            "get",
            "engineeringtasks",
            "-o",
            "json",
        ]
    )
    tasks = json.loads(data)["items"]
    run_id = next(
        (
            t["status"].get("executionId")
            for t in tasks
            if t.get("status", {}).get("plan", {}).get("agent") == "ci-brief-reader"
            and t["status"].get("phase") == "Succeeded"
            and t["status"].get("run", {}).get("taskId")
        ),
        "",
    )
    fixture(DEMO / "handoff-fixture", run_id if re.fullmatch(r"ht-[a-f0-9]{22}", run_id or "") else "")
    sites = [
        {
            "id": "lab-git",
            "name": "Local Git",
            "kind": "git",
            "projects": {"engineering-handoff": str(DEMO / "handoff-fixture")},
        },
        {"id": "github", "name": "GitHub · public", "kind": "github", "base": "https://api.github.com"},
        {
            "id": "gitlab",
            "name": "GitLab · public",
            "kind": "gitlab",
            "base": "https://gitlab.com/api/v4",
        },
        {"id": "jira", "name": "Jira Cloud · public", "kind": "jira", "tenantProject": True},
    ]
    sites_path = DEMO / "sources.json"
    if not sites_path.exists():
        sites_path.write_text(json.dumps({"sites": sites}, indent=2) + "\n")
    env = DEMO / "workspace.env"
    if not env.exists():
        config = {
            "HT_CLUSTER": cluster,
            "HT_NAMESPACE": namespace,
            "HT_ORIGIN": "http://127.0.0.1:18471",
            "HT_RANCHER_API": "https://127.0.0.1:19443",
            "HT_RANCHER_PUBLIC": "https://127.0.0.1:19443",
            "HT_RANCHER_CA": str(STATE / "rancher-case-demo/ca.pem"),
            "HT_DATA": str(DEMO / "data"),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
            "HT_SOURCES": str(sites_path),
            "HT_PROJECT_NAME": "Engineering lab",
        }
        env.write_text("".join(k + "=" + json.dumps(v) + "\n" for k, v in config.items()))
    print("Workspace configuration is ready at", DEMO)


if __name__ == "__main__":
    main()
