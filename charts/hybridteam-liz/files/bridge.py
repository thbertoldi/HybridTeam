"""Streamable HTTP MCP bridge between Liz (Rancher AI) and HybridTeam task intake.

Liz connects with ``authenticationType: RANCHER`` and sends the signed-in user's
Rancher session in the ``R_token`` header. Every message is authenticated with that
credential through the configured Rancher API and every task operation runs as that
user against one configured downstream cluster and project namespace. The bridge
holds no Kubernetes credential of its own and keeps no session state.

Only the Python standard library is used so the pinned upstream image can run it.
"""

import html
import http.client
import json
import logging
import os
import re
import socket
import ssl
import sys
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import quote, urlsplit

GROUP = "hybridteam.local"
VERSION = GROUP + "/v1alpha1"
SERVER_VERSION = "0.1.0"
LATEST = "2025-11-25"
SUPPORTED = ("2025-03-26", "2025-06-18", LATEST)
# Structured tool output and tool titles were introduced in this protocol revision.
STRUCTURED_SINCE = "2025-06-18"
DEFAULT_VERSION = "2025-03-26"
MAX_BODY = 64 * 1024
# Draft names derive from the owner and the client key in a fixed namespace.
DRAFT_NAMESPACE = uuid.UUID("6f1d7c3e-2b8a-5d4e-9c61-7a0e4b2f9d15")
INTAKE_ANNOTATION = GROUP + "/intake"
log = logging.getLogger("hybridteam-liz")


class ApiError(Exception):
    def __init__(self, status):
        super().__init__("Rancher API returned " + str(status))
        self.status = status


class ToolError(Exception):
    """A task-level refusal returned to the model as a tool result with isError."""


class RancherAPI:
    """Calls the trusted Rancher API with the caller's own credential."""

    def __init__(self, url, cluster, namespace, ca_file=None, timeout=15):
        parts = urlsplit(url)
        if parts.scheme != "https" or not parts.hostname or parts.query or parts.fragment or parts.username:
            raise ValueError("The Rancher URL must be an HTTPS origin.")
        self.host, self.port = parts.hostname, parts.port or 443
        self.base = parts.path.rstrip("/")
        self.context = ssl.create_default_context(cafile=ca_file or None)
        self.timeout = timeout
        self.cluster, self.namespace = cluster, namespace
        self.apis = "/k8s/clusters/" + quote(cluster, safe="") + "/apis"
        self.project = self.apis + "/" + VERSION + "/namespaces/" + quote(namespace, safe="")

    def call(self, method, path, token, body=None, patch=False):
        headers = {"Accept": "application/json", "Authorization": "Bearer " + token}
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            headers["Content-Type"] = "application/merge-patch+json" if patch else "application/json"
        connection = http.client.HTTPSConnection(self.host, self.port, timeout=self.timeout, context=self.context)
        try:
            # Redirects are not followed, so the credential only reaches the configured origin.
            connection.request(method, self.base + path, body=data, headers=headers)
            reply = connection.getresponse()
            content = reply.read(4 * 1024 * 1024 + 1)
        except (OSError, http.client.HTTPException) as exc:
            raise ApiError(503) from exc
        finally:
            connection.close()
        if not 200 <= reply.status < 300:
            raise ApiError(reply.status)
        if len(content) > 4 * 1024 * 1024:
            raise ApiError(502)
        try:
            return json.loads(content) if content else {}
        except ValueError as exc:
            raise ApiError(502) from exc

    def who(self, token):
        result = self.call(
            "POST",
            self.apis + "/authentication.k8s.io/v1/selfsubjectreviews",
            token,
            {"apiVersion": "authentication.k8s.io/v1", "kind": "SelfSubjectReview"},
        )
        info = result.get("status", {}).get("userInfo", {})
        owner = info.get("username", "")
        if not owner or owner.startswith("system:") or "system:authenticated" not in info.get("groups", []):
            raise ApiError(403)
        return owner

    def task(self, token, name):
        return self.call("GET", self.project + "/engineeringtasks/" + quote(name, safe=""), token)

    def create(self, token, body):
        return self.call("POST", self.project + "/engineeringtasks", token, body)

    def patch(self, token, task, spec):
        meta = task["metadata"]
        body = {"metadata": {"uid": meta["uid"], "resourceVersion": meta["resourceVersion"]}, "spec": spec}
        return self.call(
            "PATCH", self.project + "/engineeringtasks/" + quote(meta["name"], safe=""), token, body, True
        )


