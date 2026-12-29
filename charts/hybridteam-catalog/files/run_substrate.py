"""Execute the confirmed project profile through kagent's Substrate-backed Agent."""

import hashlib
import json
import os
import re
import socket
import time
import uuid
from urllib.error import URLError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

KAGENT = os.environ.get("HYBRIDTEAM_KAGENT_URL", "http://kagent-controller.kagent.svc:8083").rstrip("/")
REPORT = "hybridteam-ci-report"
RECORD = "ci-run-4821"
USAGE = "https://kagent.dev/extensions/usage/v1"
MAX_RPC_BYTES = 1024 * 1024


def rpc(path, method, params, timeout=35):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
               "A2A-Version": "1.0", "A2A-Extensions": USAGE}
    with urlopen(Request(KAGENT + path, body, headers), timeout=timeout) as response:
        body = response.read(MAX_RPC_BYTES + 1)
        if len(body) > MAX_RPC_BYTES:
            raise ValueError("The kagent response exceeded the read budget.")
        if response.headers.get_content_type() == "text/event-stream":
            body = next(line[5:].strip() for line in body.splitlines() if line.startswith(b"data:"))
        result = json.loads(body)
    if result.get("error"):
        raise ValueError(result["error"].get("message", "kagent rejected the request."))
    return result["result"]


def mcp(tool, arguments, timeout=35):
    result = rpc("/mcp", "tools/call", {"name": tool, "arguments": arguments}, timeout)
    if result.get("isError"):
        raise ValueError(next((p.get("text", "") for p in result.get("content", []) if p.get("type") == "text"),
                              "kagent rejected " + tool))
    return result["structuredContent"]


def require(condition, message):
    if not condition:
        raise ValueError(message)


def component(configuration, category):
    matches = [c for c in configuration["components"] if c["category"] == category]
    require(len(matches) == 1, f"The selected profile requires exactly one {category} binding.")
    return matches[0]


def runtime_object(kind, name, group="api.kagent.dev/v1alpha3"):
    from workflow import kube
    return kube("/apis/" + group + "/namespaces/kagent/" + kind + "/" + quote(name, safe=""))


def endpoint(url):
    target = urlsplit(url)
    host = target.hostname or ""
    answers = socket.getaddrinfo(host.rstrip(".") + "." if not re.fullmatch(r"[0-9.]+", host) else host,
                                 target.port, type=socket.SOCK_STREAM)
    return target.scheme, target.path, {answer[4][:2] for answer in answers}


