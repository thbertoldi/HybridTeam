"""Project-scoped delivery reviews. Runtime observations and supporting material have distinct origins."""

import base64
import binascii
import hashlib
import json
import re
import struct
import unicodedata
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .delivery_inputs import delivery_inputs, skill_sent
from .rancher import SOURCE_KEYS, phase
from .store import now

ATTACHMENTS = "hybridteam.local/review-items"
REVIEWED = "hybridteam.local/reviewed-evidence"
MAX_ITEMS = 12
MAX_PNG = 1024 * 1024
HEX = r"^[0-9a-f]{64}$"

# These hints affect presentation only. They never select an executor or grant an operation.
CAPABILITIES = {
    "code.review": "review",
    "code.revise": "change",
    "docs.write": "docs",
    "design.compare": "design",
    "tests.design": "tests",
}
TOPICS = {
    "ui": r"ui|ux|screenshots?|screens?|visual diff|layouts?|front[ -]?end|user interface|telas?|capturas?|interface grafica",
    "performance": r"performance|benchmarks?|latency|throughput|p95|p99|desempenho|latencia|vazao",
    "infrastructure": r"infrastructure|infraestrutura|kubernetes|terraform|deployment|rollout|helm|rbac|gvisor",
    "design": r"architecture|diagrams?|decision flow|data flow|arquitetura|diagramas?|fluxo de dados",
    "tests": r"regression|regressao|unit tests?|test cases?|testes? de unidade|expected (?:output|result)",
}


def topics(text):
    text = "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))
    return [key for key, pattern in TOPICS.items() if re.search(r"\b(?:" + pattern + r")\b", text)]


def profiles(task):
    spec, status = task["spec"], task["status"]
    plan = status.get("plan") or {}
    source = plan.get("source") or spec.get("requirements", {}).get("source")
    if source in ("supplied", "project") or (not source and status.get("classification") == "ci-report"):
        return ["ci"]
    brief = spec.get("brief") or status.get("brief") or {}
    result = topics(" ".join(brief.get(k, "") for k in ("outcome", "acceptance")))
    caps = set(plan.get("requiredCapabilities") or (status.get("fit") or {}).get("capabilities") or [])
    for item in plan.get("components") or []:
        if item.get("category") == "Skill":
            caps.update(item.get("capabilities") or [])
    result.extend(value for cap, value in CAPABILITIES.items() if cap in caps and value not in result)
    return result or ["general"]


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def binding(task):
    meta, status, spec = task["metadata"], task["status"], task["spec"]
    run = status.get("run") or {}
    execution = status.get("executionId")
    if (
        phase(task) not in ("Succeeded", "Failed")
        or not meta.get("uid")
        or not execution
        or run.get("executionId") != execution
    ):
        return None
    return fingerprint(
        [
            meta.get("namespace"),
            meta["uid"],
            {k: v for k, v in (meta.get("annotations") or {}).items() if k in SOURCE_KEYS},
            spec.get("requestedBy"),
            spec.get("request"),
            execution,
            spec.get("brief") or status.get("brief"),
            spec.get("requirements"),
            status.get("plan"),
            run,
        ]
    )


def references(task):
    raw = (task["metadata"].get("annotations") or {}).get(ATTACHMENTS, "")
    if not raw:
        return []
    ids = raw.split(",")
    if len(ids) > MAX_ITEMS or len(set(ids)) != len(ids) or any(not re.fullmatch(HEX, key) for key in ids):
        return None
    return ids


def proposals(result, criteria=()):
    """Decode bounded plain-text illustrations. Never produce check outcomes from model output."""
    if not isinstance(result, str):
        return []
    items = []
    for block, chunk in enumerate(result[:48000].split("```")[1:-1:2]):
        kind, _, body = chunk.strip().partition("\n")
        if kind.strip() == "flow":
            steps = [s.strip() for s in body.split("->")]
            if 2 <= len(steps) <= 10 and all(s and len(s) <= 120 and "\n" not in s for s in steps):
                items.append({"kind": "flow", "steps": steps, "block": block})
        elif kind.strip() in ("test-cases", "evidence-plan"):
            rows = [[s.strip() for s in line.strip("|").split("|")] for line in body.splitlines()]
            if 1 <= len(rows) <= 24 and all(
                len(row) == 3 and all(0 < len(s) <= 500 for s in row) for row in rows
            ):
                if kind.strip() == "test-cases":
                    items.append({"kind": "cases", "rows": rows, "block": block})
                elif all(
                    cid in criteria and view in {"screenshots", "test", "flow", "measurement"}
                    for cid, view, _ in rows
                ):
                    items.append({"kind": "plan", "rows": rows, "block": block})
        if len(items) == 4:
            break
    return items


