"""Build the exact text shown for consent from an already verified pilot delivery and review."""

import re

# A secret can span several lines. Screen complete values before extracting passages.
_SECRET = re.compile(
    r"-----BEGIN|data:[^\s,]*;base64,|\b(?:bearer\s+|gh[pousr]_|github_pat_|sk-|AKIA|xox[baprs]-)"
    r"|(?:password|passwd|authorization|credentials?|secret|api[ _-]?key|token|senha)[\"']?\s*[:=]"
    r"|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]",
    re.IGNORECASE,
)
# Diff headers and Python decorators contain @, which alone does not identify an address.
_PRIVATE_LINE = re.compile(
    r"://|\bwww\.|\w@|\bmailto:|/home/|/Users/|[a-z]:\\Users\\"
    r"|\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\+\d(?:[ ().-]*\d){9,14}\b|\(\d{2,3}\) *\d{3,5}-\d{4}\b",
    re.IGNORECASE,
)
_WITHHELD = "[Text withheld because it may contain private data or an external link.]"


def private(text):
    """Flag recognizable private data and links in a question or answer."""
    return bool(_SECRET.search(text) or _PRIVATE_LINE.search(text))


def _screen(text):
    if _SECRET.search(text):
        return _WITHHELD
    return "\n".join(_WITHHELD if _PRIVATE_LINE.search(line) else line for line in text.split("\n"))


def _source(key, kind, title, text, criterion=""):
    return {
        "id": key,
        "kind": kind,
        "criterion": criterion,
        "title": title,
        "text": _screen(text),
    }


def _runner(run):
    return "Kubernetes" if run.get("workerPool") == "Kubernetes" else "Local"


def _document(run, criteria):
    document = run["document"]
    artifact = _source("document", "document", "Delivered text", document["artifact"])
    yield artifact
    for criterion in criteria:
        # Only the review resolves unique passages. A checklist's order implies no association.
        if passage := criterion.get("passage"):
            cid = criterion["id"]
            title = "Section marked by the author" if passage["source"] == "heading" else "Author's suggested passage"
            text = passage["text"]
            if artifact["text"] != document["artifact"] and text not in artifact["text"]:
                text = _WITHHELD
            yield _source("passage-" + cid, "document", title, text, cid)
    checks = [
        f"{row['label']} — {_result(row['passed'])}" for row in run["checks"]
        if row["label"] in ("Confirmed inputs", "Document format", "Saved proposal")
    ]
    if checks:
        yield _source(
            "document-checks", "test", f"{_runner(run)} integrity checks",
            "\n".join(checks) + "\nThe claims and their fit to the criteria still need review.",
        )
    yield _source(
        "document-limits", "limitation", "Author's limitations and suggested checks",
        "Limitations\n- " + "\n- ".join(map(_screen, document["limits"]))
        + "\nSuggested checks\n- " + "\n- ".join(map(_screen, document["reviewCriteria"])),
    )


def _result(passed):
    return "passed" if passed else "failed"


def _code(status, report):
    run = status["run"]
    runner = _runner(run)
    module = status["plan"]["check"]["module"]
    patch = run["result"].partition("```diff\n")[2].removesuffix("```")
    blocks = re.split(r"(?=^--- a/[^\n]+\n\+\+\+ b/[^\n]+\n@@ )", patch, flags=re.MULTILINE)[1:]
    for index, (path, block) in enumerate(zip(run["codeChange"]["changedFiles"], blocks, strict=True), 1):
        yield _source(f"patch-{index}", "patch", path, block)

    delivery = run.get("delivery")
    if not delivery:
        # In the single-file receipt, passing the *original* check means reproducing the failure.
        cid = report["criteria"][0]["id"] if len(report["criteria"]) == 1 else ""
        checks = {entry["label"]: entry["observed"] for entry in run["checks"]}
        text = (
            f"Original — {checks['Original · ' + module]}\n"
            f"Proposed version — {checks['Candidate · ' + module]}"
        )
        for proposal in report["proposals"]:
            if proposal["kind"] == "plan":
                for key, _, advice in proposal["rows"]:
                    if key == cid:
                        text += "\nAuthor's suggested check — " + _screen(advice)
        yield _source("test-" + (cid or "module"), "test", f"{runner} regression · {module}", text, cid)
        return

    if "suitePassed" in delivery:
        yield _source(
            "test-module", "test", f"{runner} test module · {module}",
            f"The proposed version {_result(delivery['suitePassed'])} the complete module. "
            "Coverage for each criterion depends on its linked checks.",
        )
    for row in delivery["evidence"]:
        cid = row["criterion"]
        before, after = row["originalPassed"], row["candidatePassed"]
        if isinstance(before, bool) and isinstance(after, bool):
            observation = f"{runner} check in {module}. Original {_result(before)}. Proposed version {_result(after)}."
        else:
            observation = "No automated comparison is linked to this criterion. A human check is needed."
        yield _source(
            "test-" + cid, "test", "Verification · " + cid,
            f"{observation}\nAuthor's explanation — {_screen(row['change'])}"
            f"\nAuthor's suggested check — {_screen(row['verify'])}", cid,
        )
        yield _source("limitation-" + cid, "limitation", "Limit reported by the author", row["limitation"], cid)
    diagram = delivery["diagram"]
    lines = [diagram["title"]]
    for i, step in enumerate(diagram["steps"], 1):
        lines.append(f"{i}. {step['label']} — {step['detail']}")
        if step["alternative"]:
            lines.append("   Alternative — " + step["alternative"])
    cid = diagram["criterion"]
    yield _source("diagram-" + cid, "diagram", "Author's proposed flow", "\n".join(lines), cid)


def _attachment(item):
    # Titles, source notes, capture metadata and link targets can identify people or systems.
    data = item["content"]
    kind = data["kind"]
    if kind == "test":
        text = f"Owner's test report\nExpected — {data['expected']}\nObserved — {data['observed']}"
    elif kind == "measurement":
        text = f"Owner's measurement\nBefore — {data['before']} {data['unit']}\nAfter — {data['after']} {data['unit']}"
    elif kind == "flow":
        text = "Flow described by the owner\n" + " → ".join(data["steps"])
    elif kind in ("screenshots", "lab"):
        text = "Before and after images are excluded. Inspect the attachment for visual changes."
        if kind == "lab":
            text = (
                f"Owner's lab report · {data['scenario']} · {data['scope']} environment\n"
                "Expected HTTP 409, draft preserved and zero submissions.\n"
                f"Reported HTTP {data['httpStatus']}, draft preserved {data['draftPreserved']}, "
                f"submissions {data['submissions']}.\n" + text
            )
    else:
        text = "The owner supplied an external reference. Its URL and contents are excluded and unverified."
    return _source(item["id"], "attachment", "Owner attachment · " + kind, text, item["criterion"])


def sources(task, report):
    """Select review sources without accessing a repository, attachment store or conversation history."""
    status = task["status"]
    run = status["run"]
    document = run.get("document")
    summary = document["summary"] if document else run["result"].partition("```")[0].strip()
    result = [_source("summary", "summary", "Author's summary", summary)]
    for criterion in report["criteria"]:
        cid = criterion["id"]
        result.append(_source(cid, "criterion", "Acceptance criterion " + cid, criterion["text"], cid))
    result.extend(_document(run, report["criteria"]) if document else _code(status, report))
    result.extend(_attachment(item) for item in report["items"])
    return result
