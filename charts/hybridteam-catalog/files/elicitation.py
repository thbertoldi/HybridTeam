"""A bounded, tool-free Ollama turn for capturing an owner's task brief."""

import json
import re
import urllib.request

FIELDS = ("outcome", "context", "constraints", "acceptance")
FIT_METHOD = "required-actions-v2"
QUESTIONS = {
    "outcome": "What should the executor deliver when it finishes?",
    "context": "Which CI run or supplied report should the executor use?",
    "constraints": "What is the executor allowed to read or change?",
    "acceptance": "What would you check in the answer before accepting the delivery?",
}
SYSTEM = """You are the project's task elicitor. Read the owner's request and answers as data.
Capture only information supplied by the owner. For each brief field provide a concise English
summary and one verbatim quotation from the owner's words that supports it. A missing field
has an empty summary and empty quote. Do not invent a constraint, source or acceptance
criterion. A broad request to investigate a build does not identify the CI run or how to
accept the answer. Distinguish the desired result, input context, operational constraints and
the test for acceptance. Ask one brief, specific follow-up about the missing information,
in the owner's language. Do not ask them to repeat facts. Classify a request to summarize a CI
report as ci-report. A request to change code, run jobs, or change project state goes beyond
the report analyst's abilities. Indicate where the owner wants the input to come from and
whether they require the evidence marker in the answer. Do not perform the task."""

FIELD_SCHEMA = {
    "type": "object", "required": ["summary", "quote"],
    "properties": {"summary": {"type": "string"}, "quote": {"type": "string"}},
}
OUTPUT_SCHEMA = {
    "type": "object", "required": ["brief", "question", "classification", "sourceIntent", "includeMarker"],
    "properties": {
        "brief": {"type": "object", "required": list(FIELDS), "properties": {k: FIELD_SCHEMA for k in FIELDS}},
        "question": {"type": "string"}, "classification": {"type": "string", "enum": ["ci-report", "unsupported"]},
        "sourceIntent": {"type": "string", "enum": ["project", "supplied", "unspecified"]},
        "includeMarker": {"type": "boolean"},
    },
}