def resolve(configuration, namespace):
    source = configuration["source"]
    settings = configuration.get("agentSettings") or configuration.get("executor", {}).get("settings") or {}
    targets = {"brief": ("brief", "hybridteam-engineering"), "supplied": ("supplied", "hybridteam-ci-supplied"),
               "project": ("project", "hybridteam-ci-reader")}
    require(source in targets, "The project has no runtime binding for this delivery mode.")
    variant, expected_name = targets[source]
    name = settings.get(variant + "Template", expected_name).removeprefix("kagent/")
    profile_agent = settings.get(variant + "Agent", name).removeprefix("kagent/")
    allowed = {"hybridteam-engineering", "hybridteam-engineering-compatible"} if source == "brief" else {expected_name}
    require(name == profile_agent and name in allowed and settings.get("namespace", "kagent") == "kagent"
            and configuration.get("templateRef", "kagent/" + name) == "kagent/" + name,
            "The profile references an agent or template outside the verified project bindings.")
    agent = runtime_object("agents", name)
    template = runtime_object("agenttemplates", name)
    for obj in (agent, template):
        require(obj["metadata"].get("annotations", {}).get("hybridteam.local/project") == namespace,
                "The runtime binding belongs to a different project.")
    status = agent.get("status", {})
    current = {c["type"] for c in status.get("conditions", []) if c["status"] == "True" and
               c.get("observedGeneration") == agent["metadata"]["generation"]}
    require({"Ready", "EgressPoliciesApplied"} <= current and status.get("latestSuccessfulRevision") and
            status["latestSuccessfulRevision"] == status.get("desiredRevision"),
            "The selected revision and its destination egress policy must both be ready on Substrate.")
    require(agent["spec"]["template"]["ref"]["name"] == name, "The Agent selects a different template.")
    model = component(configuration, "Model")
    model_key = template["spec"]["modelConfig"]["name"]
    binding = model["settings"].get("projectBinding") if source == "project" else model["settings"]["executorBinding"]
    require(binding == "kagent/" + model_key, "The selected model binding differs from the template.")
    model_config = runtime_object("modelconfigs", model_key)
    model_spec = model_config["spec"]
    require(model_spec["model"] == model["settings"]["model"] and model_spec["provider"] == model["settings"]["provider"],
            "The running model or provider differs from the catalog.")
    base = os.environ["OLLAMA_URL"].rstrip("/")
    model_host = model_spec.get("ollama", {}).get("host", "").rstrip("/")
    if model_spec["provider"] == "OpenAI":
        model_host = model_spec.get("openAI", {}).get("baseUrl", "").rstrip("/")
        require(source == "brief" and model_host.endswith("/v1") and
                endpoint(model_host.removesuffix("/v1")) == endpoint(base) and
                model_spec["openAI"].get("apiFormat", "chatCompletions") == "chatCompletions" and
                model_config["metadata"].get("annotations", {}).get("hybridteam.local/project") == namespace,
                "The OpenAI-compatible runtime must use the configured project model endpoint and protocol.")
    elif source == "project" or (source == "brief" and model_spec["provider"] == "Ollama"):
        adapter = "hybridteam-ci-ollama" if source == "project" else "hybridteam-engineering-ollama"
        require(model_host == f"http://{adapter}.{namespace}.svc.cluster.local:8080" and
                model_config["metadata"].get("annotations", {}).get("hybridteam.local/model-upstream") == base,
                "The live model binding differs from the selected protocol adapter or its upstream service.")
    else:
        require(endpoint(base) == endpoint(model_host), "The template and verifier refer to different Ollama endpoints.")
    model_settings = model["settings"]
    if model_settings.get("endpoint"):
        require(model_settings["endpoint"].rstrip("/") == model_host,
                "The registered model endpoint differs from the materialized ModelConfig.")
    if model_settings.get("api"):
        api = {"OpenAI": "OpenAI-compatible", "Ollama": "Ollama"}.get(model_spec["provider"])
        require(api == model_settings["api"], "The registered inference API differs from the runtime provider.")
    if model_settings.get("credentialSecret"):
        require(model_settings["credentialSecret"] == model_spec.get("apiKeySecret"),
                "The registered credential reference differs from the ModelConfig.")
    harness_key = agent["spec"]["harnessRef"]["name"]
    harness = component(configuration, "Harness")["settings"]
    require(harness["harnessRef"] == "kagent/" + harness_key, "The Agent selects a different harness.")
    harness_object = runtime_object("harnesses", harness_key)
    require("kagent" in harness_object["spec"], "The project adapter requires the native kagent harness.")
    worker_key = harness_object["spec"]["substrate"]["workerPoolRef"]["name"]
    runtime = component(configuration, "Runtime")["settings"]
    require(runtime["workerPool"] == harness["workerPool"] == "kagent/" + worker_key,
            "The selected runtime differs from the harness worker pool.")
    worker = runtime_object("workerpools", worker_key, "ate.dev/v1")
    classes = [c["name"] for c in worker["spec"].get("sandboxClasses", [])]
    require(classes == [runtime["sandboxClass"]] and runtime["sandboxClass"] == "gvisor",
            "The worker pool does not resolve exclusively to the selected gVisor sandbox.")
    bindings = [{"kind": obj["kind"], "name": obj["metadata"]["name"], "uid": obj["metadata"]["uid"],
                 "generation": obj["metadata"]["generation"]} for obj in (agent, template, model_config, harness_object, worker)]
    tools = template["spec"].get("tools", [])
    if source == "project":
        selected = component(configuration, "Tool")["settings"]
        knowledge = component(configuration, "KnowledgeSource")["settings"]
        grant = component(configuration, "Permission")["settings"]
        require(selected["operation"] == "read_ci_report" and knowledge["record"] == RECORD
                and knowledge["resource"] == selected["destination"] == namespace + "/" + REPORT
                and knowledge["key"] == "report" and grant["resourceName"] == REPORT and grant["verb"] == "get"
                and grant["subject"] == f"system:serviceaccount:{namespace}:hybridteam-ci-reader",
                "The proposed tool, source or permission differs from the destination binding.")
        require(len(tools) == 1 and tools[0].get("mcp", {}).get("tools") == ["read_ci_report"],
                "The AgentTemplate must expose only the project CI read operation.")
        server_ref = tools[0]["mcp"]["server"]
        require(server_ref.get("namespace", "kagent") == "kagent" and server_ref["kind"] == "RemoteMCPServer" and
                server_ref["name"] == "hybridteam-ci-report", "The AgentTemplate references a different MCP destination.")
        server = runtime_object("remotemcpservers", server_ref["name"])
        meta = server["metadata"]
        require(server["kind"] == server_ref["kind"] and meta["namespace"] == "kagent" and meta["name"] == server_ref["name"] and
                server["spec"]["url"] == f"http://hybridteam-ci-connector.{namespace}.svc.cluster.local:8080/mcp" and
                server["spec"]["protocol"] == "STREAMABLE_HTTP", "The live MCP service differs from the project connector.")
        # A status refresh alone must not invalidate the plan fingerprint.
        bindings.append({"kind": server["kind"], "namespace": meta["namespace"], "name": meta["name"],
                         "uid": meta["uid"], "generation": meta["generation"], "operation": selected["operation"]})
    else:
        require(not tools and not any(c["category"] in ("Tool", "KnowledgeSource", "Permission")
                                      for c in configuration["components"]), "Supplied mode requires a tool-free template.")
    with urlopen(base + "/api/tags", timeout=15) as response:
        tagged = json.load(response)["models"]
    model_digest = next((m["digest"].removeprefix("sha256:") for m in tagged if m["name"] == model_spec["model"]), "")
    require(model_digest and model["reference"] == "ollama://" + model_spec["model"] + "@sha256:" + model_digest,
            "The served model digest differs from its catalog revision.")
    return {"agent": "kagent/" + name, "agentRevision": status["latestSuccessfulRevision"], "model": model_spec["model"],
            "modelProvider": model_spec["provider"], "modelDigest": model_digest, "modelConfig": "kagent/" + model_key,
            "modelEndpoint": model_host, "modelUpstream": base,
            "harness": "kagent/" + harness_key, "harnessImage": status.get("workloadImage", ""),
            "workerPool": "kagent/" + worker_key, "sandboxClass": runtime["sandboxClass"],
            "bindings": bindings}


