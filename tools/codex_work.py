"""Plan a local HybridTeam patch batch. Dispatch only the explicitly selected plan digest."""

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

import codex_delivery
from codex_check import regression
from codex_exec import (
    cli_environment,
    execute,
    extract_patch,
    sha,
    unified_patch,
)
from codex_exec import (
    request as legacy_request,
)

ROOT = Path(__file__).resolve().parents[1]
CHART = "charts/hybridteam-catalog/"
MAX_SKILL_BYTES = 256 * 1024
SKILLS = ["revise-code", "generate-evidence"]
AGENT = "codex-patch-author"
CLI_VERSION = "codex-cli 0.180.0"


def now():
    return datetime.now(UTC).isoformat()


def digest(value):
    return sha(value if isinstance(value, str) else json.dumps(value, sort_keys=True, separators=(",", ":")))


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def git(*args):
    return subprocess.check_output(
        ["git", "--no-replace-objects", *args],
        cwd=ROOT,
        timeout=10,
        env={
            **cli_environment(),
            "GIT_NO_LAZY_FETCH": "1",
            "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_ALLOW_PROTOCOL": "",
        },
        stderr=subprocess.DEVNULL,
    ).decode("utf-8")


def blob(base, path, *, module=False):
    meta = git("ls-tree", base, "--", path).split()
    require(
        len(meta) == 4 and meta[0:2] == ["100644", "blob"] and meta[3] == path,
        "Expected one tracked regular file",
    )
    size = int(git("cat-file", "-s", meta[2]))
    if module:
        return git("cat-file", "blob", meta[2])
    if path.startswith(CHART):
        require(size <= MAX_SKILL_BYTES, "Packaged skill or template exceeds 256 KiB")
    else:
        require(size <= 65536, "Source file exceeds 64 KiB")
    return git("cat-file", "blob", meta[2])


def skill_snapshots(base):
    import yaml

    # Only materialize the two catalog templates, their values and the packaged instructions.
    with tempfile.TemporaryDirectory(prefix="ht-skills-") as folder:
        for path in (
            "Chart.yaml",
            "values.yaml",
            "templates/project-components.yaml",
            "templates/evidence-proposals.yaml",
            "skills/generate-evidence/SKILL.md",
        ):
            target = Path(folder) / path
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_text(blob(base, CHART + path))
        rendered = subprocess.check_output(
            [
                "helm",
                "template",
                "codex",
                folder,
                "--kube-version",
                "1.30.0",
                "--set",
                "workflow.enabled=true,workflow.evidenceProposals=true",
            ],
            stderr=subprocess.DEVNULL,
            timeout=20,
            env={**cli_environment(), "KUBECONFIG": os.devnull},
        )
    parts = {}
    for entry in yaml.safe_load_all(rendered):
        name, spec = entry["metadata"]["name"], entry["spec"]
        if name not in SKILLS:
            continue
        require(
            name not in parts
            and spec["category"] == "Skill"
            and spec["enabled"] is True
            and spec["version"] == "1.0.0"
            and spec["settings"]["instructions"].strip(),
            "Missing, duplicate or changed skill revision",
        )
        require(len(spec["settings"]["instructions"].encode("utf-8")) <= MAX_SKILL_BYTES,
                "Rendered skill instructions exceed 256 KiB")
        parts[name] = {
            "name": name,
            **{k: spec[k] for k in ("displayName", "category", "version", "capabilities", "settings")},
        }
    return [parts[n] for n in SKILLS]


@dataclass
class Job:
    task: dict
    source: str | dict
    test: str
    prompt: str
    dependencies: dict | None = None


def request(task, source):
    if task["status"]["plan"].get("deliveryProtocol") == codex_delivery.PROTOCOL:
        return codex_delivery.request(task, source)
    return legacy_request(task, source)


def reproduces(job):
    if job.dependencies is not None:
        return False in codex_delivery.observe(job, job.source).values()
    file = job.task["status"]["plan"]["sourceFiles"][0]["path"]
    return not regression(file, job.source, job.test)



