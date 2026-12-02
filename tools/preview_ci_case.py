"""Replay one recorded CI case against a synthetic ticket. Produces local previews only."""

import argparse
import json
from pathlib import Path

import yaml

from catalog import ROOT, read_package, render


CASE_ID = "kagent-2026-11-30"
FIXTURE = ROOT / "lab" / "fixtures" / "ci-handoff.yaml"


def preview(example, answer):
    task, target = example["task"], example["target"]
    result = {"task": task["key"], "revision": task["revision"], "dispatch": False}
    if task["project"] != target["project"]:
        return {**result, "state": "blocked", "reason": "target project mismatch"}
    if answer is None:
        return {**result, "state": "awaiting_answer", "question": task["question"]}
    if answer == "patch":
        return {**result, "state": "needs_review", "reason": "a patch needs repository access and a different package"}
    if CASE_ID not in target["allowed_cases"]:
        return {**result, "state": "needs_review", "reason": "no shared case available for this project"}

    prior = json.loads((ROOT / "lab" / "evidence" / "kagent.json").read_text())
    manifest = ROOT / "catalog" / "ci-summary" / "0.1.0" / "package.yaml"
    package, definition, skills, digest = read_package(manifest)
    if digest != target["package_sha256"] or digest != prior["manifest_sha256"]:
        return {**result, "state": "blocked", "reason": "target, recorded run and package digest must agree"}
    if task["task_class"] not in package["tasks"] or prior["finish"] != "TASK_STATE_COMPLETED":
        return {**result, "state": "needs_review", "reason": "no applicable completed CI case in this example"}

    bindings = argparse.Namespace(
        namespace=target["namespace"], model_config=target["model_config"], harness=target["harness"]
    )
    template, agent = yaml.safe_load_all(render(package, definition, skills, digest, bindings))
    return {
        **result,
        "state": "preview",
        "brief": {"deliverable": "diagnosis", "input": task["report"], "acceptance": task["acceptance"]},
        "source_case": {
            "id": CASE_ID, "session": prior["session"], "observed_model": prior["model"],
            "observed_harness_image": prior["harness_image"],
        },
        "reuse": {
            "package": prior["package"], "sha256": digest, "skills": [name for name, _ in skills],
            "tools": definition["tools"],
        },
        "adaptation": {
            "model_config": template["spec"]["modelConfig"]["name"],
            "harness": agent["spec"]["harnessRef"]["name"],
            "namespace": agent["metadata"]["namespace"],
            "reason": "bind the portable model slot and workspace in the receiving project",
        },
        "stage": package["stage"],
        "release_condition": "Execution requires an approved package and current project authorization.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--answer", choices=["diagnosis", "patch"])
    parser.add_argument("--fixture", type=Path, default=FIXTURE)
    args = parser.parse_args()
    with args.fixture.open() as config:
        result = preview(yaml.safe_load(config), args.answer)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
