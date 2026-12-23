"""Serve Studio on loopback with a disposable project and one synthetic Jira issue.

Set HT_STUDIO_DIST or HT_STATIC to the compiled UI and run
python -B workspace/lab/source_fixture.py --issue /tmp/issue.json [--port 0]

Sign in with fixture / fixture and connect Tracker issues. Each sync reads
ENG-7 from the supplied file, for example
{"summary":"Document pagination","description":"Show the next page.","updated":"2026-01-01T00:00:00Z"}
"""

import argparse
import json
import os
import signal
import socket
import sys
import tempfile
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path
from threading import Lock
from unittest.mock import patch
from uuid import uuid4

import httpx
import uvicorn
from cryptography.fernet import Fernet
from fastapi import HTTPException

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE))
from hybridteam_workspace import app as studio
from hybridteam_workspace.component_review import GUARD
from hybridteam_workspace.rancher import Rancher
from hybridteam_workspace.sources import Sources

SOURCE = {
    "metadata": {"name": "tracker-items", "namespace": "engineering", "uid": "fixture-source",
                 "generation": 1, "resourceVersion": "1"},
    "spec": {"category": "Integration", "displayName": "Tracker issues", "version": "1.0",
             "enabled": True, "reviewRequired": True, "reference": "hybridteam://sources/tracker-items/1.0",
             "settings": {"purpose": "activity", "site": "tracker", "project": "ENG", "ref": ""}},
    "status": {"decision": "Approved", "approvedBy": "synthetic-reviewer", "observedGeneration": 1},
}


class FixtureRancher(Rancher):
    """Keep the Studio creation and conflict handling paths, with no downstream HTTP."""

    def __init__(self, *args):
        super().__init__(*args)
        self.tasks = {}
        self.lock = Lock()

    def login(self, username, password):
        if (username, password) != ("fixture", "fixture"):
            raise HTTPException(401, "Use the synthetic fixture account.")
        return "fixture-session"

    def who(self, token):
        return "fixture"

    def permitted(self, token, verb, resource, *args, **kwargs):
        return verb in {"engineeringtasks": {"list", "get", "create"},
                        "catalogentries": {"list", "get"}, "connections": {"manage"}}.get(resource, ())

    def call(self, method, path, token=None, data=None, patch=False):
        if method == "POST" and path == "/v3/tokens?action=logout":
            return {}
        if method == "GET":
            if path == self.project + "/catalogentries":
                return {"items": [deepcopy(SOURCE)]}
            if path == self.project + "/catalogentries/tracker-items":
                return deepcopy(SOURCE)
            policies = self.apis + "/admissionregistration.k8s.io/v1/"
            meta = {"name": GUARD, "generation": 1, "uid": "fixture-guard", "resourceVersion": "1"}
            if path == policies + "validatingadmissionpolicies/" + GUARD:
                rule = {"resources": ["catalogentries", "catalogentries/status"], "operations": ["UPDATE"],
                        "apiGroups": ["hybridteam.local"], "apiVersions": ["v1alpha1"]}
                return {"metadata": meta, "status": {"observedGeneration": 1},
                        "spec": {"failurePolicy": "Fail", "matchConstraints": {"resourceRules": [rule]}}}
            if path == policies + "validatingadmissionpolicybindings/" + GUARD:
                return {"metadata": meta, "spec": {"policyName": GUARD, "validationActions": ["Deny"]}}

        tasks = self.project + "/engineeringtasks"
        with self.lock:
            if method == "GET" and path == tasks:
                return {"items": deepcopy(list(self.tasks.values()))}
            if method == "GET" and path.startswith(tasks + "/"):
                name = path.removeprefix(tasks + "/")
                if name in self.tasks:
                    return deepcopy(self.tasks[name])
            if method == "POST" and path == tasks:
                name = data["metadata"]["name"]
                if name in self.tasks:
                    raise HTTPException(409, "Task already exists.")
                task = deepcopy(data)
                task["metadata"].update(uid=str(uuid4()), generation=1, resourceVersion="1",
                                        creationTimestamp=datetime.now(UTC).isoformat())
                self.tasks[name] = task
                return deepcopy(task)
        raise HTTPException(404, "The requested project resource was not found.")


def tracker(issue):
    def read(request):
        if (request.method, request.url.host, request.url.path) != ("GET", "tracker.invalid", "/rest/api/3/search/jql"):
            return httpx.Response(404)
        try:
            fields = json.loads(issue.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise HTTPException(422, "Cannot read the fixture issue JSON.") from None
        if not isinstance(fields, dict) or not all(
            isinstance(fields.get(key), str) for key in ("summary", "description", "updated")
        ):
            raise HTTPException(422, "Provide summary, description and updated strings.")
        return httpx.Response(200, json={"issues": [{"key": "ENG-7", "fields": fields}]})

    return httpx.MockTransport(read)


def main(rancher_class=FixtureRancher):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issue", required=rancher_class is FixtureRancher, type=Path, default=Path(os.devnull))
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--isolated-origin", nargs="?", const="127.0.0.2", choices=["127.0.0.2", "127.0.0.3"],
                        help="Use a separate loopback host on Linux to avoid replacing Studio cookies.")
    args = parser.parse_args()
    dist = Path(os.getenv("HT_STUDIO_DIST") or os.getenv("HT_STATIC") or WORKSPACE / "ui/dist")
    if not (dist / "index.html").is_file():
        parser.error("Set HT_STUDIO_DIST or HT_STATIC to the compiled Studio directory.")
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port from 0 through 65535.")

    with tempfile.TemporaryDirectory(prefix="studio-source-") as folder, socket.socket() as listener:
        host = args.isolated_origin or "127.0.0.1"
        listener.bind((host, args.port))
        origin = f"http://{host}:{listener.getsockname()[1]}"
        sites = [{"id": "tracker", "name": "Tracker", "kind": "jira",
                  "base": "https://tracker.invalid", "projects": {"ENG": {}}}]
        config = Path(folder, "sources.json")
        config.write_text(json.dumps({"sites": sites}))
        env = {
            "KUBECONFIG": os.devnull, "HT_ORIGIN": origin, "HT_CLUSTER": "trial", "HT_NAMESPACE": "engineering",
            "HT_RANCHER_API": "https://project.invalid", "HT_RANCHER_PUBLIC": origin,
            "HT_STATIC": str(dist), "HT_DATA": folder, "HT_SOURCES": str(config),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
        }
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(studio, "Rancher", rancher_class),
            patch.object(studio, "Sources", return_value=Sources(sites, tracker(args.issue))),
            patch.object(studio.Scheduler, "serve", return_value=None),
            patch("socket.socket.connect", side_effect=AssertionError("Outbound connections are disabled.")),
        ):
            server = uvicorn.Server(uvicorn.Config(studio.create_app(), access_log=False, proxy_headers=False))
            # Allow temporary state cleanup when Uvicorn re-raises SIGTERM after shutdown.
            signal.signal(signal.SIGTERM, signal.default_int_handler)
            listener.listen()
            print(origin, flush=True)
            try:
                server.run(sockets=[listener])
            except KeyboardInterrupt:
                pass


if __name__ == "__main__":
    main()