def phase(task):
    status, meta = task.get("status") or {}, task["metadata"]
    if meta.get("generation") != status.get("observedGeneration"):
        return "Processing"
    return status.get("phase", "Processing")


def studio_origin(value):
    parts = urlsplit(value)
    local = parts.hostname in ("localhost", "127.0.0.1", "::1")
    if (
        not parts.hostname
        or (parts.scheme != "https" and not (local and parts.scheme == "http"))
        or parts.username
        or parts.password
        or parts.path not in ("", "/")
        or parts.query
        or parts.fragment
    ):
        raise ValueError("The Studio origin must be an HTTPS origin without a path.")
    return parts.scheme + "://" + parts.netloc


NAME = r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$"
TASK_ARG = {"type": "string", "minLength": 1, "maxLength": 63, "pattern": NAME,
            "description": "Task name returned by open_task_draft, for example studio-…"}
QUESTION = {"type": ["object", "null"], "required": ["id", "text"], "additionalProperties": False,
            "properties": {"id": {"type": "string"}, "text": {"type": "string"}}}
BRIEF = {"type": ["object", "null"], "additionalProperties": False,
         "properties": {k: {"type": "string"} for k in ("outcome", "context", "constraints", "acceptance")}}
VIEW = {
    "type": "object",
    "required": ["task", "uid", "resourceVersion", "phase", "request", "question", "brief",
                 "studioUrl", "nextStep", "alreadyRecorded"],
    "additionalProperties": False,
    "properties": {
        "task": {"type": "string"},
        "uid": {"type": "string"},
        "resourceVersion": {"type": "string"},
        "phase": {"type": "string"},
        "request": {"type": "string"},
        "question": QUESTION,
        "brief": BRIEF,
        "message": {"type": "string"},
        "studioUrl": {"type": "string"},
        "nextStep": {"type": "string", "enum": ["answer", "wait", "confirm-in-studio", "continue-in-studio"]},
        "alreadyRecorded": {"type": "boolean"},
    },
}
TOOLS = [
    {
        "name": "open_task_draft",
        "title": "Open a HybridTeam task draft",
        "description": (
            "Open a draft HybridTeam engineering task for the signed-in Rancher user from their own "
            "natural-language software engineering request. The project elicitor then asks one question at "
            "a time. Choose a new draftKey for each new request and reuse the same draftKey when retrying "
            "the same request, so a retry returns the existing draft. Planning, running and evaluating the "
            "task happen in Task Studio at the returned studioUrl."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["request", "draftKey"],
            "additionalProperties": False,
            "properties": {
                "request": {"type": "string", "minLength": 1, "maxLength": 8000,
                            "description": "The user's request, in their words."},
                "draftKey": {"type": "string", "minLength": 8, "maxLength": 64, "pattern": "^[A-Za-z0-9._-]+$",
                             "description": "Client-chosen idempotency key for this request."},
            },
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True,
                        "openWorldHint": False},
    },
    {
        "name": "get_task_draft",
        "title": "Read a HybridTeam task draft",
        "description": (
            "Read one of the signed-in user's HybridTeam tasks: its phase, the pending elicitor question "
            "with its id, the brief captured so far, its uid and resourceVersion, and the Task Studio link. "
            "When nextStep is wait, the elicitor is still processing; read the task again shortly."
        ),
        "inputSchema": {"type": "object", "required": ["task"], "additionalProperties": False,
                        "properties": {"task": TASK_ARG}},
        "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
                        "openWorldHint": False},
    },
    {
        "name": "answer_task_question",
        "title": "Answer the pending HybridTeam question",
        "description": (
            "Submit the user's answer to the specific pending question of their own task. Pass the uid, "
            "resourceVersion and questionId exactly as returned by get_task_draft. A changed task or a "
            "different pending question is refused; read the task again and show the user the current "
            "question. Retrying the same answer does not record it twice."
        ),
        "inputSchema": {
            "type": "object",
            "required": ["task", "uid", "resourceVersion", "questionId", "answer"],
            "additionalProperties": False,
            "properties": {
                "task": TASK_ARG,
                "uid": {"type": "string", "minLength": 1, "maxLength": 128},
                "resourceVersion": {"type": "string", "minLength": 1, "maxLength": 128},
                "questionId": {"type": "string", "minLength": 1, "maxLength": 100},
                "answer": {"type": "string", "minLength": 1, "maxLength": 5000,
                           "description": "The user's answer, in their words."},
            },
        },
        "annotations": {"readOnlyHint": False, "destructiveHint": False, "idempotentHint": True,
                        "openWorldHint": False},
    },
]
# Read-only companion that Liz's human-validation middleware resolves by the exact name
# "<tool>Plan", calls with the same arguments and reads as a JSON confirmation plan.
PREVIEW = "answer_task_questionPlan"
PREVIEW_TOOL = {
    "name": PREVIEW,
    "title": "Preview a HybridTeam answer",
    "description": (
        "Read-only confirmation preview for answer_task_question. Returns the exact answer that "
        "answer_task_question would record, as a Rancher confirmation plan, after the same owner, uid, "
        "resourceVersion and pending question checks. It never writes."
    ),
    "inputSchema": next(t for t in TOOLS if t["name"] == "answer_task_question")["inputSchema"],
    "annotations": {"readOnlyHint": True, "destructiveHint": False, "idempotentHint": True,
                    "openWorldHint": False},
}
ALL_TOOLS = TOOLS + [PREVIEW_TOOL]


