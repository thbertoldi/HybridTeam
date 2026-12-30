"""Project-scoped delivery reviews. Runtime observations and supporting material have distinct origins."""

import base64
import binascii
import hashlib
import json
import re
import struct
from typing import Annotated, Literal

from fastapi import Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .artifacts import MAX_PNG
from .delivery_inputs import delivery_inputs, skill_sent
from .delivery_profiles import contract_preview, profiles
from .rancher import SOURCE_KEYS, phase
from .store import now

ATTACHMENTS = "hybridteam.local/review-items"
REVIEWED = "hybridteam.local/reviewed-evidence"
MAX_ITEMS = 12
HEX = r"^[0-9a-f]{64}$"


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


def document_passages(document, criteria):
    """Return reading aids only. A unique excerpt in a receipt says nothing about its correctness."""
    text = document.get("artifact")
    if not isinstance(text, str):
        return {}
    valid = {c["id"] for c in criteria}
    passages = {}
    if "criterionLinks" in document:
        links = document["criterionLinks"]
        if not isinstance(links, list):
            return {}
        for link in links:
            if not isinstance(link, dict):
                continue
            key, quote = link.get("criterion"), link.get("quote")
            if not isinstance(key, str) or key not in valid:
                continue
            if key in passages or not isinstance(quote, str) or not quote.strip():
                passages[key] = None
                continue
            start = text.find(quote)
            passages[key] = (
                {"text": quote, "source": "agent"}
                if start >= 0 and text.find(quote, start + 1) < 0 else None
            )
    elif "```" not in text:
        # Historical documents may explicitly name a criterion in a section heading.
        # Never pair a checklist with criteria by array position.
        headers = list(re.finditer(r"(?m)^#{1,3}[ \t]+([^\r\n]+)", text))
        for index, header in enumerate(headers):
            marker = re.match(r"(C[1-9][0-9]*)\b", header.group(1))
            if not marker or (key := marker.group(1)) not in valid:
                continue
            end = headers[index + 1].start() if index + 1 < len(headers) else len(text)
            passage = text[header.start():end].strip()
            passages[key] = (
                {"text": passage, "source": "heading"}
                if key not in passages and text[header.end():end].strip() else None
            )
    return {key: value for key, value in passages.items() if value}


def review(task, store, *, history=False):
    status, spec = task["status"], task["spec"]
    brief = spec.get("brief") or status.get("brief") or {}
    preview = contract_preview(task, brief)
    views = profiles(task)
    criteria = preview["criteria"]
    key = binding(task)
    ids = references(task)
    items = []
    if key and ids:
        rows = store.rows("SELECT id, actor, created, summary FROM evidence WHERE binding=?", (key,))
        by_id = {row["id"]: row for row in rows}
        for uid in ids:
            row = by_id.get(uid)
            if row and (record := verified_record(key, row)):
                if not history:
                    record.pop("objectTarget", None)
                if "expiresAt" in record:
                    record["expired"] = now() >= record["expiresAt"]
                items.append({**record, "id": uid, "by": row["actor"], "at": row["created"]})
    run = status.get("run") or {}
    mismatch = bool(
        run.get("executionId") and status.get("executionId") and run["executionId"] != status["executionId"]
    )
    expired = any(item.get("expired") for item in items)
    unavailable = mismatch or ids is None or len(items) != len(ids) or (expired and not history)
    digest = fingerprint([key, ids]) if key and not unavailable else None
    if run:
        document = run.get("document")
        passages = document_passages(document, criteria) if digest and isinstance(document, dict) else {}
        for criterion in criteria:
            if passage := passages.get(criterion["id"]):
                criterion["passage"] = passage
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
        "type": preview["type"],
        "expected": preview["expected"],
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
    criterion: str = Field(pattern=r"^C[1-9][0-9]*$")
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


class GitLabIssue(StrictInput):
    kind: Literal["gitlab-issue"]
    url: str = Field(max_length=300, pattern=GITLAB_PAGE + "issues/" + PAGE_ID)


COMMIT_ID = r"(?:[0-9a-f]{40}|[0-9a-f]{64})$"


class GitHubCommit(StrictInput):
    kind: Literal["github-commit"]
    url: str = Field(max_length=300, pattern=GITHUB_PAGE + "commit/" + COMMIT_ID)


class GitLabCommit(StrictInput):
    kind: Literal["gitlab-commit"]
    url: str = Field(max_length=300, pattern=GITLAB_PAGE + "commit/" + COMMIT_ID)