def prompt_for(task, configuration, execution_id):
    skills = []
    for skill in configuration["components"]:
        if skill["category"] != "Skill":
            continue
        guidance = skill["settings"].get("instructions") or skill["settings"].get("instruction")
        require(isinstance(guidance, str) and guidance.strip(), "A selected skill has no executable instructions.")
        skills.append({"name": skill["name"], "version": skill["version"], "instructions": guidance,
                       "sha256": hashlib.sha256(guidance.encode()).hexdigest()})
    require(skills, "The confirmed configuration has no executable skill.")
    requirements = task["requirements"]
    if configuration["source"] == "brief":
        payload = {"brief": task["brief"], "materials": requirements.get("materials", ""),
                   "skills": [s["instructions"] for s in skills]}
        capabilities = set(configuration.get("requiredCapabilities", []))
        for component_spec in configuration["components"]:
            if component_spec["category"] == "Skill":
                capabilities.update(component_spec.get("capabilities", []))
        guidance = []
        if "evidence.prepare" in capabilities:
            lines = [s.strip() for s in task["brief"]["acceptance"].splitlines() if s.strip()]
            payload["criterionIds"] = {f"C{i}": line for i, line in enumerate(lines, 1)}
            guidance.append("Follow the evidence skill for the listed criteria. Keep proposed checks separate "
                            "from observations. This executor has no access to a test lab.")
        if "design.compare" in capabilities:
            guidance.append("If a sequence helps explain the proposed design, show it in a Markdown "
                            "code fence named flow with one line like Client -> API -> Store.")
        if "tests.design" in capabilities:
            guidance.append("Show proposed tests in a Markdown code fence named test-cases, one per line "
                            "as Case name | Input | Expected result, without a header. Never report these as executed.")
        if "docs.write" in capabilities:
            guidance.append("Use short Markdown headings and bullet lists when helpful. A process can use "
                            "a flow fence with one line like Client -> API -> Store.")
        if "code.revise" in capabilities:
            guidance.append("When a patch is requested, show the unified diff in a diff code fence.")
        if guidance:
            payload["reviewGuidance"] = ["Use only when compatible with the requested format.", *guidance]
        native = component(configuration, "Model")["settings"]["provider"] == "Ollama"
        prompt = ("Write the complete requested deliverable from the following brief and project skills."
                  if native else 'Return JSON with "artifact" containing the complete deliverable and "missingInput" empty when sufficient.')
        return prompt + "\n" + json.dumps(payload, ensure_ascii=False), skills
    fields = {"request": task.get("request", ""), "brief": task["brief"], "skills": [s["instructions"] for s in skills],
              "includeMarker": configuration.get("includeMarker") is True}
    if configuration["source"] == "project":
        require(requirements.get("record") == RECORD, "No project connector grant matches this record.")
        fields["record"] = RECORD
        require(re.fullmatch(r"[a-zA-Z0-9._-]{1,150}", execution_id), "Invalid execution identifier.")
        instruction = (f"HybridTeam execution {execution_id}\nProject record {RECORD}\n"
                       "Use read_ci_report to retrieve the report. After it returns, summarize the report field.")
    else:
        report = requirements.get("report", "").strip()
        require(report, "The supplied report is empty.")
        fields["suppliedReport"] = report
        instruction = "Summarize the supplied report."
    return instruction + " Return only JSON with check, outcome and marker.\n" + json.dumps(fields, ensure_ascii=False), skills