def display_text(text):
    """Encode answer text for the Rancher confirmation, which renders plan values as sanitized HTML.

    Escaping keeps every character visible as typed instead of being parsed as markup. Leading and
    repeated spaces become no-break spaces so the white-space: pre-line layout keeps them.
    """
    return re.sub(r"(?m)^ | (?= )", "&nbsp;", html.escape(text, quote=True))


INSTRUCTIONS = (
    "HybridTeam captures a software engineering task for the signed-in Rancher user. Open a draft with the "
    "user's own request, show them the pending question and submit only their answer. Do not answer on the "
    "user's behalf. When the brief is ready, give the user the studioUrl: the owner confirms the brief, "
    "reviews the proposed executor, runs and evaluates the task in Task Studio."
)


def check(schema, value, path="arguments"):
    """Validate the subset of JSON Schema used by the tool inputs."""
    if schema["type"] == "object":
        if not isinstance(value, dict):
            raise ToolError(path + " must be an object.")
        for key in schema.get("required", []):
            if key not in value:
                raise ToolError("Missing required argument: " + key + ".")
        for key, item in value.items():
            if key not in schema["properties"]:
                raise ToolError("Unexpected argument: " + key + ".")
            check(schema["properties"][key], item, key)
        return
    if not isinstance(value, str):
        raise ToolError(path + " must be a string.")
    if not schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", 1 << 30):
        raise ToolError(path + " must have between " + str(schema.get("minLength", 0)) + " and "
                        + str(schema["maxLength"]) + " characters.")
    if "pattern" in schema and not re.search(schema["pattern"], value):
        raise ToolError(path + " has an invalid format.")


