"""Prepare one disabled Case from a local operator's reviewed Codex proposal."""

import re

from hybridteam_workspace.delivery_inputs import digest
from hybridteam_workspace.draft_case import (
    API,
    LABEL,
    VERSION,
    InvalidDraft,
    filled,
    generation,
    public,
    require,
)
from hybridteam_workspace.evidence import (
    ATTACHMENTS,
    HEX,
    REVIEWED,
    fingerprint,
    review,
)
from hybridteam_workspace.rancher import phase

PROFILE = [
    ("Model", "codex-model"),
    ("Harness", "codex-cli"),
    ("Runtime", "local-check"),
    ("Skill", "revise-code"),
    ("Skill", "generate-evidence"),
]


def _pins(plan, run):
    parts = plan["components"]
    scoped = plan.get("deliveryProtocol") == "studio-delivery-v1"
    expected = PROFILE + ([("Skill", "explain-delivery")] if scoped else [])
    cluster = "kubernetes" in plan
    if cluster:
        import agent_protocol
        agent_protocol.validate_receipt(plan, run, document=False)
        expected[2] = ("Runtime", "kubernetes-code")
        expected.append(("Tool", "python-unittest"))
    require(
        plan["agent"] == run["agent"] == "codex-patch-author"
        and plan["agentVersion"] == ("2.0.0" if scoped else "1.0.0")
        and [(part["category"], part["name"]) for part in parts] == expected,
        "Expected the local Codex pilot profile and its pinned components.",
    )
    model, cli, runtime, *skills = parts[:-1] if cluster else parts
    require(
        run["modelProvider"] == "Codex"
        and run["modelSource"] == "requested"
        and run["model"] == model["version"] == model["settings"]["requestedModel"]
        and model["settings"]["effort"] in ("high", "xhigh", "max")
        and run["harness"] == cli["version"]
        and re.fullmatch(r"codex-cli [0-9]+\.[0-9]+\.[0-9]+", cli["version"])
        and cli["settings"] == {"shell": "disabled", "access": "read-only", "output": "exact replacements"}
        and (cluster or (run["workerPool"] == "Local operator" and "kubernetes" not in run
                         and runtime["settings"] == {"mode": "operator", "test": "Bubblewrap · isolated Python"}))
        and all(part["version"] == "1.0.0" for part in (runtime, *skills)),
        "The local executor receipt does not match the selected profile.",
    )
    snapshots = []
    for part in skills:
        text = part["settings"]["instructions"]
        require(filled(text), "Missing selected skill instructions.")
        snapshots.append(
            {"name": part["name"], "version": part["version"], "instructions": text, "sha256": digest(text)}
        )
    require(run["skills"] == snapshots, "The executed skills differ from the selected revisions.")
    pins = {plan["agent"]: plan["agentVersion"]}
    for part in parts:
        version = part["version"].removeprefix("codex-cli ") if part is cli else part["version"]
        pins[part["name"]] = public(version, VERSION)
    return pins