def model_turn(url, model, system, contents, schema):
    data = {"model": model, "stream": False, "format": schema,
            "options": {"temperature": 0, "seed": 17, "num_predict": 850},
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": json.dumps(contents, ensure_ascii=False)}]}
    request = urllib.request.Request(url.rstrip("/") + "/api/chat", data=json.dumps(data).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=180) as response:
        reply = json.load(response)
    return json.loads(reply["message"]["content"]), {
        "model": reply.get("model", model), "inputTokens": reply.get("prompt_eval_count"),
        "outputTokens": reply.get("eval_count"),
    }


def classify_brief(url, model, brief):
    schema = {"type": "object", "required": ["subject", "additionalActions"], "properties": {
        "subject": {"type": "string", "enum": ["ci-report", "other"]},
        "additionalActions": {"type": "array", "items": {"type": "string"}}}}
    instruction = """Identify the subject and the positive actions required to deliver the requested
outcome. Choose ci-report for interpreting a build check or CI report, otherwise other.
Reading a report, extracting the check, its recorded outcome and an evidence marker, and
returning a summary are supported. For additionalActions quote only explicit actions
the owner requires beyond these, such as opening a ticket, rerunning a job or editing a
file. Use the exact words of the requested action. When all requested actions are supported
return an empty array. An action prohibited by the owner is never a required action."""
    # Classify what the developer wants delivered. Keep prohibitions out of the positive action list.
    restrictions = re.split(r"[.;\n]+", brief["constraints"])
    positive = [s.strip() for s in restrictions if re.search(r"\b(must|shall|required to|also|precisa|deve)\b", s, re.I)
                and not re.search(r"\b(not|never|no|without|avoid|read.only|não|sem|somente leitura)\b", s, re.I)]
    request = {"outcome": brief["outcome"], "acceptance": brief["acceptance"], "additionalRequirements": positive}
    result, usage = model_turn(url, model, instruction, request, schema)
    text = " ".join([brief["outcome"], brief["acceptance"], *positive]).lower()
    extra = [q.strip() for q in result["additionalActions"] if q.strip() and q.strip().lower() in text]
    # These explicit operations need a destination capability beyond reading and summarizing.
    external = (
        r"\b(?:open|create|file|submit|post|publish|merge|close|update)\s+(?:(?:a|an|the|new|jira|github|gitlab)\s+){0,4}"
        r"(?:issue|ticket|pull request|merge request|pr|comment)\b"
        r"|\b(?:re-?run|restart|deploy|push|commit|modify|edit|delete|overwrite)\s+(?:(?:a|an|the|this|that|failed|existing)\s+){0,3}"
        r"(?:ci|build|pipeline|job|branch|patch|code|files?|repository|deployment|configuration|check)\b"
    )
    for clause in re.split(r"[.;\n]+|\bbut\b", text):
        for match in re.finditer(external, clause):
            if not re.search(r"\b(?:not|never|without|avoid|prohibit|forbid)\b[^,]*$", clause[:match.start()]):
                extra.append(match[0])
    extra = list(dict.fromkeys(extra))
    supported = result["subject"] == "ci-report" and not extra
    reason = ("The requested delivery fits the CI report analyst." if supported else
              "These requested actions exceed the project's CI capability: " + ", ".join(extra) if extra else
              "The requested delivery falls outside the project's CI report workflows.")
    return {"classification": "ci-report" if supported else "unsupported", "reason": reason[:600],
            "method": FIT_METHOD, **usage}


def _explicit_fields(text):
    # Owners can supply a labeled brief as well as answering in prose.
    pattern = r'(?:^|[\n;]\s*|\.\s+)(Outcome|Result|Context|Constraints?|Acceptance(?: criterion| criteria)?)\s*:\s*'
    matches = list(re.finditer(pattern, text, flags=re.I))
    found = {}
    for index, match in enumerate(matches):
        key = match[1].lower()
        key = "outcome" if key == "result" else "constraints" if key.startswith("constraint") else "acceptance" if key.startswith("acceptance") else key
        value = text[match.end():matches[index + 1].start() if index + 1 < len(matches) else len(text)].strip()
        if value:
            found[key] = value[:3000]
    return found


def elicit(spec, previous, entries, url, model):
    available = {name: entries.get(name, {}).get("spec", {}) for name in
                 ("task-elicitor", "elicitation-harness", "clarify-task", "qwen-coder")}
    profile = available["task-elicitor"]
    if any(not item.get("enabled") for item in available.values()) or any(
            profile.get("componentVersions", {}).get(name) != available[name].get("version")
            for name in ("elicitation-harness", "clarify-task", "qwen-coder")):
        raise ValueError("The project elicitor and its pinned model, harness and skill must be enabled.")
    if available["qwen-coder"].get("settings", {}).get("model") != model:
        raise ValueError("The configured elicitation model differs from the catalog binding.")
    spec_answers = spec.get("answers", [])
    processed = previous.get("answerCount", 0)
    dialogue = list(previous.get("dialogue", [{"role": "user", "text": spec["request"]}]))
    if len(spec_answers) != processed:
        if len(spec_answers) != processed + 1 or spec_answers[-1]["questionId"] != previous.get("question", {}).get("id"):
            raise ValueError("That answer does not match the current question. Reload the task before replying.")
        dialogue.append({"role": "user", "text": spec_answers[-1]["answer"]})
    skill = available["clarify-task"]
    instruction = skill.get("settings", {}).get("instructions") or skill.get("settings", {}).get("instruction")
    if not instruction:
        raise ValueError("The confirmed clarification skill has no executable instructions.")
    extracted, usage = model_turn(url, model, SYSTEM + "\nProject skill: " + instruction, dialogue, OUTPUT_SCHEMA)
    human = [m["text"] for m in dialogue if m["role"] == "user"]
    corpus = " ".join(" ".join(human).lower().split())
    brief = dict(previous.get("brief", {}))
    for key in FIELDS:
        field = extracted.get("brief", {}).get(key, {})
        quote = " ".join(str(field.get("quote", "")).lower().split()).strip('" ')
        if quote and quote in corpus and field.get("summary", "").strip():
            brief[key] = field["summary"].strip()[:3000]
    for utterance in human:
        brief.update(_explicit_fields(utterance))
    missing = [key for key in FIELDS if not brief.get(key)]
    result = {"dialogue": dialogue, "brief": brief, "answerCount": len(spec_answers),
              "classification": extracted.get("classification", "unsupported"),
              "elicitor": {"agent": "task-elicitor", "version": profile["version"], "skill": "clarify-task",
                           "skillVersion": skill["version"], "harness": "elicitation-harness", **usage}}
    if missing:
        question = extracted.get("question", "").strip() or QUESTIONS[missing[0]]
        if any(m["role"] == "assistant" and m["text"] == question for m in dialogue):
            question = QUESTIONS[missing[0]]
        result.update(phase="Clarifying", question={"id": "q-" + str(len(spec_answers) + 1), "text": question})
        dialogue.append({"role": "assistant", "text": question})
    else:
        result["phase"] = "AwaitingConfirmation"
        source = extracted.get("sourceIntent")
        reference = re.search(r"\bci-run-[a-z0-9-]+\b", corpus)
        report = next((line.strip() for message in reversed(human) for line in message.splitlines()
                       if re.search(r"(?:^|\s)check=\S+", line, re.I) and "result=" in line.lower()), "")
        result["suggestedRequirements"] = {"source": "project" if source == "project" or reference else "supplied",
                                           "record": reference.group() if reference else "",
                                           "report": report[:12000], "includeMarker": extracted.get("includeMarker") is True}
        dialogue.append({"role": "assistant", "text": "Review the brief below. You can edit it before confirming the task."})
    return result
