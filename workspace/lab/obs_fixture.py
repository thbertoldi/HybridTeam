"""Serve Studio with a synthetic project for a single public OBS read.

Set HT_STUDIO_DIST to a compiled Studio build. The first two stdout lines
give the loopback origin and a private temporary login file. Open
#/catalog/result. Touch "revoked" beside the login to withdraw the grant
until restart. Only --public-read permits an anonymous request to OBS.
"""

import argparse
import json
import os
import secrets
import signal
import socket
import sys
import tempfile
from contextlib import nullcontext
from functools import partial
from pathlib import Path
from unittest.mock import patch

import httpx
import uvicorn
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.responses import JSONResponse

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE))
from hybridteam_workspace import app as studio
from hybridteam_workspace import obs_mcp
from hybridteam_workspace.catalog import Draft, prepare
from hybridteam_workspace.operation_grants import (
    DESTINATION,
    OPERATION,
    permission_settings,
    tool_reference,
)
from lab.source_fixture import FixtureRancher

OWNER = "fixture"
NAMESPACE = "engineering"
GATEWAY = "https://gateway.invalid/mcp"
URL = "https://api.opensuse.org/public/build/openSUSE:Factory/standard/x86_64/_jobhistory?package=coreutils&limit=2"
TARGET = {"project": "openSUSE:Factory", "repository": "standard", "architecture": "x86_64",
          "package": "coreutils", "sourceRevision": "97080145501f45fc8ba97c4b9d9a6a5d"}


def catalog(withdrawn):
    entries = {}

    def add(name, kind, label, settings, **fields):
        draft = Draft(name=name, kind=kind, displayName="Fixture · " + label,
                      settings=settings, version="1.0.0", **fields)
        entries[name] = {
            "apiVersion": "hybridteam.local/v1alpha1", "kind": "CatalogEntry",
            "metadata": {"name": name, "namespace": NAMESPACE, "uid": "fixture-" + name,
                         "generation": 1, "resourceVersion": "20"},
            "spec": prepare(draft, entries),
            "status": {"decision": "Approved", "approvedBy": "fixture-reviewer", "observedGeneration": 1},
        }

    add("gateway", "gateway", "MCP gateway", {"endpoint": GATEWAY, "transport": "Streamable HTTP"})
    add("grant", "permission", "Read one OBS result", permission_settings(OWNER, NAMESPACE, TARGET))
    add("result", "tool", "OBS build history", {
        "gateway": "gateway", "requiredGrant": "grant", "destination": DESTINATION, "operation": OPERATION,
    }, reference=tool_reference(obs_mcp.tools_list()["tools"][0]),
        componentVersions={"gateway": "1.0.0", "grant": "1.0.0"})
    if withdrawn:
        entries["grant"]["metadata"]["resourceVersion"] = "21"
        entries["grant"]["status"]["decision"] = "Rejected"
    return entries


class Project(FixtureRancher):
    def __init__(self, *args, password, revoked):
        super().__init__(*args)
        self.password, self.revoked = password, revoked
        self.session = secrets.token_urlsafe(32)
        self.withdrawn = False

    def login(self, username, password):
        if username != OWNER or not secrets.compare_digest(password.encode(), self.password.encode()):
            raise HTTPException(401, "Use the temporary fixture login.")
        return self.session

    def who(self, token):
        if token != self.session:
            raise HTTPException(401, "Unknown fixture session.")
        return OWNER

    def permitted(self, token, verb, resource, *args, **kwargs):
        self.who(token)
        return verb in {"list", "get"} and resource in {"engineeringtasks", "catalogentries"}

    def call(self, method, path, token=None, data=None, patch=False):
        self.who(token)
        if (method, path) == ("POST", "/v3/tokens?action=logout"):
            return {}
        if method != "GET":
            raise HTTPException(403, "This project is read-only.")
        collection = self.project + "/catalogentries"
        if path == collection or path.startswith(collection + "/"):
            if self.revoked.exists():
                self.withdrawn = True
            entries = catalog(self.withdrawn)
            if path == collection:
                return {"items": list(entries.values())}
            name = path.removeprefix(collection + "/")
            if name not in entries:
                raise HTTPException(404, "Unknown fixture entry.")
            return entries[name]
        # Reuse the synthetic component review policy, binding and empty task list.
        return super().call(method, path, token, data, patch)