OwnerLink = PullRequest | ActionsRun | GitHubIssue | MergeRequest | GitLabPipeline | GitLabIssue | GitHubCommit | GitLabCommit


class Attachment(StrictInput):
    uid: Short
    revision: Short
    digest: str = Field(pattern=HEX)
    criterion: str = Field(pattern=r"^C[1-9][0-9]*$")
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


def capture(store, key, uid, side, *, checking=False):
    column = "before_png" if side == "before" else "after_png"
    row = store.one(
        f"SELECT {column}, id, actor, summary FROM evidence WHERE binding=? AND id=?",
        (key, uid),
    )
    record = verified_record(key, row) if row else None
    if not record or record["content"]["kind"] not in ("screenshots", "lab"):
        raise HTTPException(409 if checking else 404, "Capture unavailable.")
    if "expiresAt" in record and now() >= record["expiresAt"]:
        raise HTTPException(409 if checking else 410, "The capture has expired.")
    data = row[column]
    if "objectTarget" in record:
        objects = store.artifacts.objects
        if objects is None or objects.target != record["objectTarget"]:
            raise HTTPException(503, "The original capture store is unavailable.")
        data = objects.get(uid, side)
        if now() >= record["expiresAt"]:
            raise HTTPException(409 if checking else 410, "The capture has expired.")
    if not intact_capture(record, side, data):
        raise HTTPException(409 if checking else 404, "A capture is missing or has changed.")
    return data


def checked_review(task, store, expected, *, verify_images=False, history=False):
    report = review(task, store, history=history)
    if report["unavailable"] or expected != report["digest"]:
        raise HTTPException(
            409,
            "The evidence changed or is incomplete. Reload and inspect it before continuing.",
        )
    if verify_images:
        key = binding(task)
        for item in report["items"]:
            if item["content"]["kind"] not in ("screenshots", "lab"):
                continue
            # A pilot task lookup precedes every image request. Defer remote
            # bytes to the individual GET, but always re-read them for decisions.
            if history and (item.get("expired") or "objectTarget" in item):
                continue
            for side in ("before", "after"):
                capture(store, key, item["id"], side, checking=True)
        if not history and any(now() >= i["expiresAt"] for i in report["items"] if "expiresAt" in i):
            raise HTTPException(409, "A capture expired during review.")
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
    # The deadline belongs to the immutable receipt. Compare the submitted fields
    # separately so a later retry cannot attach the same material twice.
    duplicate = any(
        item["by"] == actor and item.get("runner") == runner
        and all(item.get(field) == value for field, value in record.items())
        for item in report["items"]
    )
    if duplicate or len(ids) >= MAX_ITEMS:
        raise HTTPException(
            409,
            "This item is already attached or the review has reached its item limit.",
        )

    created = now()
    objects = store.artifacts.objects if images else None
    if images and store.artifacts.retention_days:
        record["expiresAt"] = created + store.artifacts.retention_days * 86400
    if objects:
        record["objectTarget"] = objects.target
    uid = fingerprint([key, actor, record])
    count = "SELECT count(*) AS n FROM evidence WHERE binding=?"
    full = "The local evidence limit for this execution has been reached."
    if objects:
        if store.one(count, (key,))["n"] >= MAX_ITEMS * 2:
            raise HTTPException(409, full)
        for side, data in images.items():
            objects.put(uid, side, data)
        images.clear()

    # Only IDs published by the conditional downstream patch are visible. A stale patch
    # can leave a local, unreachable row. Limit these as well as the visible items.
    with store.db(write=True) as db:
        if db.execute(count, (key,)).fetchone()[0] >= MAX_ITEMS * 2:
            raise HTTPException(409, full)
        db.execute(
            "INSERT OR IGNORE INTO evidence VALUES(?,?,?,?,?,?,?)",
            (
                uid,
                key,
                actor,
                created,
                json.dumps(record),
                images.get("before"),
                images.get("after"),
            ),
        )
        if "expiresAt" in record:
            db.execute("INSERT OR IGNORE INTO capture_expiry VALUES(?,?)", (uid, record["expiresAt"]))
    return uid


def register_evidence(app, rancher, store, session, *, pilot=None):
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
        if pilot is not None:
            return pilot.attach_evidence(user, task, body)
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
        return Response(capture(store, key, item, side), media_type="image/png")