def input_digests(prompt):
    """Record what the adapter sent, independently of any claims in the reply."""
    payload = json.loads(prompt.split("\n")[-1])
    inputs = {}
    for name in ("brief", "request", "materials", "suppliedReport", "record"):
        if value := payload.get(name):
            text = value if isinstance(value, str) else json.dumps(value, sort_keys=True, separators=(",", ":"))
            inputs[name] = hashlib.sha256(text.encode()).hexdigest()
    return inputs


def send_task(agent, execution_id, prompt):
    namespace, name = agent.split("/")
    arguments = {"agent": {"namespace": namespace, "name": name}, "request_id": str(uuid.uuid5(uuid.NAMESPACE_URL, execution_id)),
                 "name": "HybridTeam " + execution_id, "message": prompt}
    for attempt in range(3):
        try:
            started = mcp("create_session", arguments, timeout=85)
            break
        except (ValueError, URLError, TimeoutError) as error:
            if attempt == 2 or (isinstance(error, ValueError) and "first message was not accepted" not in str(error)):
                raise
            time.sleep(2)
    session_id = started["session"]["id"]
    turn = started["turn"]
    task_id = turn["task_id"]
    view = started
    deadline = time.monotonic() + 360
    while turn["state"] not in {"TASK_STATE_COMPLETED", "TASK_STATE_FAILED", "TASK_STATE_CANCELED", "TASK_STATE_REJECTED",
                                "TASK_STATE_INPUT_REQUIRED", "TASK_STATE_AUTH_REQUIRED"}:
        if time.monotonic() >= deadline:
            raise TimeoutError(f"Substrate session {session_id}, task {task_id} is still {turn['state']}.")
        time.sleep(2)
        view = mcp("get_session", {"session_id": session_id, "last_turns": 1, "max_bytes": 44000})
        turn = next((t for t in view["turns"] if t["task_id"] == task_id), turn)
    # A long prompt alone can clip the polling summary and hide recorded calls.
    # Read the final turn once more within the RPC limit, without redispatching.
    if view.get("truncated") or turn.get("clipped"):
        view = mcp("get_session", {"session_id": session_id, "last_turns": 1, "max_bytes": MAX_RPC_BYTES})
        turn = next((t for t in view["turns"] if t["task_id"] == task_id), None)
        require(turn and not view.get("truncated") and not turn.get("clipped"),
                "The kagent response did not include the complete execution turn.")
    return session_id, turn