DENIED = {
    401: "Rancher rejected the session. Sign in to Rancher again.",
    403: "Your Rancher account does not have permission for this operation in the HybridTeam project.",
    409: "The task changed. Read it again with get_task_draft before answering.",
    422: "The project API rejected the proposed task.",
    503: "Rancher or the project cluster is unavailable. Try again shortly.",
}
# Methods that only negotiate the transport or describe the fixed tool schemas.
DISCOVERY = ("initialize", "ping", "tools/list")
UNAVAILABLE = "No task of yours with that name exists in this project."


class Bridge:
    def __init__(self, api, studio):
        self.api = api
        self.studio = studio_origin(studio)

    # Tool implementations -------------------------------------------------

    def view(self, task, already=False):
        meta, spec, status = task["metadata"], task["spec"], task.get("status") or {}
        current = phase(task)
        question = status.get("question") if current == "Clarifying" else None
        brief = spec.get("brief") or status.get("brief") or None
        if brief:
            brief = {k: str(brief[k]) for k in ("outcome", "context", "constraints", "acceptance") if brief.get(k)}
        step = {"Clarifying": "answer", "Processing": "wait", "AwaitingConfirmation": "confirm-in-studio"}
        result = {
            "task": meta["name"],
            "uid": meta["uid"],
            "resourceVersion": meta["resourceVersion"],
            "phase": current,
            "request": spec["request"],
            "question": ({"id": str(question["id"]), "text": str(question.get("text", ""))}
                         if isinstance(question, dict) and question.get("id") else None),
            "brief": brief or None,
            "studioUrl": self.studio + "/#/task/" + quote(meta["name"], safe=""),
            "nextStep": step.get(current, "continue-in-studio"),
            "alreadyRecorded": already,
        }
        if status.get("message"):
            result["message"] = str(status["message"])[:600]
        return result

    def owned(self, token, owner, name):
        try:
            task = self.api.task(token, name)
        except ApiError as exc:
            # A missing task and a task hidden by RBAC look the same to the caller.
            if exc.status in (403, 404):
                raise ToolError(UNAVAILABLE) from exc
            raise
        if task.get("spec", {}).get("requestedBy") != owner:
            raise ToolError(UNAVAILABLE)
        return task

    def open_task_draft(self, token, owner, args):
        request = args["request"].strip()
        if not request:
            raise ToolError("Describe the request.")
        name = "studio-" + str(uuid.uuid5(DRAFT_NAMESPACE, owner + "\n" + args["draftKey"]))
        body = {
            "apiVersion": VERSION,
            "kind": "EngineeringTask",
            "metadata": {"name": name, "namespace": self.api.namespace,
                         "annotations": {INTAKE_ANNOTATION: "liz"}},
            "spec": {"requestedBy": owner, "request": request, "action": "elicit", "answers": []},
        }
        try:
            return self.view(self.api.create(token, body))
        except ApiError as exc:
            if exc.status != 409:
                raise
        previous = self.owned(token, owner, name)
        if previous["spec"]["request"] != request:
            raise ToolError("This draftKey already names a different request. Use a new draftKey.")
        return self.view(previous, already=True)

    def get_task_draft(self, token, owner, args):
        return self.view(self.owned(token, owner, args["task"]))

    def answerable(self, token, owner, args):
        """Read the task and apply every answer check. Returns (task, entry, already recorded)."""
        answer = args["answer"].strip()
        if not answer:
            raise ToolError("Provide the user's answer.")
        task = self.owned(token, owner, args["task"])
        meta, spec, status = task["metadata"], task["spec"], task.get("status") or {}
        if meta["uid"] != args["uid"]:
            raise ToolError("This task was replaced. Read it again with get_task_draft.")
        entry = {"questionId": args["questionId"], "answer": answer}
        if entry in spec.get("answers", []):
            return task, entry, True
        if meta["resourceVersion"] != args["resourceVersion"]:
            raise ToolError(DENIED[409])
        pending = status.get("question") or {}
        if phase(task) != "Clarifying" or pending.get("id") != args["questionId"]:
            raise ToolError("That question is no longer pending. Read the task again and show the "
                            "user the current question.")
        return task, entry, False

    def answer_task_questionPlan(self, token, owner, args):  # noqa: N802 - name fixed by Liz
        task, entry, already = self.answerable(token, owner, args)
        if already:
            # Nothing would be written, so there is no action for the owner to confirm.
            raise ToolError("This answer is already recorded for that question. Read the task again "
                            "with get_task_draft; nothing needs to be saved.")
        return [{
            "type": "patch",
            "resource": {"cluster": self.api.cluster, "namespace": self.api.namespace,
                         "kind": "EngineeringTask", "name": task["metadata"]["name"]},
            "payload": {"patch": [{"op": "add", "path": "/spec/answers/-",
                                   "value": display_text(entry["answer"])}]},
        }]

    def answer_task_question(self, token, owner, args):
        for _ in range(2):
            # Rechecked on every call, including after the owner confirmed a preview.
            task, entry, already = self.answerable(token, owner, args)
            if already:
                return self.view(task, already=True)
            spec = task["spec"]
            try:
                updated = self.api.patch(token, task, {"action": "elicit",
                                                       "answers": [*spec.get("answers", []), entry]})
            except ApiError as exc:
                if exc.status != 409:
                    raise
                # A concurrent identical submission may have won; the next read decides.
                args = {**args, "resourceVersion": "\0"}
                continue
            return self.view(updated)
        raise ToolError(DENIED[409])

    # MCP protocol ------------------------------------------------------------

    def tools(self, structured):
        listed = []
        for tool in ALL_TOOLS:
            item = {k: v for k, v in tool.items() if structured or k != "title"}
            if structured and tool is not PREVIEW_TOOL:
                item["outputSchema"] = VIEW
            listed.append(item)
        return listed

    def call_tool(self, token, owner, params, structured):
        name, args = params.get("name"), params.get("arguments", {})
        tool = next((t for t in ALL_TOOLS if t["name"] == name), None)
        if tool is None:
            raise RpcError(-32602, "Unknown tool: " + str(name))
        # A failed preview is prose, never JSON, so Liz cannot turn it into a confirmation plan.
        prefix = "Preview unavailable: " if tool is PREVIEW_TOOL else ""
        try:
            check(tool["inputSchema"], args)
            result = getattr(self, name)(token, owner, args)
        except ToolError as exc:
            return {"content": [{"type": "text", "text": prefix + str(exc)}], "isError": True}
        except ApiError as exc:
            message = DENIED.get(exc.status, "Rancher could not complete the request.")
            return {"content": [{"type": "text", "text": prefix + message}], "isError": True}
        reply = {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}], "isError": False}
        if structured and tool is not PREVIEW_TOOL:
            reply["structuredContent"] = result
        return reply

    def dispatch(self, message, token, owner, version):
        method, params = message["method"], message.get("params") or {}
        if not isinstance(params, dict):
            raise RpcError(-32602, "Parameters must be an object.")
        if method == "initialize":
            requested = params.get("protocolVersion")
            return {
                "protocolVersion": requested if requested in SUPPORTED else LATEST,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "hybridteam-liz", "title": "HybridTeam task intake",
                               "version": SERVER_VERSION},
                "instructions": INSTRUCTIONS,
            }
        if method == "ping":
            return {}
        structured = version >= STRUCTURED_SINCE
        if method == "tools/list":
            return {"tools": self.tools(structured)}
        if method == "tools/call":
            return self.call_tool(token, owner, params, structured)
        raise RpcError(-32601, "Method not found: " + str(method))

    def handle(self, method, path, headers, body, labels=None):
        """Return (status, headers, body) for one HTTP exchange on the MCP endpoint.

        ``labels`` receives fixed log labels for the recognized MCP method and tool. Arbitrary
        client-supplied names never reach it.
        """
        labels = {} if labels is None else labels
        if path.split("?", 1)[0] != "/mcp":
            return plain(404, "Not found.")
        if headers.get("origin"):
            # Liz calls server to server. A browser origin is never accepted.
            return plain(403, "Cross-origin requests are not accepted.")
        if method != "POST":
            # Stateless JSON responses only: no server-initiated stream and no session to delete.
            return 405, {"Allow": "POST", "Content-Type": "text/plain"}, b"Use POST.\n"
        accept = headers.get("accept", "")
        if "application/json" not in accept and "*/*" not in accept:
            return plain(406, "Accept application/json.")
        if headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            return plain(415, "Send application/json.")
        if len(body) > MAX_BODY:
            return plain(413, "The message is too large.")
        try:
            message = json.loads(body)
        except ValueError:
            return rpc(400, None, error=(-32700, "Parse error."))
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return rpc(400, None, error=(-32600, "Send one JSON-RPC 2.0 message."))
        labels.update(method_label(message), tool=tool_label(message))
        ident = message.get("id")
        is_request = isinstance(message.get("method"), str) and "id" in message
        if is_request and (ident is None or isinstance(ident, bool) or not isinstance(ident, (str, int))):
            return rpc(400, None, error=(-32600, "A request needs a string or integer id."))
        method = message.get("method")
        version = headers.get("mcp-protocol-version")
        if method != "initialize" and version and version not in SUPPORTED:
            return rpc(400, ident if is_request else None,
                       error=(-32600, "Unsupported MCP-Protocol-Version: " + version))
        version = version if version in SUPPORTED else DEFAULT_VERSION
        if not is_request:
            if method or "result" in message or "error" in message:
                return 202, {}, b""
            return rpc(400, None, error=(-32600, "Invalid JSON-RPC message."))
        if method in DISCOVERY:
            # Fixed negotiation and tool schemas only. Liz validates a new AIAgentConfig without a
            # signed-in user, so these never call Rancher and never touch project or task data.
            token = owner = None
        else:
            token = headers.get("r_token", "").strip()
            if not token or len(token) > 4096 or not token.isprintable() or " " in token:
                return rpc(401, ident, error=(-32001, "Sign in to Rancher to use HybridTeam."))
            try:
                owner = self.api.who(token)
            except ApiError as exc:
                if exc.status == 503:
                    return rpc(503, ident, error=(-32603, DENIED[503]))
                return rpc(401 if exc.status == 401 else 403, ident,
                           error=(-32001, DENIED.get(exc.status, DENIED[401])))
        try:
            result = self.dispatch(message, token, owner, version)
        except RpcError as exc:
            return rpc(200, ident, error=(exc.code, str(exc)))
        return rpc(200, ident, result=result)


