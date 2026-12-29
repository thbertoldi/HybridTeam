"""Infer review topics from the brief and planned capabilities, independent of the executor."""

import re
import unicodedata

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