class History(httpx.BaseTransport):
    def __init__(self, public):
        self.upstream = httpx.HTTPTransport(trust_env=False) if public else None

    def handle_request(self, request):
        if request.method != "GET" or str(request.url) != URL:
            raise ValueError("Unexpected OBS read.")
        if self.upstream is None:
            sample = (f'<jobhistlist><jobhist package="coreutils" srcmd5="{TARGET["sourceRevision"]}" '
                      'code="succeeded" endtime="1767225600"/></jobhistlist>')
            return httpx.Response(200, headers={"Content-Type": "application/xml"}, content=sample)
        # Construct a new anonymous request. Never forward the incoming headers or body.
        return self.upstream.handle_request(httpx.Request(
            "GET", URL, headers={"Accept": "application/xml, text/xml", "Accept-Encoding": "identity"},
            extensions={"timeout": httpx.Timeout(8).as_dict()},
        ))

    def close(self):
        if self.upstream is not None:
            self.upstream.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--public-read", action="store_true", help="Allow the fixed anonymous OBS GET on confirmation")
    args = parser.parse_args()
    dist = Path(os.getenv("HT_STUDIO_DIST") or WORKSPACE / "ui/dist").resolve()
    if not (dist / "index.html").is_file():
        parser.error("Set HT_STUDIO_DIST to a compiled Studio directory.")

    with tempfile.TemporaryDirectory(prefix="studio-obs-") as tmp, socket.socket() as listener:
        listener.bind(("127.0.0.7", 0))
        origin = f"http://127.0.0.7:{listener.getsockname()[1]}"
        root = Path(tmp)
        if root.is_relative_to(dist):
            parser.error("Set TMPDIR outside the Studio build.")
        login = root / "operator.json"
        password = secrets.token_urlsafe(24)
        with os.fdopen(os.open(login, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as handle:
            json.dump({"username": OWNER, "password": password}, handle)
        sites = root / "sites.json"
        sites.write_text('{"sites":[]}')
        env = {
            "KUBECONFIG": os.devnull, "HT_ORIGIN": origin, "HT_CLUSTER": "fixture", "HT_NAMESPACE": NAMESPACE,
            "HT_PROJECT_NAME": "Fixture · " + ("Public OBS read" if args.public_read else "Simulated OBS read"),
            "HT_RANCHER_API": "https://project.invalid", "HT_RANCHER_PUBLIC": origin,
            "HT_STATIC": str(dist), "HT_DATA": tmp, "HT_SOURCES": str(sites),
            "HT_OBS_MCP_GATEWAY": GATEWAY, "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
        }
        original = obs_mcp._history

        def history(target, transport):
            if target != TARGET or transport is not None:
                raise ValueError("Unexpected fixture target.")
            return original(TARGET, History(args.public_read))

        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(studio, "Rancher", partial(Project, password=password, revoked=root / "revoked")),
            patch.object(studio.Scheduler, "serve", return_value=None),
            patch.object(obs_mcp, "_history", history),
            nullcontext() if args.public_read else patch("socket.socket.connect", side_effect=AssertionError("Offline fixture")),
        ):
            app = studio.create_app()

            @app.middleware("http")
            async def loopback(request, call_next):
                if request.headers.get("host") != origin.removeprefix("http://"):
                    return JSONResponse({"detail": "Use the fixture origin."}, status_code=403)
                return await call_next(request)

            server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False))
            signal.signal(signal.SIGTERM, signal.default_int_handler)
            listener.listen()
            print(origin, login, sep="\n", flush=True)
            try:
                server.run(sockets=[listener])
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
