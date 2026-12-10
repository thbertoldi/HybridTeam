"""Serve bounded artifact requests to the project's Ollama inference API."""

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.request import Request, urlopen


ARTIFACT_FORMAT = """The transport encodes your response in the artifact field for the caller. Write the
complete artifact as ordinary text or code in the requested format. Address every acceptance criterion in
the confirmed brief. If a concrete missing input prevents delivery, begin with INPUT_NEEDED: followed by
the missing information. The caller will encode that as missingInput. No tool operations are available."""


def inference(body, model, upstream):
    if body.get("model") != model or not isinstance(body.get("messages"), list):
        raise ValueError("Invalid project inference request.")
    # The selected engineering configuration permits a terminal artifact and zero operations.
    # kagent's native Ollama client does not forward the root AgentTemplate output schema.
    messages = [dict(m) for m in body["messages"]]
    guidance = next((m for m in messages if m.get("role") == "system"), None)
    if guidance is None:
        messages.insert(0, {"role": "system", "content": ARTIFACT_FORMAT})
    else:
        guidance["content"] = str(guidance.get("content", "")) + "\n" + ARTIFACT_FORMAT
    request = {"model": model, "messages": messages, "stream": False,
               "options": {"num_ctx": 16384, "temperature": 0, "num_predict": 2200}}
    data = json.dumps(request).encode()
    with urlopen(Request(upstream + "/api/chat", data, {"Content-Type": "application/json", "Host": "localhost"}),
                 timeout=240) as response:
        result = json.load(response)
    if (result.get("model") != model or result.get("done") is not True or
            result.get("message", {}).get("role") != "assistant" or result["message"].get("tool_calls")):
        raise ValueError("The provider returned an incomplete response or a tool operation.")
    original = result["message"].get("content", "").strip()
    if not original:
        raise ValueError("The provider returned no deliverable.")
    # Only encode the actual model reply. The workflow keeps the returned text and evaluates its envelope.
    if original.startswith("INPUT_NEEDED:"):
        value = {"artifact": "", "missingInput": original.partition(":")[2].strip()}
    else:
        value = {"artifact": original, "missingInput": ""}
    result["message"]["content"] = json.dumps(value, ensure_ascii=False)
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, code, value, mimetype="application/json"):
        payload = json.dumps(value).encode() + b"\n"
        self.send_response(code)
        self.send_header("Content-Type", mimetype)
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
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 256 * 1024:
                raise ValueError("Invalid request size.")
            body = json.loads(self.rfile.read(size))
            result = inference(body, os.environ["MODEL"], os.environ["OLLAMA_URL"].rstrip("/"))
        except (KeyError, TypeError, ValueError, URLError, TimeoutError, OSError):
            self.reply(502, {"error": "The project inference service could not return a bounded artifact."})
            return
        self.reply(200, result, "application/x-ndjson" if body.get("stream", True) else "application/json")


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