def components(config, base, version, *, scoped):
    model = config["model"]
    parts = [
        {
            "name": "codex-model",
            "displayName": model,
            "version": model,
            "category": "Model",
            "settings": {"requestedModel": model, "effort": config["effort"]},
        },
        {
            "name": "codex-cli",
            "displayName": "Codex CLI",
            "version": version,
            "category": "Harness",
            "settings": {"shell": "disabled", "access": "read-only", "output": "exact replacements"},
        },
        {
            "name": "local-check",
            "displayName": "Local patch check",
            "version": "1.0.0",
            "category": "Runtime",
            "settings": {"mode": "operator", "test": "Bubblewrap · isolated Python"},
        },
        *skill_snapshots(base),
    ]
    if scoped:
        parts.append(codex_delivery.skill())
    return parts


def prepare(config, base, version, *, delivery=None, check_criteria=None, designed_test=None):
    scoped = delivery is not None
    require(designed_test is None or scoped and isinstance(designed_test, str) and designed_test.strip(),
            "A task check requires a scoped delivery")
    require(
        re.fullmatch("[0-9a-f]{40}", base) and git("rev-parse", base + "^{commit}").strip() == base,
        "Use the full Git commit ID",
    )
    require(
        set(config) == {"agent", "model", "effort", "skills", "tasks"}
        and config["agent"] == AGENT
        and config["skills"] == (SKILLS + [codex_delivery.SKILL] if scoped else SKILLS)
        and config["effort"] in ("high", "xhigh", "max")
        and re.fullmatch(r"[a-z][a-z0-9.-]{1,63}", config["model"]),
        "Invalid local executor profile",
    )
    tasks = config["tasks"]
    require(isinstance(tasks, list) and 1 <= len(tasks) <= 2, "Plan one or two tasks per batch")
    parts = components(config, base, version, scoped=scoped)
    if scoped:
        require(len(tasks) == 1, "Use one scoped delivery per plan")
    jobs, seen = {}, set()
    for row in tasks:
        name, path, test = row["name"], row["file"], row["test"]
        require(
            set(row) == {"name", "file", "test", "request", "brief"}
            and re.fullmatch("[a-z][a-z0-9-]{0,45}[a-z0-9]", name)
            and name not in jobs,
            "Invalid task name",
        )
        require(
            (scoped or re.fullmatch(r"workspace/hybridteam_workspace/[a-z][a-z0-9_]*\.py", path)) and path not in seen,
            "Unexpected or overlapping file scope",
        )
        seen.add(path)
        brief = row["brief"]
        require(
            set(brief) == {"outcome", "context", "constraints", "acceptance"}
            and all(
                isinstance(s, str) and s.strip() and (scoped or len(s.strip()) <= 1500) for s in [row["request"], *brief.values()]
            )
            and (scoped or len(brief["acceptance"].splitlines()) == 1),
            "Expected a valid brief for the selected profile",
        )
        require(re.fullmatch("test_[a-z0-9_]{1,60}", test), "Use a local workspace test module")
        if designed_test is None:
            check = ROOT / "workspace/tests" / (test + ".py")
            require(check.is_file() and not check.is_symlink(), "Missing trusted regression test")
            test_source = check.read_text(encoding="utf-8")
        else:
            test_source = designed_test
        dependencies = None
        if scoped:
            editable, local = codex_delivery.paths(delivery, path)
            dependencies = {p: blob(base, p, module=True) for p in local}
        source = blob(base, path, module=True) if scoped else blob(base, path)
        require(source.endswith("\n") and "\r" not in source, "Expected LF source")
        files = [{"path": path, "sha256": sha(source)}]
        materials = f"{path}\nGit commit {base}\nSHA-256 {sha(source)}"
        plan = {
            "agent": AGENT,
            "agentVersion": "1.0.0",
            "ready": True,
            "source": "brief",
            "summary": f"Local Codex proposal for {path}. One supplied file, no repository writes.",
            "baseCommit": base,
            "sourceFiles": files,
            "components": parts,
            "requiredCapabilities": ["code.revise", "evidence.prepare"],
            "check": {"module": test, "sha256": sha(test_source)},
        }
        if scoped:
            source = {p: source if p == path else blob(base, p, module=True) for p in editable}
            require(all(s.endswith("\n") and "\r" not in s for s in source.values()), "Expected LF sources")
            files = codex_delivery.pins(source)
            materials = "\n".join(f"{f['path']}\nGit commit {base}\nSHA-256 {f['sha256']}" for f in files)
            plan.update(agentVersion="2.0.0", deliveryProtocol=codex_delivery.PROTOCOL, sourceFiles=files,
                        summary="Scoped code change, isolated checks per criterion and a delivery diagram.")
            plan["requiredCapabilities"].append("evidence.explain")
            plan["check"]["dependencies"] = codex_delivery.pins(dependencies)
        task = {
            "kind": "EngineeringTask",
            "apiVersion": "hybridteam.local/v1alpha1",
            "metadata": {"name": name, "namespace": "engineering", "generation": 1},
            "spec": {
                "requestedBy": "operator",
                "request": row["request"],
                "brief": brief,
                "action": "run",
                "requirements": {"source": "brief", "materials": materials},
            },
            "status": {
                "phase": "Planned",
                "observedGeneration": 1,
                "classification": "engineering",
                "plan": plan,
            },
        }
        if scoped:
            mapping = codex_delivery.coverage(task, check_criteria or brief["acceptance"], test_source)
            plan["check"]["coverage"] = mapping
            if designed_test is not None:
                plan["check"]["suppliedSeparately"] = True
            deadline = int(os.environ.get("HT_CODEX_DELIVERY_TIMEOUT", "1800"))
            require(deadline > 0, "Configure a positive delivery timeout in seconds")
            plan["check"]["timeoutSeconds"] = deadline
            plan["ready"] = any(mapping.values())
        prompt = request(task, source)
        plan["promptSha256"] = sha(prompt)
        jobs[name] = Job(task, source, test_source, prompt, dependencies)
    return jobs