def _check_patch(spec, plan, run):
    scoped = plan.get("deliveryProtocol") == "studio-delivery-v1"
    files = {s["path"]: s["sha256"] for s in plan["sourceFiles"]}
    require(files and len(files) == len(plan["sourceFiles"]), "Expected unique source files.")
    if scoped:
        from codex_delivery import paths, validate

        dependencies = plan["check"]["dependencies"]
        paths({"files": list(files), "dependencies": [d["path"] for d in dependencies]}, next(iter(files)))
        require(all(re.fullmatch(HEX, d["sha256"]) for d in dependencies), "Invalid local check dependencies.")
        lines = filter(None, map(str.strip, spec["brief"]["acceptance"].splitlines()))
        ids = [f"C{i + 1}" for i, _ in enumerate(lines)]
        delivery = run["delivery"]
        validate(delivery, ids)
        rows = delivery["evidence"]
        coverage = plan["check"].get("coverage", {cid: cid for cid in ids})
        require(ids and set(coverage) == set(ids) and digest(delivery) == run["deliverySha256"]
                and [row["criterion"] for row in rows] == ids
                and all((isinstance(r["originalPassed"], bool) and r["candidatePassed"] is True)
                        if coverage[r["criterion"]] else r["originalPassed"] is r["candidatePassed"] is None
                        for r in rows)
                and any(r["originalPassed"] is False for r in rows),
                "The per-criterion observations must match the selected delivery.")
    else:
        (source,) = plan["sourceFiles"]
        require(re.fullmatch(r"workspace/hybridteam_workspace/[a-z][a-z0-9_]*\.py", source["path"]),
                "Unexpected source path.")
    materials = spec["requirements"]["materials"]
    if scoped and materials == "":
        # Project plans pin the module snapshots separately from the owner's brief.
        design, policy = plan.get("projectCheck"), plan.get("projectPolicy")
        require(
            isinstance(design, str) and re.fullmatch(HEX, design) and design == spec.get("projectCheck")
            and isinstance(policy, str) and re.fullmatch(HEX, policy)
            and plan["scopeSha256"] == fingerprint({"projectPolicy": policy, "code": plan["taskUID"]})
            and plan["check"]["module"] == "test_project_" + design[:16],
            "Expected the confirmed project test and its task authorization.",
        )
    else:
        require(filled(materials), "Expected the supplied materials.")
    require(
        all(re.fullmatch(HEX, checksum) for checksum in files.values())
        and filled(spec["request"])
        and filled(spec["brief"]["acceptance"])
        and re.fullmatch(HEX, plan["promptSha256"])
        and run["promptSha256"] == plan["promptSha256"]
        and run["inputDigests"]
        == {
            "request": digest(spec["request"]),
            "brief": digest(spec["brief"]),
            "materials": digest(materials),
            "files": files,
        },
        "The supplied inputs differ from the recorded execution.",
    )
    change = run["codeChange"]
    changed = change["changedFiles"]
    if scoped:
        candidates = change["candidates"]
        require(candidates and changed == [name for name in files if name in candidates]
                and set(changed) == set(candidates)
                and all(re.fullmatch(HEX, value) and value != files[key] for key, value in candidates.items())
                and digest(candidates) == change["candidateSha256"], "Unexpected candidate files.")
    else:
        require(changed == list(files) and change["candidateSha256"] != source["sha256"], "Unexpected file.")
    _, marker, block = run["result"].partition("```diff\n")
    patch = block.removesuffix("```")
    require(
        re.fullmatch(r"[0-9a-f]{40}", plan["baseCommit"])
        and change["baseCommit"] == plan["baseCommit"]
        and re.fullmatch(HEX, change["candidateSha256"])
        and marker
        and block.endswith("```")
        and "```" not in patch
        and patch.startswith(f"--- a/{changed[0]}\n+++ b/{changed[0]}\n@@ ")
        and re.findall(r"^--- a/(.+)\n\+\+\+ b/(.+)\n@@ ", patch, re.MULTILINE) == [(p, p) for p in changed]
        and digest(patch) == change["patchSha256"],
        "The displayed patch and recorded change must match the selected source.",
    )
    if scoped:
        from codex_delivery import replay
        from codex_work import blob

        blocks = re.split(r"(?=^--- a/[^\n]+\n\+\+\+ b/[^\n]+\n@@ )", patch, flags=re.MULTILINE)[1:]
        for name, diff in zip(changed, blocks, strict=True):
            original = blob(plan["baseCommit"], name, module=True)
            require(digest(original) == files[name] and digest(replay(name, original, diff)) == candidates[name],
                    "The patch bytes do not match the recorded proposal.")
        if "suitePassed" in delivery:
            require(delivery["suitePassed"] is True, "The complete check module must pass.")
    module = plan["check"]["module"]
    expected = [
        ("Patch scope", "Files from the selected commit" if scoped else "One file from the selected commit",
         ", ".join(changed)),
        ("Original · " + module, "Reproduce the missing behavior", "Assertion failed"),
        ("Candidate · " + module, "All checks pass", "Passed"),
    ]
    checks = run["checks"]
    require(
        re.fullmatch(r"test_[a-z0-9_]{1,60}", module)
        and re.fullmatch(HEX, plan["check"]["sha256"])
        and [(c["label"], c["expected"], c["observed"]) for c in checks] == expected
        and all(c["passed"] is True for c in checks),
        "The original must reproduce the failure and the exact candidate must pass the selected check.",
    )