def verified_record(key, row):
    try:
        record = json.loads(row["summary"])
    except ValueError:
        return None
    if fingerprint([key, row["actor"], record]) == row["id"]:
        return record
    return None


def criterion_signal(items):
    """Point to the most useful source to inspect. Never infer a verdict from free text."""
    observation = material = None
    for item in items:
        content = item["content"]
        kind = content["kind"]
        if kind == "test" and content["expected"] != content["observed"]:
            return {"kind": "text-differs", "item": item["id"]}
        if kind == "lab" and (
            content["httpStatus"] != 409 or not content["draftPreserved"] or content["submissions"] != 0
        ):
            return {"kind": "unexpected-lab", "item": item["id"]}
        if kind in ("test", "lab", "measurement"):
            observation = observation or {"kind": "observation", "item": item["id"]}
        elif kind in ("screenshots", "flow"):
            material = material or {"kind": "material", "item": item["id"]}
    if observation or material:
        return observation or material
    if items:
        return {"kind": "links-only", "item": items[0]["id"]}
    return {"kind": "missing"}


def review(task, store):
    status, spec = task["status"], task["spec"]
    brief = spec.get("brief") or status.get("brief") or {}
    lines = [line.strip() for line in brief.get("acceptance", "").splitlines() if line.strip()]
    views = profiles(task)
    criteria = [
        {"id": f"C{i}", "text": line, "topics": topics(line) if views != ["ci"] else []}
        for i, line in enumerate(lines, 1)
    ]
    key = binding(task)
    ids = references(task)
    items = []
    if key and ids:
        rows = store.rows("SELECT id, actor, created, summary FROM evidence WHERE binding=?", (key,))
        by_id = {row["id"]: row for row in rows}
        for uid in ids:
            row = by_id.get(uid)
            if row and (record := verified_record(key, row)):
                items.append({**record, "id": uid, "by": row["actor"], "at": row["created"]})
    run = status.get("run") or {}
    mismatch = bool(
        run.get("executionId") and status.get("executionId") and run["executionId"] != status["executionId"]
    )
    unavailable = mismatch or ids is None or len(items) != len(ids)
    digest = fingerprint([key, ids]) if key and not unavailable else None
    if run:
        for criterion in criteria:
            linked = [item for item in items if item["criterion"] == criterion["id"]]
            criterion["signal"] = criterion_signal(linked) if digest else {"kind": "unavailable"}
    recorded = (task["metadata"].get("annotations") or {}).get(REVIEWED)
    planner = key and any(
        c.get("category") == "Skill"
        and "evidence.prepare" in c.get("capabilities", [])
        and skill_sent(c, run)
        for c in (status.get("plan") or {}).get("components", [])
    )
    ids_for_plan = {c["id"] for c in criteria} if planner else set()
    examples = proposals(run.get("result"), ids_for_plan) if not run.get("missingInput") else []
    return {
        "profiles": views,
        "inputs": delivery_inputs(task, bool(key)),
        "labTarget": fingerprint(["lab-v1", key]) if key and not unavailable else None,
        "criteria": criteria,
        "items": items,
        "digest": digest,
        "proposals": examples,
        "unavailable": unavailable,
        "reviewedDigest": recorded,
        "limit": MAX_ITEMS,
    }