def save(path, task):
    meta = task["metadata"]
    meta["resourceVersion"] = str(int(meta.get("resourceVersion", "0")) + 1)
    partial = path / ".task.tmp"
    partial.write_text(json.dumps(task, indent=2) + "\n")
    partial.replace(path / "task.json")


def record(label, passed, expected, observed):
    return {"label": label, "passed": passed, "expected": expected, "observed": observed}


def skill_receipt(plan):
    snapshots = []
    for part in plan["components"]:
        if part["category"] == "Skill":
            text = part["settings"]["instructions"]
            snapshots.append({"name": part["name"], "version": part["version"],
                              "instructions": text, "sha256": sha(text)})
    return snapshots


def work(job, path, *, execution_id=None, services=None):
    task = job.task
    status, spec = task["status"], task["spec"]
    plan, execution = status["plan"], execution_id or "ht-" + uuid4().hex
    profile, harness = plan["components"][:2]
    target = plan["sourceFiles"][0]
    checks = []
    run = {
        "agent": AGENT,
        "workerPool": "Kubernetes" if services else "Local operator",
        "executionId": execution,
        "checks": checks,
        "toolCalls": [],
        "modelProvider": "Codex",
        "model": profile["version"],
        "modelSource": "requested",
        "harness": harness["version"],
        "promptSha256": sha(job.prompt),
    }
    status.update(phase="Running", executionId=execution, startedAt=now())
    save(path, task)
    step = "Pinned input verification"
    try:
        require(run["promptSha256"] == plan["promptSha256"] and job.prompt == request(task, job.source),
                "Prompt or selected inputs changed after planning")
        skills = skill_receipt(plan)
        scoped = job.dependencies is not None
        original = None
        options = {}
        check = services.check if services else None
        if scoped:
            original = (codex_delivery.observe(job, job.source, check=check) if check
                        else codex_delivery.observe(job, job.source))
            require(False in original.values(), "The baseline must reproduce the issue")
            options["output_schema"] = codex_delivery.SCHEMA
            options["timeout"] = plan["check"]["timeoutSeconds"]
        elif check:
            require(check("original", {target["path"]: job.source}, job.test, [None]) == [False],
                    "The baseline must reproduce the issue")
        step = "Codex invocation"
        invoke = services.execute if services else execute
        proposal, usage = invoke(job.prompt, run["model"], profile["settings"]["effort"], **options)
        if plan.get("memoryReference"):
            run["referenceDigest"] = plan["memoryReference"]["digest"]
            run["referenceSha256"] = digest(plan["memoryReference"])
        run.update(
            usage=usage,
            skills=skills,
            inputDigests={
                "request": digest(spec["request"]),
                "brief": digest(spec["brief"]),
                "materials": digest(spec["requirements"]["materials"]),
                "files": {item["path"]: item["sha256"] for item in plan["sourceFiles"]},
            },
        )
        step = "Exact replacement validation"
        test = plan["check"]["module"]
        if scoped:
            step = "Delivery validation and isolated checks"
            delivery, candidates, patch, result, passed = codex_delivery.build(job, proposal, original, check=check)
            run.update(delivery=delivery, deliverySha256=digest(delivery), result=result)
            changed, checksum = list(candidates), digest(candidates)
            checks.append(record("Patch scope", True, "Files from the selected commit", ", ".join(changed)))
        else:
            candidate, patch = extract_patch(target["path"], job.source, proposal)
            changed, checksum = [target["path"]], sha(candidate)
            checks.append(record("Patch scope", True, "One file from the selected commit", target["path"]))
        (path / "change.patch").write_text(patch, encoding="utf-8")
        run["codeChange"] = {
            "baseCommit": plan["baseCommit"], "patchSha256": sha(patch),
            "changedFiles": changed, "candidateSha256": checksum,
        }
        if scoped:
            run["codeChange"]["candidates"] = candidates
        step = "Candidate check"
        checks.append(record("Original · " + test, True, "Reproduce the missing behavior", "Assertion failed"))
        if not scoped:
            passed = (check("candidate", {target["path"]: candidate}, job.test, [None])[0] if check
                      else regression(target["path"], candidate, job.test))
            run["result"] = (
                proposal["summary"] + "\n\n```evidence-plan\nC1 | test | " + proposal["check"]
                + "\n```\n\n```diff\n" + patch + "```"
            )
        checks.append(
            record("Candidate · " + test, passed, "All checks pass", "Passed" if passed else "Assertion failed")
        )
        status["phase"] = "Succeeded" if passed else "Failed"
    except (ValueError, KeyError, TypeError, AttributeError, OSError, subprocess.SubprocessError) as exc:
        status["phase"] = "Failed"
        checks.append(record(step, False, "Complete the step", type(exc).__name__))
        run["result"] = f"{step} failed. No change was applied."
    run["state"] = "TASK_STATE_" + ("COMPLETED" if status["phase"] == "Succeeded" else "FAILED")
    status.update(finishedAt=now(), run=run)
    save(path, task)
    return status["phase"] == "Succeeded"