LOGGED_METHODS = ("initialize", "ping", "tools/list", "tools/call", "notifications/initialized",
                  "notifications/cancelled")
LOGGED_TOOLS = tuple(t["name"] for t in ALL_TOOLS)
LOGGED_VERBS = ("GET", "POST", "DELETE", "PUT", "PATCH", "HEAD")


def method_label(message):
    method = message.get("method")
    if method in LOGGED_METHODS:
        return {"method": method}
    if method is None:
        return {"method": "response" if "result" in message or "error" in message else "invalid"}
    return {"method": "other"}


def tool_label(message):
    if message.get("method") != "tools/call":
        return "-"
    params = message.get("params")
    name = params.get("name") if isinstance(params, dict) else None
    return name if name in LOGGED_TOOLS else "unknown"


def path_label(path):
    path = (path or "").split("?", 1)[0]
    return path if path in ("/mcp", "/healthz") else "other"


class RpcError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def plain(status, text):
    return status, {"Content-Type": "text/plain; charset=utf-8"}, (text + "\n").encode()


def rpc(status, ident, result=None, error=None):
    payload = {"jsonrpc": "2.0", "id": ident}
    if error:
        payload["error"] = {"code": error[0], "message": error[1]}
    else:
        payload["result"] = result
    return status, {"Content-Type": "application/json"}, json.dumps(payload, ensure_ascii=False).encode()


