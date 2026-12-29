"""Describe the engineering delivery and its required evidence before selecting an executor."""

import re

from planner import filled

# Definitions match the confirmed outcome and capability fit. A required run
# can also be stated in acceptance or constraints. Materials are always data.
FAMILIES = {
    "api-review": {
        "version": "1", "capabilities": ["code.review", "engineering.deliver"],
        "outcome": r"\b(?:review|audit|inspect|revisar?|revise|revisão|avalie|anali[sz]e)\b"
                   r"[^.;\n]{0,55}\b(?:apis?|openapi|endpoints?|http contract)\b|\bapi (?:contract )?review\b",
        "deliverable": "API review with findings and their impact on callers",
        "operation": "Review the supplied API contract",
        "input": "the API contract, endpoint behavior or relevant excerpt",
        "evidence": "Trace each finding to a supplied endpoint, field or expression and explain the client impact.",
        "kind": "source-comparison", "verifier": "owner-review",
    },
    "migration-guide": {
        "version": "1", "capabilities": ["docs.write", "engineering.deliver"],
        "outcome": r"\b(?:migrat(?:e|ion|ing)|migra(?:r|ção|cao))\b",
        "deliverable": "Migration guide with before and after examples",
        "operation": "Write a migration guide",
        "input": "the previous and replacement behavior or a description of the change",
        "evidence": "Map each migration step and example to the supplied change. Label untested examples.",
        "kind": "source-comparison", "verifier": "owner-review",
    },
    "architecture-decision": {
        "version": "1", "capabilities": ["design.compare", "engineering.deliver", "docs.write"],
        "outcome": r"\b(?:architectur\w*|arquitet\w*|adr|design alternatives|alternativas de design)\b",
        "deliverable": "Architecture decision with alternatives and trade-offs",
        "operation": "Compare designs and recommend an option",
        "input": "the decision context and relevant project constraints",
        "evidence": "Connect the recommendation to constraints, label estimates and identify what would reverse the choice.",
        "kind": "decision-rationale", "verifier": "owner-review",
    },
    "test-proposal": {
        "version": "1", "capabilities": ["tests.design", "engineering.deliver"],
        "outcome": r"\b(?:propose|design|draft|write|suggest|create|generate|prepare|plan|proponha|propor|"
                   r"proposta|escreva|escrever|crie|criar|sugira|gere|elabore|planeje|plano|casos|cenários)\b"
                   r".{0,80}\b(?:tests?|testes?)\b|\btest (?:cases?|plan|proposal)\b",
        "deliverable": "Proposed test cases with expected outcomes",
        "operation": "Design tests without running them",
        "input": "the behavior to test and its expected result",
        "evidence": "Relate each proposed input and expected outcome to the behavior, including a boundary or control case.",
        "kind": "proposed-tests", "verifier": "owner-review",
    },
    "test-execution": {
        "version": "1", "capabilities": ["tests.execute"],
        "outcome": r"\b(?:tests?|testes?)\b",
        "deliverable": "Test results from an authorized run",
        "operation": "Execute tests and report observed results",
        "input": "the test target, revision and test cases",
        "evidence": "A runner must record the target revision, command, actual results and failures.",
        "kind": "observed-run", "verifier": "authorized-runner",
    },
    "tests": {
        "version": "1", "capabilities": ["tests.design"],
        "outcome": r"\b(?:tests?|testes?)\b",
        "deliverable": "Test scope to confirm",
        "operation": "Clarify the test request",
        "input": "the behavior to test",
        "evidence": "Confirm whether expected outcomes suffice or observed results are required.",
        "kind": "clarification", "verifier": "confirm-test-scope",
    },
    "engineering": {
        "version": "1",
        "deliverable": "Engineering artifact in the task",
        "operation": "Return the requested artifact",
        "input": "the project context needed for the requested artifact",
        "evidence": "Identify where the artifact addresses each criterion and disclose assumptions or unchecked claims.",
        "kind": "artifact-review", "verifier": "owner-review",
    },
}


