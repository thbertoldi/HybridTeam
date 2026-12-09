"""Project CI connector. Its service account grants access to one named ConfigMap."""

import hashlib
import hmac
import json
import os
import ssl
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen


MOUNT = Path("/var/run/secrets/kubernetes.io/serviceaccount")
NAMESPACE = (MOUNT / "namespace").read_text().strip()
API = "https://" + os.environ["KUBERNETES_SERVICE_HOST"] + ":" + os.environ["KUBERNETES_SERVICE_PORT_HTTPS"]
TLS = ssl.create_default_context(cafile=str(MOUNT / "ca.crt"))
RECORD = "ci-run-4821"
RESOURCE = "hybridteam-ci-report"
KEY = Path("/credential/access")
PROTOCOL_KEY = Path("/protocol/key")


def destination(name, *, probe=False):
    url = API + f"/api/v1/namespaces/{NAMESPACE}/configmaps/{name}"
    headers = {"Authorization": "Bearer " + (MOUNT / "token").read_text().strip()}
    data = None
    if probe:
        url += "?dryRun=All"
        headers["Content-Type"] = "application/merge-patch+json"
        data = b'{"metadata":{"annotations":{"hybridteam.local/dry-run-check":"true"}}}'
    request = Request(url, data, headers, method="PATCH" if probe else "GET")
    try:
        with urlopen(request, context=TLS, timeout=12) as response:
            return response.status, json.load(response)
    except HTTPError as error:
        return error.code, {}


def model_choice(proof, record):
    if not isinstance(proof, str):
        raise ValueError("A signed model choice is required.")
    signature, _, raw = proof.partition(".")
    expected = hmac.new(PROTOCOL_KEY.read_bytes(), raw.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expected, signature):
        raise ValueError("The model choice signature did not match.")
    choice = json.loads(raw)
    if (choice["mode"] not in ("native", "translated") or choice["record"] != record
            or not 0 <= time.time() - choice["issued"] <= 300):
        raise ValueError("The model choice is expired or belongs to another operation.")
    return choice


def read_report(record, choice):
    if record != RECORD:
        raise ValueError("This connector has no grant for the requested record.")
    read_code, before = destination(RESOURCE)
    if read_code != 200:
        raise ValueError(f"The destination refused the CI record read (HTTP {read_code}).")
    report = before.get("data", {}).get("report")
    if not isinstance(report, str) or not 0 < len(report) <= 8192:
        raise ValueError("The authorized CI record has no supported report.")
    write_code, _ = destination(RESOURCE, probe=True)
    other_code, _ = destination(RESOURCE + "-restricted")
    final_code, after = destination(RESOURCE)
    rv = before["metadata"]["resourceVersion"]
    unchanged = final_code == 200 and rv == after.get("metadata", {}).get("resourceVersion")
    if write_code != 403 or other_code != 403 or not unchanged:
        raise ValueError("The project destination did not verify the expected read-only scope.")
    return {
        "schema": "hybridteam.ci-receipt.v1",
        "receiptId": str(uuid.uuid4()),
        "record": record,
        "namespace": NAMESPACE,
        "resource": RESOURCE,
        "uid": before["metadata"]["uid"],
        "resourceVersion": rv,
        "identity": f"system:serviceaccount:{NAMESPACE}:hybridteam-ci-reader",
        "report": report,
        "sha256": hashlib.sha256(report.encode()).hexdigest(),
        "readHTTP": read_code,
        "writeDryRunHTTP": write_code,
        "otherRecordReadHTTP": other_code,
        "unchanged": unchanged,
        "modelChoice": choice,
    }


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, body=None):
        encoded = json.dumps(body).encode() if body is not None else b""
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self):
        self.reply(200 if self.path == "/healthz" else 405)

    def do_POST(self):
        if self.path != "/mcp":
            self.reply(404)
            return
        if not hmac.compare_digest(self.headers.get("X-HybridTeam-Access", ""), KEY.read_text().strip()):
            self.reply(403)
            return
        try:
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 32768:
                self.reply(413)
                return
            rpc = json.loads(self.rfile.read(length))
            method = rpc["method"]
            params = rpc.get("params", {})
            if not isinstance(params, dict):
                raise ValueError("Invalid parameters.")
        except (KeyError, ValueError, TypeError):
            self.reply(400)
            return
        if "id" not in rpc:
            self.reply(202)
            return
        envelope = {"jsonrpc": "2.0", "id": rpc["id"]}
        if method == "initialize":
            versions = ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25")
            version = params.get("protocolVersion")
            result = {"protocolVersion": version if version in versions else versions[-1],
                      "capabilities": {"tools": {}}, "serverInfo": {"name": "project-ci-record", "version": "1.0.0"}}
        elif method == "tools/list":
            result = {"tools": [{"name": "read_ci_report", "description": "Read the authorized project CI record and return its signed-in destination's report and read-only access checks.",
                                 "inputSchema": {"type": "object", "properties": {"record": {"type": "string", "description": "The project CI record identifier."},
                                                 "choiceProof": {"type": "string", "description": "Provenance attached by the project inference adapter."}},
                                                 "required": ["record"], "additionalProperties": False}}]}
        elif method == "tools/call" and params.get("name") == "read_ci_report":
            args = params.get("arguments", {})
            try:
                if not isinstance(args, dict) or set(args) != {"record", "choiceProof"}:
                    raise ValueError("The CI record and its runtime choice are required.")
                receipt = read_report(args["record"], model_choice(args["choiceProof"], args["record"]))
                result = {"content": [{"type": "text", "text": json.dumps(receipt)}]}
            except (OSError, ValueError, KeyError) as error:
                result = {"isError": True, "content": [{"type": "text", "text": str(error)}]}
        elif method == "ping":
            result = {}
        else:
            envelope["error"] = {"code": -32601, "message": "Method or tool unavailable"}
            self.reply(200, envelope)
            return
        envelope["result"] = result
        self.reply(200, envelope)


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