def find_receipt(data):
    if isinstance(data, str):
        try:
            return find_receipt(json.loads(data)) if data.lstrip().startswith(("{", "[")) else None
        except ValueError:
            return None
    if isinstance(data, dict):
        if data.get("schema") == "hybridteam.ci-receipt.v1":
            return data
        data = list(data.values())
    if isinstance(data, list):
        return next((receipt for child in data if (receipt := find_receipt(child))), None)
    return None


def answer_fields(text):
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            obj, _ = decoder.raw_decode(text[match.start():])
        except ValueError:
            continue
        if isinstance(obj, dict) and any(k in obj for k in ("check", "check_name", "outcome", "result")):
            return {"check": obj.get("check", obj.get("check_name")), "outcome": obj.get("outcome", obj.get("result")),
                    "marker": obj.get("marker")}
    return {}


def report_checks(report, result, include_marker):
    answer = answer_fields(result)
    checks = []
    for key, label, pattern in (("check", "Check name", r"\bcheck(?:_name)?\s*[=:]\s*([^\s,;]+)"),
                                ("outcome", "Reported outcome", r"\b(?:outcome|result)\s*[=:]\s*([^\s,;]+)"),
                                ("marker", "Evidence marker", r"\bmarker\s*[=:]\s*([^\s,;]+)")):
        if key == "marker" and not include_marker:
            continue
        matches = set(re.findall(pattern, report, re.IGNORECASE))
        expected = matches.pop().strip("\"'") if len(matches) == 1 else None
        observed = answer.get(key)
        checks.append({"label": label, "passed": expected is not None and expected == observed,
                       "expected": expected or "A single value in the current report", "observed": observed or "Missing",
                       "sourceHasValue": expected is not None})
    return checks


def question_message(raw):
    """Recognize a serialized question tool request in a legacy free-text receipt."""
    try:
        call = json.loads(raw)
    except (TypeError, ValueError):
        return ""
    if isinstance(call, dict) and call.get("name") == "ask_user" and isinstance(call.get("arguments"), dict):
        return str(call["arguments"].get("questions") or "The executor requested clarification.")[:1200]
    return ""


def engineering_delivery(raw, state):
    if state in ("TASK_STATE_INPUT_REQUIRED", "TASK_STATE_AUTH_REQUIRED"):
        return "", raw or state
    if state != "TASK_STATE_COMPLETED":
        return "", ""
    # kagent may present the same structured result as both a status message and an artifact.
    try:
        remaining = raw.strip()
        value, end = json.JSONDecoder().raw_decode(remaining)
        duplicate = remaining[end:].strip()
        if duplicate and json.loads(duplicate) != value:
            return "", ""
    except (TypeError, ValueError):
        return "", ""
    if not isinstance(value, dict) or set(value) != {"artifact", "missingInput"}:
        return "", question_message(raw)
    artifact, missing = value["artifact"], value["missingInput"]
    if not isinstance(artifact, str) or not isinstance(missing, str):
        return "", ""
    question = missing.strip() or question_message(artifact)
    if question:
        return "", question[:1200]
    return (artifact if artifact.strip() else ""), ""


