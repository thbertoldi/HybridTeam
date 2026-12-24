"""Compare the existing patch worker on three tasks with fixed lookup policies."""

import json
import subprocess
import sys
from copy import deepcopy

from lab.pilot_project import worker

from lab import pilot_memory as memory

from .scoring import HERE

ARMS = ("off", "current", "vector")


def plan_one(trial, template, name, arm):
    job = deepcopy(template)
    spec, plan = job.task["spec"], job.task["status"]["plan"]
    job.task["metadata"]["name"] = f"{name}-{arm}"
    found = [] if arm == "off" else trial.retrieve(arm, spec["request"])
    if found:
        key = next(doc.digest for doc in trial.docs.values() if doc.key == found[0])
        plan["memoryReference"] = memory.reference(trial.project, trial.db, key)
        spec["referenceDigest"] = key
        job.prompt = worker.request(job.task, job.source)
        plan["promptSha256"] = worker.sha(job.prompt)
    return job, found


def assignment(row, config):
    cfg = {
        "agent": worker.AGENT,
        "model": config["model"],
        "effort": config["effort"],
        "skills": worker.SKILLS,
        "tasks": [row],
    }
    job = worker.prepare(cfg, config["base"], worker.CLI_VERSION)[row["name"]]
    extension = (HERE / "checks" / (row["name"] + ".py")).read_text(encoding="utf-8")
    # Verify the old behavior separately before appending the missing feature check.
    worker.require(
        worker.regression(row["file"], job.source, job.test), "Legacy regression failed"
    )
    worker.require(
        not worker.regression(row["file"], job.source, extension),
        "Baseline already passes",
    )
    job.test += "\n\n" + extension
    job.task["status"]["plan"]["check"] = {
        "module": row["test"] + "+" + row["name"],
        "sha256": worker.sha(job.test),
    }
    return job


def build(trial, data, config):
    rows = {row["name"]: row for row in config["tasks"]}
    expected = {(name, arm) for name in ("duration", "cache", "read") for arm in ARMS}
    order = config["order"]
    worker.require(
        len(rows) == len(config["tasks"]) == 3
        and len(order) == len(expected)
        and set(map(tuple, order)) == expected,
        "Expected each task exactly once per policy",
    )
    trial.gates["vector"] = config["vectorGate"]
    templates = {name: assignment(row, config) for name, row in rows.items()}
    jobs, items = [], []
    for name, arm in order:
        job, found = plan_one(trial, templates[name], name, arm)
        jobs.append(job)
        items.append(
            {"task": name, "policy": arm, "offers": found, "prepared": job.task}
        )
    plan = {
        "configSha256": worker.digest(config),
        "inputs": data["hashes"],
        "encoder": data["model"],
        "versions": data["versions"],
        "trials": items,
    }
    return plan, jobs


def compare(trial, data, execute, out):
    cfg = json.loads((HERE / "delivery.json").read_text(encoding="utf-8"))
    plan, jobs = build(trial, data, cfg)
    fingerprint = worker.digest(plan)
    result = {"planSha256": fingerprint, "plan": plan}
    if execute is None:
        return result
    worker.require(fingerprint == execute, "Review the current delivery plan digest")
    worker.require(
        out.is_absolute() and not out.exists(), "Expected a fresh absolute directory"
    )
    version = subprocess.check_output(
        ["codex", "--version"], timeout=10, text=True, env=worker.cli_environment()
    ).strip()
    worker.require(version == worker.CLI_VERSION, "Use the pinned CLI version")
    out.mkdir(mode=0o700)
    (out / "plan.json").write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n"
    )
    completed = []
    for index, job in enumerate(jobs, 1):
        status, spec = job.task["status"], job.task["spec"]
        key = spec.get("referenceDigest")
        worker.require(
            memory.reference(trial.project, trial.db, key)
            == status["plan"].get("memoryReference"),
            "Selected revision changed",
        )
        name = job.task["metadata"]["name"]
        worker.dispatch({name: job}, out / f"{index:02d}", worker.digest([job.task]))
        completed.append({"name": name, "phase": status["phase"]})
        print(index, name, status["phase"], file=sys.stderr, flush=True)
    return {"planSha256": fingerprint, "completed": completed}