def review_inputs(brief, requirements, definition):
    """Trust the existing fit for semantic gaps. Catch empty or explicitly absent inputs locally."""
    context = brief.get("context", "").strip()
    if filled(requirements.get("materials")):
        return []
    if not context or re.fullmatch(
            r"(?:none|n/a|tbd|unknown|missing|not provided|see (?:attached|attachment)|"
            r"no (?:api |old |new )?(?:contract|context|materials?|inputs?|data|source)(?: yet)?|"
            r"no .{1,40} (?:provided|available|attached)|.{0,40}(?:contract|context|materials?|inputs?|data|source)"
            r" (?:is )?(?:missing|not supplied|not provided|unavailable)|"
            r"nenhum|não informado|não fornecido|em anexo|sem (?:o |a )?(?:contrato|contexto|material|dados)|"
            r".{0,40}(?:contrato|contexto|material|dados|código) não (?:foi )?(?:anexado|fornecido|informado|disponível))[.!]?",
            context, re.IGNORECASE):
        return ["Missing input: provide " + definition["input"] + "."]
    return []


def confirm_tests(brief, requirements, definition):
    return ["Should the executor propose test cases or run them and provide observed results?"]


def require_runner(brief, requirements, definition):
    return [("An observed run requires an authorized runner outside the task. "
             "This executor can only return an artifact. Confirm whether a proposal would suffice.")]


# Verifiers check feasibility at planning time. They cannot certify a future result.
VERIFIERS = {"owner-review": review_inputs, "confirm-test-scope": confirm_tests, "authorized-runner": require_runner}


RUN = re.compile(
    r"\b(?:run|re-?run|executar?|execute|executem|rodar?|rode|rodem)\s+"
    r"(?:(?:the|these|all|our|os|as|todos|estes|esses|unit|integration|regression|automated|existing)\s+){0,5}"
    r"(?:(?P<tests>tests?|testes?|suite|suíte|pytest)|(?P<examples>examples?|exemplos?)|them|os mesmos)\b", re.IGNORECASE)
INDIRECT = re.compile(
    r"\b(?:not|never|without|don't|avoid|how to|steps to|instructions to|command to|example of|can|may|"
    r"não|nunca|sem|evite|como|passos para|instruções para|comando para|pode)\b", re.IGNORECASE)


# Only the specialized outputs requested by the fit can be parts. Selecting a
# supporting skill (including evidence preparation) never creates a deliverable.
DELIVERABLES = {
    "code.review": "Code review",
    "code.revise": "Proposed code change",
    "design.compare": "Design comparison",
    "docs.write": "Technical documentation",
    "tests.design": "Proposed tests",
}
WRITE = r"write|draft|create|prepare|escreva|escrever|redija|elabore|crie"
REVIEW = r"review|audit|inspect|revise|revisar|avalie|analise"
ARTICLE = r"(?:(?:a|an|the|o|os|as|um|uma)\s+)?"
CONDITIONAL = re.compile(r"\b(?:if|unless|or|optional(?:ly)?|maybe|se|caso|ou|opcional(?:mente)?|talvez)\b",
                         re.IGNORECASE)


def request_pattern(action, target):
    return re.compile(rf"(?:{action})\s+{ARTICLE}(?:{target})\b", re.IGNORECASE)


# Match a direct request at the start of a separate clause. A topic or
# capability label on its own cannot establish a distinct output.
OUTPUT_REQUESTS = [
    ("code.review", "API review", request_pattern(REVIEW, r"(?:contrato da )?(?:apis?|openapi|endpoints?|http contract)")),
    ("code.review", None, request_pattern(REVIEW, r"code|change|patch|diff|código|alteração")),
    ("code.revise", None, request_pattern(WRITE + r"|propose|proponha", r"patch|fix|correção|alteração de código")),
    ("design.compare", None, request_pattern(r"compare|comparar", r"designs?|architectures?|arquiteturas?|alternativas de design")),
    ("docs.write", "Migration guide", request_pattern(WRITE, r"migration guide|guia de migração")),
    ("docs.write", None, request_pattern(WRITE, r"documentation|docs|readme|documentação")),
    ("tests.design", None, request_pattern(WRITE + r"|design|propose|proponha|propor|sugira",
                                          r"(?:regression |unit )?(?:tests?|testes?)")),
]


