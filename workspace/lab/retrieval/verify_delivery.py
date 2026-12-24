"""Replay the private delivery experiment without invoking a model or a shared project."""

import argparse
import json
import os
import subprocess
import tempfile
from datetime import datetime
from pathlib import Path

from lab.codex_review import read_tasks
from lab.pilot_project import worker

from .delivery import assignment
from .scoring import HERE

require = worker.require


def apply_patch(path, source, patch):
    """Use a clean, disposable tree. The path comes from the trusted task configuration."""
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / path
        target.parent.mkdir(parents=True)
        target.write_text(source, encoding="utf-8")
        subprocess.run(
            ["git", "apply", "--no-index", "--include=" + path, "-"],
            cwd=tmp,
            input=patch.encode(),
            check=True,
            stderr=subprocess.PIPE,
            timeout=8,
            env={
                "PATH": os.environ["PATH"],
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
        require(not target.is_symlink() and target.is_file(), "Expected a regular file")
        return target.read_bytes().decode("utf-8")


def restore(path, source, patch):
    candidate = apply_patch(path, source, patch)
    require(
        worker.unified_patch(path, source, candidate) == patch and patch,
        "Unexpected diff",
    )
    return candidate


def merge_candidates(first, base, second):
    """Use Git's standard three-way text merge in a directory without project configuration."""
    with tempfile.TemporaryDirectory() as tmp:
        for name, content in (("first", first), ("base", base), ("second", second)):
            (Path(tmp) / name).write_text(content, encoding="utf-8")
        result = subprocess.run(
            ["git", "merge-file", "-p", "first", "base", "second"],
            cwd=tmp,
            capture_output=True,
            check=False,
            timeout=8,
            env={
                "PATH": os.environ["PATH"],
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1",
            },
        )
    if result.returncode == 0:
        return result.stdout.decode("utf-8")
    require(
        0 < result.returncode <= 127 and b"<<<<<<< first" in result.stdout,
        "Merge failed",
    )
    return None


def integration(batch, rows, templates, results):
    """Check both possible orders for the two overlapping proposals within each policy."""
    metrics_path = rows["duration"]["file"]
    require(
        metrics_path == rows["cache"]["file"], "Expected two edits to the same module"
    )
    verified = {}
    for i, result in enumerate(results, 1):
        name, arm = result["task"], result["policy"]
        if name in ("cache", "duration") and result["primary"]:
            patch = (batch / f"{i:02d}" / f"{name}-{arm}" / "change.patch").read_text()
            require(
                worker.sha(patch) == result["patchSha256"],
                "Patch changed after validation",
            )
            verified[arm, name] = patch
    pairings = []

    def check_pair(source):
        passed = all(
            worker.regression(metrics_path, source, templates[name].test)
            for name in ("duration", "cache")
        )
        return "passed both checks" if passed else "regression"

    for policy in ("off", "current", "vector"):
        for first, second in (("duration", "cache"), ("cache", "duration")):
            state = merge = "no valid pair"
            if (policy, first) in verified and (policy, second) in verified:
                source = restore(
                    metrics_path, templates[first].source, verified[policy, first]
                )
                try:
                    both = apply_patch(metrics_path, source, verified[policy, second])
                except subprocess.CalledProcessError as exc:
                    if exc.returncode != 1:
                        raise
                    state = "second patch did not apply"
                else:
                    state = check_pair(both)
                base = templates[second].source
                merged = merge_candidates(
                    source, base, restore(metrics_path, base, verified[policy, second])
                )
                merge = "conflict" if merged is None else check_pair(merged)
            pairings.append(
                {
                    "policy": policy,
                    "first": first,
                    "second": second,
                    "result": state,
                    "threeWay": merge,
                }
            )
    return pairings


def extra_check(name, source):
    if name == "read":
        return (
            (HERE / "checks/read.py").read_text()
            + "\n\n"
            + (HERE / "checks/read_sweep.py").read_text()
        )
    metric = {"cache": "cached_input_tokens", "duration": "duration_seconds"}[name]
    return (
        f"BASELINE = {source!r}\nNAME = {name!r}\nMETRIC = 'hybridteam_delivery_{metric}'\n"
        + (HERE / "checks/metrics_sweep.py").read_text()
    )


def check_run(path, row, template, item):
    name, policy = row["name"], item["policy"]
    key = f"{name}-{policy}"
    proposed = item["prepared"]
    tasks = read_tasks(path)
    require(set(tasks) == {key}, "Expected one Studio receipt")
    task = tasks[key]
    status, spec = task["status"], task["spec"]
    plan, run = status["plan"], status["run"]
    ref = plan.get("memoryReference")
    expected_spec = dict(template.task["spec"])
    expected_plan = dict(template.task["status"]["plan"])
    if ref:
        expected_spec["referenceDigest"] = ref["digest"]
        expected_plan["memoryReference"] = ref
    prompt = worker.request(task, template.source)
    expected_plan["promptSha256"] = worker.sha(prompt)
    require(
        spec == proposed["spec"] == expected_spec
        and proposed["status"]["plan"] == expected_plan
        and plan == {**expected_plan, "batchSha256": worker.digest([proposed])}
        and (item["offers"][0] if item["offers"] else None)
        == (ref["name"] if ref else None)
        and (policy != "off" or not item["offers"])
        and run["executionId"] == status["executionId"]
        and run["model"] == plan["components"][0]["version"]
        and run["harness"] == plan["components"][1]["version"]
        and run["promptSha256"] == plan["promptSha256"]
        and run["agent"] == plan["agent"]
        and run["toolCalls"] == [],
        "Receipt does not match the reviewed configuration",
    )
    if "usage" in run:
        require(
            run.get("referenceDigest") == spec.get("referenceDigest")
            and run.get("referenceSha256") == (worker.digest(ref) if ref else None)
            and run["inputDigests"]["files"]
            == {row["file"]: worker.sha(template.source)}
            and [s["sha256"] for s in run["skills"]]
            == [
                worker.sha(c["settings"]["instructions"])
                for c in plan["components"]
                if c["category"] == "Skill"
            ],
            "Unexpected input or skill digest",
        )
    primary = extended = size = None
    change = run.get("codeChange")
    if change:
        patch = (path / key / "change.patch").read_bytes().decode("utf-8")
        candidate = restore(row["file"], template.source, patch)
        require(
            change
            == {
                "baseCommit": plan["baseCommit"],
                "changedFiles": [row["file"]],
                "candidateSha256": worker.sha(candidate),
                "patchSha256": worker.sha(patch),
            },
            "Change digest mismatch",
        )
        size = len(patch.encode())
        primary = worker.regression(row["file"], candidate, template.test)
        extended = worker.regression(
            row["file"], candidate, extra_check(name, template.source)
        )
    require(
        status["phase"] in ("Succeeded", "Failed")
        and (status["phase"] == "Succeeded") == bool(primary),
        "Primary result did not reproduce",
    )
    duration = datetime.fromisoformat(status["finishedAt"]) - datetime.fromisoformat(
        status["startedAt"]
    )
    return {
        "task": name,
        "policy": policy,
        "reference": ref["name"] if ref else None,
        "phase": status["phase"],
        "primary": primary,
        "secondary": extended,
        "seconds": round(duration.total_seconds(), 3),
        "usage": run.get("usage"),
        "patchBytes": size,
        "patchSha256": change["patchSha256"] if change else None,
        "promptSha256": plan["promptSha256"],
        "executionId": run["executionId"],
    }


def verify(batch, fingerprint):
    selection = json.loads((batch / "plan.json").read_text())
    plan = selection["plan"]
    config = json.loads((HERE / "delivery.json").read_text())
    require(
        fingerprint == selection["planSha256"] == worker.digest(plan)
        and plan["configSha256"] == worker.digest(config)
        and all(
            worker.sha((HERE / f).read_text()) == plan["inputs"][f]
            for f in ("library.tsv", "queries.tsv")
        )
        and [[q["task"], q["policy"]] for q in plan["trials"]] == config["order"],
        "Wrong experiment",
    )
    rows = {r["name"]: r for r in config["tasks"]}
    templates = {k: assignment(row, config) for k, row in rows.items()}
    results = [
        check_run(batch / f"{i:02d}", rows[q["task"]], templates[q["task"]], q)
        for i, q in enumerate(plan["trials"], 1)
    ]
    require(
        len({x["executionId"] for x in results}) == len(results), "Repeated receipt"
    )
    return {
        "planSha256": fingerprint,
        "runs": results,
        "integration": integration(batch, rows, templates, results),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("fingerprint")
    args = parser.parse_args()
    print(json.dumps(verify(args.batch, args.fingerprint), indent=2))
