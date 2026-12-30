"""Infer review topics from the brief and planned capabilities, independent of the executor."""

import re
import unicodedata

from .task_granularity import preview_scope

# These hints affect presentation only. They never select an executor or grant an operation.
CAPABILITIES = {
    "code.review": "review",
    "code.revise": "change",
    "docs.write": "docs",
    "design.compare": "design",
    "tests.design": "tests",
}
TOPICS = {
    "ui": r"ui|ux|screenshots?|screens?|visual diff|layouts?|front[ -]?end|user interface|before(?: and |-and-)after images|telas?|capturas?|interface grafica|imagens (?:de )?antes e depois",
    "performance": r"performance|benchmarks?|latency|throughput|p95|p99|desempenho|latencia|vazao",
    "infrastructure": r"infrastructure|infraestrutura|kubernetes|terraform|deployment|rollout|helm|rbac|gvisor",
    "design": r"architecture|diagrams?|flow ?charts?|decision flow|data flow|arquitetura|diagramas?|fluxogramas?|fluxo de dados",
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


def expected_evidence(text, profiles):
    if "ci" in profiles:
        return ["report"]
    subjects = topics(text)
    if not subjects:
        work = {
            "change": ["patch", "test"],
            "docs": ["document"],
            "review": ["findings"],
            "tests": ["test"],
        }
        for profile in profiles:
            if profile in work:
                return work[profile]
        subjects = profiles
    by_topic = {
        "ui": "screenshots",
        "performance": "measurement",
        "infrastructure": "flow",
        "design": "flow",
        "tests": "test",
    }
    kinds = (by_topic[key] for key in subjects if key in by_topic)
    return list(dict.fromkeys(kinds)) or ["artifact"]


def contract_preview(task, brief=None, *, report=False):
    """Explain the review, without changing a plan or granting any capabilities."""
    spec, status = task["spec"], task.get("status") or {}
    plan = status.get("plan") or {}
    run = status.get("run") or {}
    brief = (spec.get("brief") or status.get("brief") or {}) if brief is None else brief
    view = profiles({"spec": {**spec, "brief": brief}, "status": status})
    if report or "ci" in view:
        kind = "ci"
    elif run.get("codeChange") or plan.get("agent") == "codex-patch-author":
        kind = "change"
    elif run.get("document") or status.get("classification") == "document":
        kind = "docs"
    elif status.get("reviewType") == "change":
        kind = "change"
    else:
        capabilities = set(plan.get("requiredCapabilities") or (status.get("fit") or {}).get("capabilities") or [])
        kind = next((name for key, name in CAPABILITIES.items() if key in capabilities), view[0])
    work = [kind] if kind != "general" else view
    # Topic words inside a code requirement (e.g. enum values) cannot turn
    # a scoped regression check into a screenshot.
    fixed_test = kind == "change" and (
        status.get("reviewType") == "change" or plan.get("agent") == "codex-patch-author"
    )
    default = expected_evidence("", work)
    criteria = []
    for line in filter(None, map(str.strip, brief.get("acceptance", "").splitlines())):
        criteria.append({
            "id": f"C{len(criteria) + 1}",
            "text": line,
            "topics": [] if kind == "ci" or fixed_test else topics(line),
            "expected": default if fixed_test else expected_evidence(line, work),
        })
    preview = {"type": kind, "expected": default, "criteria": criteria}
    if kind != "ci" and (scope := preview_scope(brief.get("outcome", ""), len(criteria) > 1)):
        preview["scope"] = scope
    return preview