def proposed_parts(objective, capabilities):
    """Describe possible outputs of this single plan without assigning criteria or execution."""
    outputs = [cap for cap in DELIVERABLES if cap in capabilities]
    if len(outputs) < 2:
        return []
    explicit = {}
    for sentence in re.split(r"[.;!?\n]", objective):
        if INDIRECT.search(sentence) or CONDITIONAL.search(sentence):
            continue
        for clause in re.split(r",|\b(?:and|then|e|depois)\b", sentence, flags=re.IGNORECASE):
            for cap, title, pattern in OUTPUT_REQUESTS:
                if cap in outputs and pattern.match(clause.strip()):
                    explicit.setdefault(cap, title or DELIVERABLES[cap])
                    break
    # Multiple capabilities may support a single artifact. Only independent
    # requests justify a split, and even those remain a proposal for review.
    return [
        {"id": "part-" + cap.replace(".", "-"), "capability": cap,
         "deliverable": explicit.get(cap, DELIVERABLES[cap]),
         "state": "proposed" if len(explicit) >= 2 and cap in explicit else "needs-confirmation"}
        for cap in dict.fromkeys([*explicit, *outputs])
    ]


def requested_run(brief):
    """A direct requirement can exceed the fitted skill, even on a text-only profile."""
    for field in ("outcome", "acceptance", "constraints"):
        for clause in re.split(r"[.;!?\n]|\b(?:but|however|mas|porém)\b", brief.get(field, ""), flags=re.IGNORECASE):
            for match in RUN.finditer(clause):
                if not INDIRECT.search(clause[:match.start()]):
                    if match["tests"] or match["examples"]:
                        return "tests" if match["tests"] else "examples"
                    if re.search(r"\b(?:tests?|testes?)\b", brief.get("outcome", ""), re.IGNORECASE):
                        return "tests"
                    if re.search(r"\b(?:examples?|exemplos?)\b", brief.get("outcome", ""), re.IGNORECASE):
                        return "examples"
    return ""


def delivery_contract(brief, requirements, capabilities, gaps=(), destination_operation=""):
    """Project a confirmed brief onto a versioned definition without changing its specification."""
    objective = brief.get("outcome", "")
    run = requested_run(brief)
    if run == "tests":
        family = "test-execution"
    else:
        family = next((name for name, definition in FAMILIES.items()
                       if set(definition.get("capabilities", ())).intersection(capabilities)
                       and re.search(definition["outcome"], objective, re.IGNORECASE)), "engineering")
    definition = FAMILIES[family]
    acceptance = brief.get("acceptance", "")
    criteria = [line.strip() for line in acceptance.splitlines() if line.strip()]
    inputs = []
    if filled(brief.get("context")):
        inputs.append({"source": "brief.context", "label": "Confirmed project context"})
    if filled(requirements.get("materials")):
        inputs.append({"source": "requirements.materials", "label": "Supplied project materials"})
    operation = definition["operation"]
    evidence = [{"kind": definition["kind"], "description": definition["evidence"], "verifier": definition["verifier"]}]
    issues = [*gaps, *VERIFIERS[definition["verifier"]](brief, requirements, definition)]
    if run and definition["verifier"] != "authorized-runner":
        operation += " and execute the examples"
        evidence.append({"kind": "observed-run", "description": "Record the example, environment and observed output.",
                         "verifier": "authorized-runner"})
        issues.extend(require_runner(brief, requirements, definition))
    if destination_operation:
        operation = destination_operation
    contract = {
        "version": "1", "family": family, "definitionVersion": definition["version"],
        "objective": objective, "inputs": inputs, "requiredInput": definition["input"],
        "constraints": brief.get("constraints", ""), "requestedOperation": operation,
        "allowedOperations": [] if issues else ["Use the supplied information", "Return an artifact in this task"],
        "deliverable": definition["deliverable"], "acceptance": acceptance,
        "criterionIds": {f"C{i}": line for i, line in enumerate(criteria, 1)},
        "evidence": evidence, "gaps": list(dict.fromkeys(issues)),
    }
    if parts := proposed_parts(objective, capabilities):
        contract["workItems"] = parts
    return contract