def dispatch(jobs, out, fingerprint):
    require(
        out and fingerprint == digest([job.task for job in jobs.values()]),
        "Set --out and confirm the current plan digest",
    )
    # Hold the entire batch before starting a model call if any baseline fails to reproduce.
    for job in jobs.values():
        path = job.task["status"]["plan"]["sourceFiles"][0]["path"]
        require(not regression(path, job.source, job.test), f"Baseline already passes for {path}")
    out.mkdir(mode=0o700)
    with ThreadPoolExecutor(max_workers=2) as pool:
        for name, job in jobs.items():
            (out / name).mkdir(mode=0o700)
            job.task["metadata"].update(uid=str(uuid4()), creationTimestamp=now())
            job.task["status"]["plan"]["batchSha256"] = fingerprint
            save(out / name, job.task)
        runs = [pool.submit(work, job, out / name) for name, job in jobs.items()]
        results = [future.result() for future in runs]
        return all(results)


def verify(jobs, batch, fingerprint):
    """Check the operator's integration against each original task, without executing a saved patch."""
    results = {}
    for name, job in jobs.items():
        path = batch / name
        saved = json.loads((path / "task.json").read_text())
        status = saved["status"]
        run = status["run"]
        change = run["codeChange"]
        plan = job.task["status"]["plan"]
        file = plan["sourceFiles"][0]["path"]
        require(
            saved["metadata"]["name"] == name
            and saved["spec"] == job.task["spec"]
            and status["plan"] == {**plan, "batchSha256": fingerprint}
            and status["phase"] == "Succeeded"
            and run["executionId"] == status["executionId"]
            and run["promptSha256"] == sha(job.prompt)
            and run["harness"] == plan["components"][1]["version"]
            and run["harness"] in {CLI_VERSION, "codex-cli 0.179.0"}
            and run["model"] == plan["components"][0]["version"]
            and run["agent"] == AGENT
            and run["inputDigests"]["files"] == {file: sha(job.source)}
            and run.get("skills") == skill_receipt(plan)
            and change["baseCommit"] == plan["baseCommit"]
            and change["changedFiles"] == [file],
            f"Delivery does not match the selected plan for {name}",
        )
        target = ROOT / file
        require(target.resolve() == target and target.is_file(), "Expected a regular checkout file")
        current = target.read_bytes().decode("utf-8")
        diff = unified_patch(file, job.source, current)
        require(
            diff
            and sha(current) == change["candidateSha256"]
            and sha(diff) == change["patchSha256"]
            and (path / "change.patch").read_bytes() == diff.encode("utf-8")
            and run["result"].endswith("```diff\n" + diff + "```"),
            f"Patch or checkout mismatch for {name}",
        )
        require(
            not regression(file, job.source, job.test) and regression(file, current, job.test),
            f"Regression did not reproduce for {name}",
        )
        results[name] = {"baseline": "assertion failed", "checkout": "passed", "patchSha256": sha(diff)}
    return results