def verify_candidate(task, *, require_memory=True):
    """Verify the technical receipt without inferring an owner's decision."""
    require(task["apiVersion"] == API and task["kind"] == "EngineeringTask", "Expected an EngineeringTask.")
    meta, spec, status = task["metadata"], task["spec"], task["status"]
    plan, run = status["plan"], status["run"]
    require(
        meta["namespace"] == "engineering"
        and generation(meta["generation"])
        and not meta.get("deletionTimestamp")
        and phase(task) == "Succeeded"
        and status["classification"] == "engineering"
        and spec["action"] == "run"
        and spec["requirements"]["source"] == plan["source"] == "brief"
        and plan["ready"] is True
        and not plan.get("gaps")
        and not plan.get("destinationAccess")
        and plan["adaptation"]["memory"] in (("enabled",) if require_memory else ("enabled", "disabled"))
        and run["state"] == "TASK_STATE_COMPLETED"
        and not run.get("missingInput")
        and ("kubernetes" in plan or run["toolCalls"] == []),
        "A current, successful local pilot task with memory enabled is required.",
    )
    annotations = meta["annotations"]
    ref = plan.get("memoryReference") or {}
    require(
        ref.get("digest") == spec.get("referenceDigest") == run.get("referenceDigest")
        and (not ref or re.fullmatch(HEX, ref["digest"]))
        and run.get("referenceSha256") == (digest(ref) if ref else None),
        "The receipt does not match the planned reference.",
    )
    origin = plan["origin"]["revision"]
    require(
        re.fullmatch(HEX, origin)
        and annotations["hybridteam.local/source-revision"] == origin
        and plan["taskUID"] == meta["uid"]
        and generation(plan["planRevision"])
        and plan["planRevision"] == spec["planRevision"]
        and re.fullmatch(HEX, plan["scopeSha256"])
        and plan["fingerprint"] == fingerprint({k: v for k, v in plan.items() if k != "fingerprint"})
        and re.fullmatch("ht-[0-9a-f]{32}", status["executionId"])
        and status["executionId"] == run["executionId"],
        "The source, confirmed plan or execution does not match.",
    )
    require(spec["requestedBy"] == "operator", "Expected the local operator's delivery.")
    require(annotations.get(ATTACHMENTS, "") == "", "Pilot drafts cannot include attachment references.")
    report = review(task, None)
    require(not report["unavailable"] and report["digest"], "Missing delivery evidence.")
    _check_patch(spec, plan, run)
    return _pins(plan, run), report["digest"]


def verify_acceptance(task, evidence):
    spec, status = task["spec"], task["status"]
    assessment, recorded = spec["evaluation"], status["evaluation"]
    require(
        spec["requestedBy"] == recorded["by"] == "operator"
        and filled(recorded["at"])
        and assessment["verdict"] == recorded["verdict"] == "accepted"
        and filled(assessment["comment"])
        and assessment["comment"] == recorded["comment"],
        "A matching local operator acceptance is required.",
    )
    require(
        task["metadata"]["annotations"].get(REVIEWED) == evidence,
        "The acceptance must cover the exact current evidence.",
    )


def draft(task, *, opt_in, name, version, lesson, applicability, counterexample, project=None):
    require(opt_in is True, "Case capture requires explicit opt-in.")
    try:
        if project is None:
            pins, evidence = verify_candidate(task)
        else:
            with project.store.db() as db:
                db.execute("BEGIN")
                meta = task["metadata"]
                task = project.read(db, meta["name"], meta)
                execution, evidence = project.verify_delivery(db, task)
                pins, _ = verify_candidate(execution)
        verify_acceptance(task, evidence)
    except InvalidDraft:
        raise
    except (KeyError, TypeError, AttributeError, ValueError, IndexError, RecursionError):
        raise InvalidDraft("Incomplete local pilot task or receipt.") from None
    name = public(name, LABEL)
    require(name not in pins, "Choose a Case name distinct from the selected components.")
    meta, status = task["metadata"], task["status"]
    uid = public(meta["uid"], r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")
    execution = status["executionId"]
    change = status["run"]["codeChange"]
    return {
        "apiVersion": API,
        "kind": "CatalogEntry",
        "metadata": {"namespace": meta["namespace"], "name": name},
        "spec": {
            "category": "Case",
            "enabled": False,
            "reviewRequired": True,
            "displayName": name,
            "version": public(version, VERSION),
            "description": public(lesson, r".{1,240}"),
            "reference": (
                f"hybridteam://local-codex/engineering/tasks/{uid}/generations/{meta['generation']}"
                f"/runs/{execution}"
            ),
            "components": list(pins),
            "componentVersions": pins,
            "settings": {
                "applicability": public(applicability, r".{1,240}"),
                "counterexample": public(counterexample, r".{1,240}"),
                "taskUID": uid,
                "taskGeneration": str(meta["generation"]),
                "executionId": execution,
                "reviewScope": "local-codex-pilot",
                "reviewedBy": status["evaluation"]["by"],
                "ownerVerdict": status["evaluation"]["verdict"],
                "evidenceDigest": meta["annotations"][REVIEWED],
                "originRevision": status["plan"]["origin"]["revision"],
                "baseCommit": change["baseCommit"],
                "patchSha256": change["patchSha256"],
                "candidateSha256": change["candidateSha256"],
                "modelSource": status["run"]["modelSource"],
            },
        },
    }
