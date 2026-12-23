"""Arm fixed Studio checks for one owned engineering task on the dedicated kind lab."""

import argparse
import hashlib
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import ephemeral
from draft_case import InvalidDraft, verified_pins
from ephemeral_kube import LocalKind, TrialError
from evidence_build import HASH, REVISION, prepare_studio
from evidence_job import IMAGE_PATTERN, SCENARIOS, Capture, require

sys.path.insert(0, str(ephemeral.ROOT / "workspace"))
from fastapi import HTTPException
from hybridteam_workspace.evidence import (
    ATTACHMENTS,
    Attachment,
    binding,
    checked_review,
    fingerprint,
    references,
    review,
    stage_evidence,
)
from hybridteam_workspace.rancher import phase
from hybridteam_workspace.store import Store

PROJECT = "hybridteam-demo"
RESOURCE = "engineeringtasks.hybridteam.local"
PATH = f"/apis/hybridteam.local/v1alpha1/namespaces/{PROJECT}/engineeringtasks/"


def validate_task(task, grant, owner):
    meta, spec, status = task["metadata"], task["spec"], task.get("status", {})
    require(
        meta["uid"] == grant.uid
        and meta["name"] == grant.task
        and meta["namespace"] == PROJECT
        and not meta.get("deletionTimestamp")
        and spec["requestedBy"] == owner
        and not owner.startswith("system:")
        and not spec.get("evaluation")
        and not status.get("evaluation"),
        "Only the current, unevaluated task of the authenticated operator is eligible.",
    )
    plan = dict(status.get("plan", {}))
    proposed = plan.pop("fingerprint", None)
    require(
        spec["action"] in {"plan", "run"}
        and proposed == grant.plan
        and fingerprint({"plan": plan, "brief": spec["brief"], "requirements": spec["requirements"]})
        == proposed
        and plan["ready"] is True
        and plan["source"] == "brief"
        and status["classification"] == "engineering"
        and not plan["gaps"]
        and not plan["destinationAccess"]
        and status["confirmedBy"] == owner,
        "The authorized engineering plan or brief changed.",
    )
    current = phase(task)
    if current in {"Processing", "Running", "Planned"}:
        return False
    require(current == "Succeeded" and spec["action"] == "run", "No successful execution to collect.")
    run = status["run"]
    execution = "ht-" + hashlib.sha256((grant.uid + grant.plan).encode()).hexdigest()[:22]
    require(
        status["executionId"] == run["executionId"] == execution
        and status["startedBy"] == owner
        and run["state"] == "TASK_STATE_COMPLETED"
        and run.get("sessionId")
        and run.get("taskId")
        and run.get("result")
        and not run.get("missingInput")
        and run.get("toolCalls") == []
        and run.get("checks")
        and all(check["passed"] is True for check in run["checks"]),
        "Incomplete or mismatched Substrate receipt.",
    )
    verified_pins(plan, run)
    return True


def authorized_report(task, store, grant, owner):
    require(validate_task(task, grant, owner), "The task is no longer complete.")
    report = review(task, store)
    require(report["digest"] and not report["unavailable"], "Incomplete review.")
    checked_review(task, store, report["digest"], verify_images=True)
    criteria = {row["id"] for row in report["criteria"]}
    seen = {
        (item["criterion"], item["content"].get("scenario"))
        for item in report["items"]
        if item.get("runner")
        and item["runner"].get("revision") == grant.revision
        and item["runner"].get("image") == grant.image
        and item["content"].get("build") == grant.build
    }
    pending = []
    for criterion, scenario in grant.checks:
        require(criterion in criteria, "The criterion does not exist on this task.")
        if (criterion, scenario) not in seen:
            pending.append((criterion, scenario))
    require(len(report["items"]) + len(pending) <= report["limit"], "Insufficient evidence slots.")
    return report, pending


def publish(api, task, ids):
    meta = task["metadata"]
    patch = {
        "metadata": {
            "uid": meta["uid"],
            "resourceVersion": meta["resourceVersion"],
            "annotations": {ATTACHMENTS: ",".join(ids)},
        }
    }
    raw = api._command(
        "patch",
        RESOURCE,
        meta["name"],
        "-n",
        PROJECT,
        "--type=merge",
        "--patch-file=/dev/stdin",
        "-o",
        "json",
        body=patch,
    )
    updated = json.loads(raw)
    require(
        binding(updated) == binding(task) and references(updated) == ids, "Unconfirmed evidence publication."
    )
    return updated


def emit(data):
    print(json.dumps(data, separators=(",", ":")), flush=True)