def make_handler(bridge):
    class Handler(BaseHTTPRequestHandler):
        server_version = "hybridteam-liz"
        timeout = 30
        sys_version = ""
        protocol_version = "HTTP/1.1"

        def exchange(self):
            self.labels = {}
            if path_label(self.path) == "/healthz" and self.command == "GET":
                status, headers, body = 200, {"Content-Type": "application/json"}, b'{"ready":true}'
            else:
                length = self.headers.get("Content-Length")
                if (self.command == "POST" and length is None) or (length is not None and not length.isdigit()):
                    status, headers, body = plain(411, "Content-Length is required.")
                elif length and int(length) > MAX_BODY:
                    status, headers, body = plain(413, "The message is too large.")
                    self.close_connection = True
                else:
                    data = self.rfile.read(int(length)) if length else b""
                    lowered = {k.lower(): v for k, v in self.headers.items()}
                    status, headers, body = bridge.handle(self.command, self.path, lowered, data, self.labels)
            self.send_response(status)
            for key, value in {**headers, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                               "Content-Length": str(len(body))}.items():
                self.send_header(key, value)
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_DELETE = do_PUT = do_PATCH = exchange

        def log_request(self, code="-", size="-"):
            # Fixed labels and the status only. Paths, queries, headers, bodies and client-chosen
            # names are never logged, since they can carry credentials or user data.
            labels = getattr(self, "labels", {})
            verb = getattr(self, "command", None)
            log.info("http=%s path=%s method=%s tool=%s status=%s",
                     verb if verb in LOGGED_VERBS else "other", path_label(getattr(self, "path", "")),
                     labels.get("method", "-"), labels.get("tool", "-"), int(code) if isinstance(code, int) else 0)

        def log_error(self, fmt, *args):
            # send_error formats the raw request line into its message; log_request records the status.
            pass

        def log_message(self, fmt, *args):
            pass

    return Handler


