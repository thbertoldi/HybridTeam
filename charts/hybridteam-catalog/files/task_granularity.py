"""Describe verifiable results in a brief without assigning or authorizing work."""

import re

INDIRECT = re.compile(
    r"\b(?:not|never|without|don't|avoid|how to|steps to|instructions to|command to|example of|can|may|"
    r"não|nunca|sem|evite|como|passos para|instruções para|comando para|pode)\b", re.IGNORECASE)
CONDITIONAL = re.compile(r"\b(?:if|unless|or|optional(?:ly)?|maybe|se|caso|ou|opcional(?:mente)?|talvez)\b", re.IGNORECASE)
TOGETHER = re.compile(
    r"\b(?:as (?:one|a single) (?:change|deliverable|artifact|document)|"
    r"(?:como|em) uma? únic[ao] (?:alteração|entrega|artefato|documento))\b", re.IGNORECASE)
BOUNDARIES = {
    "dependency": re.compile(
        r"\b(?:(?:depends? on|requires?|after|pending) (?:the |prior )?(?:approval|sign-off|delivery) of|"
        r"(?:depende d[ae]|após|aguarde|requer) (?:a )?(?:aprovação|entrega|liberação) d[ao]s?)\b", re.IGNORECASE),
    "handoff": re.compile(
        r"\b(?:different (?:owners|teams|approvers)|(?:hand off|handoff|transfer) to (?:another|the) (?:team|owner)|"
        r"(?:responsáveis|equipes|aprovadores) (?:diferentes|distint[ao]s)|"
        r"(?:repassar|repasse|transferir|transfira) para (?:outra equipe|outro responsável))\b", re.IGNORECASE),
}

DELIVERABLES = {
    "code.review": "Code review",
    "code.revise": "Proposed code change",
    "design.compare": "Design comparison",
    "docs.write": "Technical documentation",
    "tests.design": "Proposed tests",
}
WRITE = r"write|draft|create|prepare|escreva|escrever|redija|elabore|crie"
REVIEW = r"review|audit|inspect|revise|revisar|avalie|analise"
WRITE_ACTION = re.compile(rf"(?:{WRITE})\b", re.IGNORECASE)
TESTS = WRITE + r"|design|propose|proponha|propor|sugira"
ARTICLE = r"(?:(?:a|an|the|o|os|as|um|uma)\s+)?"


def request_pattern(action, target):
    return re.compile(rf"(?:{action})\s+{ARTICLE}(?:{target})\b", re.IGNORECASE)


# A topic, criterion or installed skill alone cannot establish a new result.
OUTPUT_REQUESTS = [
    ("code.review", "API review", request_pattern(REVIEW, r"(?:contrato da )?(?:apis?|openapi|endpoints?|http contract)")),
    ("code.review", None, request_pattern(REVIEW, r"code|change|patch|diff|código|alteração")),
    ("code.revise", None, request_pattern(WRITE + r"|propose|proponha", r"patch|fix|correção|alteração de código")),
    ("design.compare", None, request_pattern(r"compare|comparar", r"designs?|architectures?|arquiteturas?|alternativas de design")),
    ("docs.write", "Migration guide", request_pattern(WRITE, r"migration guide|guia de migração")),
    ("docs.write", "README", request_pattern(WRITE, r"readme")),
    ("docs.write", None, request_pattern(WRITE, r"documentation|docs|documentação")),
    ("tests.design", "Test plan", request_pattern(TESTS, r"(?:separate )?test plan|plano de testes")),
    ("tests.design", "Test cases", request_pattern(TESTS, r"(?:separate )?test cases|casos de teste")),
    ("tests.design", None, request_pattern(TESTS, r"(?:regression |unit )?(?:tests?|testes?)")),
]


def direct_requests(sentence):
    """A shared writing verb can govern two artifacts, e.g. 'write a README and a migration guide'."""
    writing = False
    for clause in re.split(r",|\b(?:and|then|e|depois)\b", sentence, flags=re.IGNORECASE):
        clause = clause.strip()
        for cap, title, pattern in OUTPUT_REQUESTS:
            if pattern.match(clause) or (writing and pattern.match("write " + clause)):
                yield cap, title or DELIVERABLES[cap]
                writing = bool(WRITE_ACTION.match(clause))
                break
        else:
            writing = False


def analyze_objective(objective):
    """Keep repeated requests, supporting checks and handoffs distinct from new results."""
    results, supporting, boundaries = {}, set(), set()
    for sentence in re.split(r"[.;!?\n]", objective):
        # The Portuguese phrase "como uma única entrega" is a grouping request.
        if INDIRECT.search(TOGETHER.sub("", sentence)) or CONDITIONAL.search(sentence):
            continue
        boundaries.update(name for name, pattern in BOUNDARIES.items() if pattern.search(sentence))
        after = re.search(r"\bafter\b", sentence, re.IGNORECASE)
        if after and re.search(r"\b(?:is|are) (?:approved|delivered)\b", sentence[after.end():], re.IGNORECASE):
            boundaries.add("dependency")
        together = TOGETHER.search(sentence)
        for index, (cap, title) in enumerate(direct_requests(sentence)):
            if index and together:
                supporting.add(cap)
            else:
                results[cap, title] = None
    # A regression check belongs to the fix. A requested test plan can stand on its own.
    checks = ("tests.design", DELIVERABLES["tests.design"])
    if ("code.revise", DELIVERABLES["code.revise"]) in results and checks in results:
        del results[checks]
        supporting.add("tests.design")
    return list(results), supporting, sorted(boundaries)


def proposed_parts(objective, capabilities):
    """Describe one managed plan. Unmatched capabilities remain unconfirmed."""
    requested, supporting, _ = analyze_objective(objective)
    outputs = [cap for cap in DELIVERABLES if cap in capabilities]
    explicit = [(cap, title) for cap, title in requested if cap in outputs]
    accounted = supporting.union(cap for cap, _ in explicit)
    unmatched = [(cap, DELIVERABLES[cap]) for cap in outputs if cap not in accounted]
    if len(explicit) + len(unmatched) < 2:
        return []
    # Separate documents can use the same skill. Preserve the first ID for each capability.
    items, seen = [], set()
    for cap, title in explicit + unmatched:
        key = "part-" + cap.replace(".", "-")
        if cap in seen:
            key += "-" + title.lower().replace(" ", "-")
        items.append({"id": key, "capability": cap, "deliverable": title,
                      "state": "proposed" if len(explicit) >= 2 and cap in accounted else "needs-confirmation"})
        seen.add(cap)
    return items


def preview_scope(objective, multiple_checks):
    """Suggest what to verify before planning, without inferring a dependency from sequence."""
    if not objective.strip():
        return None
    requested, supporting, boundaries = analyze_objective(objective)
    outcomes = [title for _, title in requested] if len(requested) >= 2 else []
    if boundaries or outcomes or supporting or multiple_checks:
        return {"outcomes": outcomes, "boundaries": boundaries}
    return None