class StrictInput(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


Short = Annotated[str, Field(min_length=1, max_length=120)]


class Comparison(StrictInput):
    kind: Literal["screenshots"]
    before: str
    after: str


class LabResult(StrictInput):
    """Owner-imported observations. These cannot add a passed check to the runtime receipt."""

    kind: Literal["lab"]
    target: str = Field(pattern=HEX)
    criterion: str = Field(pattern=r"^C[1-9][0-9]{0,3}$")
    scenario: Literal["source-changed", "source-paused"]
    scope: Literal["feature", "persistent"]
    environment: Short
    trial: Short
    build: str = Field(pattern=HEX)
    browser: Short
    started: int = Field(gt=0, le=4_102_444_800)
    finished: int = Field(gt=0, le=4_102_444_800)
    sourceBefore: str = Field(pattern=HEX)
    sourceAfter: str = Field(pattern=HEX)
    httpStatus: int = Field(ge=100, le=599)
    draftPreserved: bool
    submissions: int = Field(ge=0, le=10000)
    before: str
    after: str
    beforeSHA256: str = Field(pattern=HEX)
    afterSHA256: str = Field(pattern=HEX)


class Flow(StrictInput):
    kind: Literal["flow"]
    steps: list[Short] = Field(min_length=2, max_length=10)


class Measurement(StrictInput):
    kind: Literal["measurement"]
    unit: str = Field(min_length=1, max_length=24)
    before: float = Field(ge=0, le=1e15, allow_inf_nan=False)
    after: float = Field(ge=0, le=1e15, allow_inf_nan=False)


class TestReport(StrictInput):
    kind: Literal["test"]
    expected: str = Field(min_length=1, max_length=1000)
    observed: str = Field(min_length=1, max_length=1000)


# Match the entire page, including its provider and resource type. Keep the
# existing PR format so previously recorded links retain their identity.
GITHUB_PAGE = r"^https://github\.com/[a-zA-Z0-9-]{1,39}/[a-zA-Z0-9_-][a-zA-Z0-9_.-]{0,99}/"
GITLAB_PAGE = r"^https://gitlab\.com/(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,99}/){2,}-/"
PAGE_ID = r"[1-9][0-9]{0,12}$"


class PullRequest(StrictInput):
    kind: Literal["pull-request"]
    url: str = Field(max_length=300, pattern=GITHUB_PAGE + "pull/" + PAGE_ID)


class ActionsRun(StrictInput):
    kind: Literal["github-actions-run"]
    url: str = Field(max_length=300, pattern=GITHUB_PAGE + "actions/runs/" + PAGE_ID)


class GitHubIssue(StrictInput):
    kind: Literal["github-issue"]
    url: str = Field(max_length=300, pattern=GITHUB_PAGE + "issues/" + PAGE_ID)


class MergeRequest(StrictInput):
    kind: Literal["gitlab-merge-request"]
    url: str = Field(max_length=300, pattern=GITLAB_PAGE + "merge_requests/" + PAGE_ID)


class GitLabPipeline(StrictInput):
    kind: Literal["gitlab-pipeline"]
    url: str = Field(max_length=300, pattern=GITLAB_PAGE + "pipelines/" + PAGE_ID)


OwnerLink = PullRequest | ActionsRun | GitHubIssue | MergeRequest | GitLabPipeline


class Attachment(StrictInput):
    uid: Short
    revision: Short
    digest: str = Field(pattern=HEX)
    criterion: str = Field(pattern=r"^C[1-9][0-9]{0,3}$")
    title: Short
    note: str = Field(min_length=1, max_length=1000)
    content: Comparison | Flow | Measurement | TestReport | LabResult | OwnerLink = Field(discriminator="kind")


async def attachment_input(request: Request):
    data = bytearray()
    async for chunk in request.stream():
        if len(data) + len(chunk) > 3 * 1024 * 1024:
            raise HTTPException(413, "The evidence request exceeds 3 MiB.")
        data.extend(chunk)
    try:
        return Attachment.model_validate_json(data)
    except ValidationError:
        raise HTTPException(
            422,
            "Provide the criterion, title, source note and complete evidence fields.",
        ) from None


def png(value):
    try:
        data = base64.b64decode(value, validate=True)
    except (ValueError, binascii.Error):
        data = b""
    if (
        not 45 <= len(data) <= MAX_PNG
        or not data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        or not data.endswith(b"\x00\x00\x00\x00IEND\xaeB\x60\x82")
    ):
        raise HTTPException(422, "Use a PNG capture up to 1 MiB per image.")
    width, height = struct.unpack(">II", data[16:24])
    if not (0 < width <= 4096 and 0 < height <= 4096 and width * height <= 8_000_000):
        raise HTTPException(422, "Use captures up to 4096 pixels per side and 8 megapixels.")
    # Check framing and checksums without decoding untrusted pixels in the API.
    offset, pixels = 8, 0
    while offset + 12 <= len(data):
        length, chunk = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + length
        if (
            end + 4 > len(data)
            or chunk in (b"acTL", b"fcTL", b"fdAT")
            or (chunk == b"IHDR" and offset != 8)
            or binascii.crc32(data[offset + 4 : end]) != struct.unpack_from(">I", data, end)[0]
        ):
            break
        if chunk == b"IDAT":
            pixels += length
        offset = end + 4
        if chunk == b"IEND":
            break
    if offset != len(data) or not pixels:
        raise HTTPException(422, "Use a complete, static PNG capture.")
    return data, {
        "width": width,
        "height": height,
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def intact_capture(record, side, data):
    return bool(
        data
        and record
        and record["content"]["kind"] in ("screenshots", "lab")
        and hashlib.sha256(data).hexdigest() == record["content"][side]["sha256"]
    )


def checked_review(task, store, expected, *, verify_images=False):
    report = review(task, store)
    if report["unavailable"] or expected != report["digest"]:
        raise HTTPException(
            409,
            "The evidence changed or is incomplete. Reload and inspect it before continuing.",
        )
    if verify_images:
        for item in report["items"]:
            if item["content"]["kind"] not in ("screenshots", "lab"):
                continue
            row = store.one("SELECT before_png, after_png FROM evidence WHERE id=?", (item["id"],))
            if not row or not all(
                intact_capture(item, side, row[side + "_png"]) for side in ("before", "after")
            ):
                raise HTTPException(409, "A capture is missing or has changed. Check the evidence store.")
    return report


def stage_evidence(task, store, actor, body, *, runner=None):
    """Store a candidate row. Only a successful project patch publishes its ID.

    Runner provenance comes exclusively from the operator process. The browser
    request schema rejects this field, including on manual lab imports.
    """
    meta, spec = task["metadata"], task["spec"]
    key = binding(task)
    if (
        not key
        or meta["uid"] != body.uid
        or meta["resourceVersion"] != body.revision
        or spec.get("evaluation")
        or task["status"].get("evaluation")
    ):
        raise HTTPException(409, "Review the current delivery before attaching evidence.")
    report = checked_review(task, store, body.digest)
    if body.criterion not in {c["id"] for c in report["criteria"]}:
        raise HTTPException(422, "Choose a confirmed acceptance criterion.")
    ids = references(task)
    record = body.model_dump(include={"title", "note", "criterion", "content"})
    images = {}
    if isinstance(body.content, LabResult):
        lab = body.content
        if lab.target != report["labTarget"] or lab.criterion != body.criterion:
            raise HTTPException(409, "This lab result belongs to another delivery or criterion.")
        if lab.finished < lab.started or (lab.sourceBefore == lab.sourceAfter) != (
            lab.scenario == "source-paused"
        ):
            raise HTTPException(422, "Inconsistent lab timing or input revisions.")
    if isinstance(body.content, (Comparison, LabResult)):
        for side in ("before", "after"):
            images[side], record["content"][side] = png(record["content"][side])
            if isinstance(body.content, LabResult) and (
                record["content"][side]["sha256"] != record["content"][side + "SHA256"]
            ):
                raise HTTPException(422, "This capture does not match the lab manifest.")
    if runner is not None:
        record["runner"] = runner
    uid = fingerprint([key, actor, record])
    if uid in ids or len(ids) >= MAX_ITEMS:
        raise HTTPException(
            409,
            "This item is already attached or the review has reached its item limit.",
        )

    # Only IDs published by the conditional downstream patch are visible. A stale patch
    # can leave a local, unreachable row. Limit these as well as the visible items.
    with store.db(write=True) as db:
        if (
            db.execute("SELECT count(*) FROM evidence WHERE binding=?", (key,)).fetchone()[0]
            >= MAX_ITEMS * 2
        ):
            raise HTTPException(409, "The local evidence limit for this execution has been reached.")
        db.execute(
            "INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?,?,?)",
            (
                uid,
                key,
                actor,
                now(),
                json.dumps(record),
                images.get("before"),
                images.get("after"),
            ),
        )
    return uid


def register_evidence(app, rancher, store, session):
    @app.post("/api/tasks/{name}/evidence")
    def attach(
        name: str,
        user: Annotated[dict, Depends(session)],
        body: Annotated[Attachment, Depends(attachment_input)],
    ):
        token = user["token"]
        task = rancher.task(token, name)
        spec = task["spec"]
        if user["owner"] != spec["requestedBy"] or not rancher.permitted(
            token, "patch", "engineeringtasks", name
        ):
            raise HTTPException(403, "Only the task owner with edit permission can add evidence.")
        uid = stage_evidence(task, store, user["owner"], body)
        ids = references(task)
        return rancher.patch(token, task, {}, annotations={ATTACHMENTS: ",".join([*ids, uid])})

    @app.get("/api/tasks/{name}/evidence/{item}/{side}")
    def screenshot(
        name: str, item: str, side: Literal["before", "after"], user: Annotated[dict, Depends(session)]
    ):
        task = rancher.task(user["token"], name)
        key = binding(task)
        if not key or item not in (references(task) or []):
            raise HTTPException(404, "Capture unavailable.")
        column = "before_png" if side == "before" else "after_png"
        row = store.one(
            f"SELECT {column}, id, actor, summary FROM evidence WHERE binding=? AND id=?",
            (key, item),
        )
        if not row or not intact_capture(verified_record(key, row), side, row[column]):
            raise HTTPException(404, "Capture unavailable.")
        return Response(row[column], media_type="image/png")
