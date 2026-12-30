"""Project inputs with separate attribution for intake, planning, dispatch and destination reads."""

import hashlib
import json


def digest(value):
    text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def _skill_delivery(component, run):
    settings = component.get("settings", {})
    text = settings.get("instructions") or settings.get("instruction") or ""
    if not text.strip():
        return "planned", None
    checksum = digest(text)
    matches = [item for item in run.get("skills") or []
               if item.get("name") == component.get("name") and item.get("version") == component.get("version")]
    if not matches:
        return "planned", checksum
    if len(matches) != 1 or matches[0].get("instructions") != text or matches[0].get("sha256") != checksum:
        return "mismatch", checksum
    return "sent", checksum


def skill_sent(component, run):
    return _skill_delivery(component, run)[0] == "sent"


def project_reads(plan, run, record):
    """Only link a retrieved input to the selected record and a completed, correlated read."""
    sources = [
        c for c in plan.get("components", []) if c.get("category") == "KnowledgeSource" and c.get("name")
    ]
    calls = {
        c.get("id")
        for c in run.get("toolCalls", [])
        if c.get("name", "").endswith("read_ci_report") and not c.get("pending") and c.get("id")
    }
    for component in sources:
        settings = component.get("settings") or {}
        if not record or settings.get("record") != record:
            continue
        for item in run.get("evidence") or []:
            if (
                item.get("operation") != "read_ci_report"
                or item.get("httpStatus") != 200
                or item.get("outcome") != "Allowed"
                or item.get("toolCallId") not in calls
                or not all(item.get(k) for k in ("receiptId", "sha256", "uid", "resourceVersion"))
                or item.get("modelChoice", {}).get("executionId") != run.get("executionId")
                or settings.get("resource") != f"{item.get('namespace')}/{item.get('resource')}"
            ):
                continue
            yield {
                "label": component.get("displayName") or component["name"],
                "entry": component["name"],
                "version": component.get("version"),
                "role": "read",
                "sha256": item["sha256"],
                "detail": f"{settings['resource']} · resource version {item['resourceVersion']}",
                "receipt": item["receiptId"],
                "call": item["toolCallId"],
                "uid": item["uid"],
            }


def _valid_hex(value, length):
    return isinstance(value, str) and len(value) == length and all(c in "0123456789abcdef" for c in value)


def _source_file_inputs(plan, run):
    commit, files = plan.get("baseCommit"), plan.get("sourceFiles")
    if not _valid_hex(commit, 40) or not isinstance(files, list):
        return
    change, digests = run.get("codeChange"), run.get("inputDigests")
    actual_commit = change.get("baseCommit") if isinstance(change, dict) else None
    actual_files = digests.get("files") if isinstance(digests, dict) else None
    for item in files:
        if not isinstance(item, dict):
            continue
        path, checksum = item.get("path"), item.get("sha256")
        if (
            not isinstance(path, str)
            or not path.isprintable()
            or "\\" in path
            or (path[:1].isalpha() and path[1:2] == ":")
            or any(part.strip() in ("", ".", "..") for part in path.split("/"))
            or not _valid_hex(checksum, 64)
        ):
            continue
        actual = actual_files.get(path) if isinstance(actual_files, dict) else None
        if not _valid_hex(actual_commit, 40) or not _valid_hex(actual, 64):
            role = "planned"
        elif actual_commit == commit and actual == checksum:
            role = "sent"
        else:
            role = "mismatch"
        yield {"label": path, "role": role, "sha256": checksum, "detail": f"Git commit {commit}"}