class Server(ThreadingHTTPServer):
    daemon_threads = True

    def handle_error(self, request, client_address):
        error = sys.exc_info()[1]
        if isinstance(error, (ConnectionError, TimeoutError, ssl.SSLError)):
            # Clients such as Liz routinely drop a connection after each exchange.
            log.debug("connection closed by client: %s", type(error).__name__)
            return
        log.error("request failed: %s", type(error).__name__)
    request_queue_size = 64
    tls = None

    def finish_request(self, request, client_address):
        # The TLS handshake runs in the connection's thread, so a slow client cannot stall accept().
        request.settimeout(30)
        if not self.tls:
            return super().finish_request(request, client_address)
        try:
            # wrap_socket detaches the accepted socket, so this TLS socket owns the connection.
            connection = self.tls.wrap_socket(request, server_side=True)
        except (OSError, ssl.SSLError):
            return
        with connection:
            try:
                super().finish_request(connection, client_address)
            finally:
                try:
                    connection.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass


def server(bridge, address, port, tls=None):
    httpd = Server((address, port), make_handler(bridge))
    httpd.tls = tls
    return httpd


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    env = os.environ
    api = RancherAPI(env["HT_RANCHER_API"], env["HT_CLUSTER"], env["HT_NAMESPACE"], env.get("HT_RANCHER_CA"))
    bridge = Bridge(api, env["HT_STUDIO_ORIGIN"])
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    tls.minimum_version = ssl.TLSVersion.TLSv1_2
    tls.load_cert_chain(env["HT_TLS_CERT"], env["HT_TLS_KEY"])
    httpd = server(bridge, env.get("HT_LISTEN", "0.0.0.0"), int(env.get("HT_PORT", "8443")), tls)
    log.info("serving MCP on port %s for %s/%s", httpd.server_address[1], api.cluster, api.namespace)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