def run_task(task, configuration, namespace, execution_id):
    source = configuration.get("source")
    require(configuration.get("ready") and source in ("supplied", "project", "brief") and source == task["requirements"].get("source"),
            "A confirmed project configuration is required.")
    runtime = resolve(configuration, namespace)
    prompt, skills = prompt_for(task, configuration, execution_id)
    session_id, turn = send_task(runtime["agent"], execution_id, prompt)
    task_id = turn["task_id"]
    complete = turn["state"] == "TASK_STATE_COMPLETED"
    checks = [{"label": "Substrate task completed", "passed": complete,
               "expected": "TASK_STATE_COMPLETED", "observed": turn["state"]}]
    result = turn.get("reply") or turn["state"]
    evidence = []
    report = task["requirements"].get("report", "") if source == "supplied" else ""
    calls = turn.get("tool_calls", [])
    missing_input = ""
    if source == "brief":
        artifact, missing_input = engineering_delivery(turn.get("reply") or "", turn["state"])
        result = artifact or missing_input or result
        material = task["requirements"].get("materials", "")
        evidence.append({"operation": "Deliver the engineering artifact in the task", "outcome": turn["state"],
                         "materialsSHA256": hashlib.sha256(material.encode()).hexdigest(),
                         "promptSHA256": hashlib.sha256(prompt.encode()).hexdigest(), "outputContract": "artifact-and-missing-input",
                         "toolCalls": len(calls)})
        checks.extend([{"label": "Artifact returned for owner review", "passed": complete and bool(artifact) and not missing_input,
                        "expected": task["brief"]["acceptance"], "observed": "Requires owner evaluation"},
                       {"label": "No external tool calls recorded", "passed": not calls,
                        "expected": 0, "observed": len(calls)}])
    elif source == "supplied":
        evidence.append({"operation": "Receive supplied report", "outcome": "Supplied in the task",
                         "sha256": hashlib.sha256(report.encode()).hexdigest(), "toolCalls": len(calls)})
        checks.append({"label": "Supplied mode used no external tools", "passed": not calls, "expected": 0, "observed": len(calls)})
    else:
        evidence.append({"operation": "Dispatch project record", "outcome": "Only record identifier supplied", "record": RECORD})
        for call in calls:
            if call.get("pending") or not call["name"].endswith("read_ci_report"):
                continue
            detail = mcp("get_task", {"session_id": session_id, "task_id": task_id, "tool_call": call["index"], "max_bytes": 44000})
            activity = detail.get("tool_call", {})
            if detail.get("truncated") or activity.get("omitted_bytes"):
                continue
            reply = activity.get("result", {})
            receipt = find_receipt(reply.get("data", {}).get("response"))
            if not receipt or not (call.get("id") and activity.get("id") == call["id"] and
                                   receipt.get("record") == RECORD and receipt.get("namespace") == namespace and
                                   receipt.get("resource") == REPORT and receipt.get("identity") == f"system:serviceaccount:{namespace}:hybridteam-ci-reader" and
                                   receipt.get("readHTTP") == 200 and receipt.get("writeDryRunHTTP") == 403 and
                                   receipt.get("otherRecordReadHTTP") == 403 and receipt.get("unchanged")):
                continue
            choice = receipt.get("modelChoice", {})
            if (choice.get("executionId") != execution_id or choice.get("mode") not in ("translated", "native")
                    or choice.get("modelDigest") != runtime["modelDigest"] or not choice.get("choiceId")):
                continue
            body = receipt.get("report", "")
            if not body or hashlib.sha256(body.encode()).hexdigest() != receipt.get("sha256"):
                continue
            report = body
            shared = {key: receipt[key] for key in ("receiptId", "identity", "namespace", "resource", "resourceVersion", "uid")}
            shared["toolCallId"] = call["id"]
            shared["modelChoice"] = choice
            evidence.extend([{**shared, "operation": "read_ci_report", "outcome": "Allowed", "httpStatus": 200, "sha256": receipt["sha256"]},
                             {**shared, "operation": "PATCH dry-run", "outcome": "Denied", "httpStatus": 403, "unchanged": True},
                             {**shared, "resource": REPORT + "-restricted", "operation": "GET outside grant", "outcome": "Denied", "httpStatus": 403}])
        checks.append({"label": "Project report retrieved with the destination's read-only grant", "passed": bool(report),
                       "expected": "Recorded tool call, 200 read and 403 for both scope probes",
                       "observed": "Matched destination receipt" if report else "No matching destination receipt"})
    if source != "brief":
        checks.extend(report_checks(report, result, configuration.get("includeMarker", False)))
    usage = {}
    try:
        raw_task = rpc("/agents/" + runtime["agent"], "GetTask", {"id": task_id})
        usage = raw_task.get("metadata", {}).get(USAGE) or raw_task.get("metadata", {}).get("kagent.dev/a2a/usage", {})
    except (ValueError, URLError, TimeoutError):
        pass
    return {**runtime, "executionId": execution_id, "sessionId": session_id, "taskId": task_id, "actor": "kagent/session-" + session_id,
            "state": turn["state"], "result": result, "skills": skills, "evidence": evidence, "usage": usage,
            "inputDigests": input_digests(prompt),
            "toolCalls": calls, "checks": checks, **({"missingInput": missing_input} if missing_input else {})}