def delivery_inputs(task, matched):
    spec, status = task["spec"], task["status"]
    plan, req = status.get("plan") or {}, spec.get("requirements") or {}
    run = (status.get("run") or {}) if matched else {}
    ann = task["metadata"].get("annotations") or {}
    rows = []
    if ann.get("hybridteam.local/source"):
        rows.append(
            {
                "label": "Imported activity",
                "role": "origin",
                "activity": ann["hybridteam.local/source"],
                "revision": ann.get("hybridteam.local/source-revision"),
            }
        )
    offer, decision = status.get("caseSuggestion") or {}, status.get("caseDecision") or {}
    if decision.get("used") is True and offer.get("id") and decision.get("suggestionId") == offer["id"]:
        case = offer.get("case") or {}
        if case.get("name"):
            rows.append(
                {
                    "label": "Case check in the brief",
                    "role": "intake",
                    "entry": case["name"],
                    "version": case.get("version"),
                    "generation": case.get("generation"),
                    "uid": case.get("uid"),
                    "detail": decision.get("decision"),
                }
            )
    case = (plan.get("adaptation") or {}).get("case")
    if case and case.get("name"):
        rows.append(
            {
                "label": "Case used to compose the plan",
                "role": "planning",
                "entry": case["name"],
                "version": case.get("version"),
                "uid": case.get("uid"),
                "generation": case.get("generation"),
                "detail": "Retained pins · " + ", ".join(plan["adaptation"].get("retained") or []),
            }
        )
    reference = plan.get("memoryReference")
    if isinstance(reference, dict) and _valid_hex(reference.get("digest"), 64):
        checksum = digest(reference)
        role = "planned"
        if spec.get("referenceDigest") != reference["digest"]:
            role = "mismatch"
        elif run.get("referenceDigest") or run.get("referenceSha256"):
            matches = (
                run.get("referenceDigest") == reference["digest"]
                and run.get("referenceSha256") == checksum
                and _valid_hex(plan.get("promptSha256"), 64)
                and run.get("promptSha256") == plan["promptSha256"]
            )
            role = "sent" if matches else "mismatch"
        rows.append(
            {
                "label": "Reviewed reference",
                "detail": f"{reference.get('title')} · R{reference.get('revision')}",
                "field": "memoryReference",
                "role": role,
                "sha256": checksum,
            }
        )
    fields = [
        ("request", "Original request", spec.get("request")),
        ("brief", "Confirmed brief", spec.get("brief") or status.get("brief")),
    ]
    source = plan.get("source") or req.get("source")
    if source == "brief":
        fields.append(("materials", "Supplied materials", req.get("materials")))
    if source == "supplied":
        fields.append(("suppliedReport", "Supplied CI report", req.get("report")))
    if source == "project":
        fields.append(("record", "Requested record ID", req.get("record")))
    for field, label, value in fields:
        if not value:
            continue
        checksum = digest(value)
        recorded = (run.get("inputDigests") or {}).get(field)
        # Older receipts include the supplied report or materials digest alone.
        for item in run.get("evidence") or []:
            if (
                field == "materials"
                and item.get("operation") == "Deliver the engineering artifact in the task"
            ):
                recorded = recorded or item.get("materialsSHA256")
            if field == "suppliedReport" and item.get("operation") == "Receive supplied report":
                recorded = recorded or item.get("sha256")
        role = "sent" if recorded == checksum else "mismatch" if recorded else "recorded"
        rows.append({"label": label, "role": role, "field": field, "sha256": checksum})
    for item in plan.get("components") or []:
        if item.get("category") != "Skill" or not item.get("name"):
            continue
        role, checksum = _skill_delivery(item, run)
        rows.append(
            {
                "label": item.get("displayName") or item["name"],
                "role": role,
                "sha256": checksum,
                "entry": item["name"],
                "version": item.get("version"),
                "generation": item.get("generation"),
                "uid": item.get("uid"),
                "skill": True,
            }
        )
    if source == "project":
        rows.extend(project_reads(plan, run, req.get("record")))
    origin = plan.get("origin")
    revision = origin.get("revision") if isinstance(origin, dict) else None
    linked = (
        ann.get("hybridteam.local/source")
        and _valid_hex(revision, 64)
        and revision == ann.get("hybridteam.local/source-revision")
    )
    for row in _source_file_inputs(plan, run):
        if linked and row["role"] == "sent":
            row["sourceFile"] = {"path": row["label"], "commit": plan["baseCommit"]}
        rows.append(row)
    return rows
