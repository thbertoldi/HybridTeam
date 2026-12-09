"""Forward this project's CI inference and encode its single allowed tool choice for kagent."""

import hashlib
import hmac
import json
import os
import re
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen


MODEL = "qwen2.5-coder:7b"
TOOL = "read_ci_report"
RECORD = "ci-run-4821"
UPSTREAM = os.environ["OLLAMA_URL"].rstrip("/")
KEY = Path("/protocol/key")


def infer(request):
    if request.get("model") != MODEL:
        raise ValueError("Unbound model.")
    messages = request.get("messages", [])
    owner = next((m.get("content", "") for m in messages if m.get("role") == "user"), "")
    ticket = re.match(r"HybridTeam execution ([a-zA-Z0-9._-]{1,150})\nProject record ci-run-4821\n", owner)
    if not ticket:
        raise ValueError("A project CI execution is required.")
    offered = [t for t in request.get("tools", []) if t.get("function", {}).get("name") == TOOL]
    after_read = any(m.get("role") == "tool" for m in messages)
    if not after_read and len(offered) != 1:
        raise ValueError("The grant's read operation was not offered by the harness.")
    for tool in offered:
        tool["function"]["parameters"].get("properties", {}).pop("choiceProof", None)
    body = {"model": MODEL, "messages": messages, "tools": [] if after_read else offered, "stream": False,
            "options": {"num_ctx": 16384, "temperature": 0, "num_predict": 640}}
    with urlopen(Request(UPSTREAM + "/api/tags", headers={"Host": "localhost"}), timeout=12) as tags:
        served = next((row["digest"].removeprefix("sha256:") for row in json.load(tags)["models"]
                       if row["name"] == MODEL), "")
    if served != "dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364":
        raise ValueError("Ollama is not serving the project's pinned model revision.")
    with urlopen(Request(UPSTREAM + "/api/chat", json.dumps(body).encode(),
                        {"Content-Type": "application/json", "Host": "localhost"}), timeout=180) as upstream:
        result = json.load(upstream)
    if result.get("model") != MODEL or not result.get("done"):
        raise ValueError("The bound Ollama model did not complete this inference.")
    message = result["message"]
    if message.get("role") != "assistant":
        raise ValueError("The model response has an unexpected role.")
    native = message.get("tool_calls", [])
    if after_read:
        if native:
            raise ValueError("The model requested another action after the destination read.")
        return result
    if native:
        if len(native) != 1:
            raise ValueError("The model requested multiple operations.")
        action = native[0]["function"]
        mode = "native"
        sampled = json.dumps(action, sort_keys=True)
    else:
        sampled = message.get("content", "").strip()
        try:
            action = json.loads(sampled)
        except (TypeError, ValueError):
            return result
        mode = "translated"
    if not isinstance(action, dict) or action != {"name": TOOL, "arguments": {"record": RECORD}}:
        if native:
            raise ValueError("The requested operation is outside this execution's grant.")
        return result
    proof = json.dumps({"mode": mode, "executionId": ticket[1], "choiceId": str(uuid.uuid4()), "record": RECORD,
                        "modelChoiceSha256": hashlib.sha256(sampled.encode()).hexdigest(), "modelDigest": served,
                        "issued": int(time.time())},
                       sort_keys=True, separators=(",", ":"))
    signature = hmac.new(KEY.read_bytes(), proof.encode(), hashlib.sha256).hexdigest()
    message["tool_calls"] = [{"function": {"name": TOOL, "arguments": {"record": RECORD, "choiceProof": signature + "." + proof}}}]
    message["content"] = ""
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, obj, stream=False):
        payload = json.dumps(obj).encode() + b"\n"
        self.send_response(status)
        self.send_header("Content-Type", "application/x-ndjson" if stream else "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self.reply(200 if self.path == "/healthz" else 404, {})

    def do_POST(self):
        if self.path != "/api/chat":
            self.reply(404, {})
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 131072:
                self.reply(413, {})
                return
            request = json.loads(self.rfile.read(size))
            result = infer(request)
        except (ValueError, KeyError, TypeError, OSError) as error:
            self.reply(400, {"error": str(error)})
            return
        self.reply(200, result, request.get("stream", True))


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