def collect(api, store, grant, owner, cancelled, source):
    def read():
        return api.request(PATH + grant.task)

    deadline = time.monotonic() + 600
    emit(
        {
            "watching": grant.task,
            "uid": grant.uid,
            "plan": grant.plan,
            "checks": grant.checks,
            "image": grant.image,
            **source,
        }
    )
    while not cancelled() and time.monotonic() < deadline:
        task = read()
        if validate_task(task, grant, owner):
            break
        time.sleep(2)
    else:
        raise TrialError("Wait cancelled or expired. The runner never dispatches an agent.")

    report, pending = authorized_report(task, store, grant, owner)
    if not pending:
        emit({"alreadyRecorded": True, "digest": report["digest"]})
        return
    ids = references(task)
    for criterion, scenario in pending:
        latest = read()
        require(
            not cancelled()
            and validate_task(latest, grant, owner)
            and binding(latest) == binding(task)
            and references(latest) == references(task),
            "Review changed before capture.",
        )
        trial = ephemeral.Trial(grant.task, "evidence-runner", grant.revision)
        workload = Capture(api, grant.image, source, report["labTarget"], criterion, scenario)
        emit({"namespace": trial.name, "criterion": criterion, "scenario": scenario})
        result = ephemeral.execute(api, trial, cancelled, workload=workload)
        emit({"environment": result})
        require(result["cleanup"]["state"] == "absent", "Inspect unresolved cleanup before retrying.")
        require(
            not cancelled()
            and result["test"]["state"] == "passed"
            and source.items() <= result["test"].items()
            and workload.result,
            "No complete capture. Check the trial receipt.",
        )
        provenance = {
            **source,
            "namespace": trial.name,
            "namespaceUID": result["setup"]["namespaceUID"],
            "job": ephemeral.smoke.NAME,
            "jobUID": result["setup"]["jobUID"],
            "podUID": result["test"]["podUID"],
            "image": grant.image,
            "imageID": result["test"]["imageID"],
            "cleanup": result["cleanup"]["state"],
            "confirmedAt": result["cleanup"]["confirmedAt"],
            "executionId": task["status"]["executionId"],
        }
        attachment = Attachment(
            uid=grant.uid,
            revision=task["metadata"]["resourceVersion"],
            digest=report["digest"],
            criterion=criterion,
            title=SCENARIOS[scenario],
            content=workload.result,
            note="Independent Studio replay against a synthetic tracker. Compare the observed behavior with the proposal.",
        )
        ids.append(stage_evidence(task, store, "evidence-runner", attachment, runner=provenance))

    latest = read()
    require(
        not cancelled()
        and validate_task(latest, grant, owner)
        and binding(latest) == binding(task)
        and references(latest) == references(task),
        "Delivery or review changed during capture.",
    )
    checked_review(latest, store, report["digest"], verify_images=True)
    updated = publish(api, latest, ids)
    saved = review(updated, store)
    require(saved["digest"] and not saved["unavailable"], "Incomplete saved evidence.")
    checked_review(updated, store, saved["digest"], verify_images=True)
    emit(
        {
            "task": grant.task,
            "execution": updated["status"]["executionId"],
            "recorded": len(pending),
            "digest": saved["digest"],
        }
    )


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("task", "uid", "plan", "build", "image"):
        parser.add_argument("--" + name, required=True)
    parser.add_argument("--revision", help="Full Git commit ID of the staged Studio source, required to run.")
    parser.add_argument("--check", action="append", required=True, metavar="C1=source-changed")
    parser.add_argument(
        "--run", action="store_true", help="Watch one authorized task and collect on success."
    )
    args = parser.parse_args(argv)
    if args.run and args.revision is None:
        parser.error("--run requires --revision with the full staged Studio commit.")
    if not (
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", args.task)
        and re.fullmatch(r"[a-f0-9-]{36}", args.uid)
        and re.fullmatch(HASH, args.plan)
        and re.fullmatch(HASH, args.build)
        and re.fullmatch(IMAGE_PATTERN, args.image)
        and (args.revision is None or re.fullmatch(REVISION, args.revision))
    ):
        parser.error(
            "Expected the exact task, UID, plan digest, Studio commit, build and local image digest."
        )
    args.checks = [tuple(value.split("=")) for value in args.check]
    if (
        not 1 <= len(args.checks) <= 4
        or len(set(args.checks)) != len(args.checks)
        or any(
            len(pair) != 2 or not re.fullmatch("C[1-9][0-9]{0,3}", pair[0]) or pair[1] not in SCENARIOS
            for pair in args.checks
        )
    ):
        parser.error("Use up to four distinct criterion and Studio scenario pairs.")
    return args


def main(argv=None):
    grant = arguments(argv)
    if not grant.run:
        emit({"mode": "preview", "project": PROJECT, **vars(grant)})
        return 0
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    try:
        require(
            os.environ["HT_NAMESPACE"] == PROJECT and os.environ["HT_CLUSTER"] == "c-42dx9",
            "Use the dedicated Studio project.",
        )
        scope = os.environ["HT_RANCHER_PUBLIC"].rstrip("/") + "/c-42dx9/" + PROJECT
        require(
            (Path(os.environ["HT_DATA"]) / "workspace.sqlite3").is_file(), "Studio must initialize its store."
        )
        with tempfile.TemporaryDirectory(prefix="ht-runner-") as cache:
            source = prepare_studio(ephemeral.ROOT, grant.revision, Path(cache) / "workspace")
            require(
                source["revision"] == grant.revision and source["build"] == grant.build,
                "The build does not match the authorized Studio commit.",
            )
            api = LocalKind(cache)
            api.connect(grant.image)
            identity = json.loads(api._command("auth", "whoami", "-o", "json"))
            owner = identity["status"]["userInfo"]["username"]
            store = Store(os.environ["HT_DATA"], os.environ["HT_WORKSPACE_KEY"], scope)
            collect(api, store, grant, owner, lambda: stopping, source)
    except (TrialError, InvalidDraft) as exc:
        emit({"stopped": str(exc)})
        return 1
    except HTTPException as exc:
        emit({"stopped": exc.detail})
        return 1
    except (KeyError, ValueError, TypeError, OSError, subprocess.SubprocessError) as exc:
        emit({"stopped": type(exc).__name__})
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