def main():
    import yaml

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--base", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--run", metavar="PLAN_SHA256", help="Send only this exact batch to the operator's Codex CLI"
    )
    mode.add_argument(
        "--verify", type=Path, metavar="DIR", help="Compare a saved batch with local files and retest offline"
    )
    parser.add_argument("--out", type=Path, help="Fresh directory for receipts and patches")
    args = parser.parse_args()
    try:
        jobs = prepare(json.loads(args.batch.read_text()), args.base, CLI_VERSION)
        tasks = [job.task for job in jobs.values()]
        fingerprint = digest(tasks)
        if args.verify:
            print(json.dumps(verify(jobs, args.verify, fingerprint), indent=2))
            return 0
        if args.run is None:
            print(json.dumps({"planSha256": fingerprint, "tasks": tasks}, indent=2))
            return 0
        version = subprocess.check_output(
            ["codex", "--version"], timeout=10, text=True, env=cli_environment()
        ).strip()
        require(version == CLI_VERSION, f"Use the tested {CLI_VERSION}")
        ok = dispatch(jobs, args.out, args.run)
        print(json.dumps({k: j.task["status"]["phase"] for k, j in jobs.items()}))
        return 0 if ok else 1
    except (KeyError, OSError, ValueError, TypeError, yaml.YAMLError, subprocess.SubprocessError) as exc:
        parser.error(str(exc) if type(exc) is ValueError else "Cannot build or dispatch this batch")


if __name__ == "__main__":
    sys.exit(main())
