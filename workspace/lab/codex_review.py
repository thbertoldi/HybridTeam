"""Inspect a private Codex batch in a read-only Studio on 127.0.0.5.

Set HT_STUDIO_DIST to the compiled Studio directory and run
python -B workspace/lab/codex_review.py --batch DIR [--port 0] [--credentials FILE]

The first stdout line is the URL. The temporary operator login is JSON in a
new 0600 file named on stderr. Stop the server to remove it and all sessions.
"""

import argparse
import hashlib
import json
import os
import secrets
import shutil
import signal
import socket
import sys
import tempfile
from contextlib import contextmanager
from functools import partial
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import uvicorn
from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.responses import JSONResponse

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE))
from hybridteam_workspace import app as studio
from hybridteam_workspace.delivery_inputs import digest
from hybridteam_workspace.rancher import Rancher

HOST = "127.0.0.5"
ACCOUNT = "operator"
NAMESPACE = "engineering"


def read_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("Expected a regular file.")
    return path.read_bytes()


def verify_change(path, status):
    run = status.get("run") or {}
    result = run.get("result", "")
    shows_patch = status["phase"] == "Succeeded" or "```diff" in result
    if shows_patch or "codeChange" in run:
        change = read_file(path.with_name("change.patch"))
        diff = "```diff\n" + change.decode("utf-8") + "```"
        if (
            not change
            or not status["executionId"]
            or run["executionId"] != status["executionId"]
            or hashlib.sha256(change).hexdigest() != run["codeChange"]["patchSha256"]
            or (shows_patch and (result.count("```diff") != 1 or not result.endswith(diff)))
        ):
            raise ValueError


def read_tasks(batch):
    """Read new task revisions on each request. Never build paths from HTTP input."""
    tasks = {}
    for path in sorted(batch.glob("*/task.json")):
        name = path.parent.name
        try:
            if path.parent.is_symlink():
                raise ValueError
            task = json.loads(read_file(path).decode("utf-8"))
            meta, spec, status = task["metadata"], task["spec"], task["status"]
            if (
                meta["name"] != name
                or meta["namespace"] != NAMESPACE
                or not meta["uid"]
                or not meta["creationTimestamp"]
                or not spec["request"]
                or spec["requestedBy"] != ACCOUNT
                or "evaluation" in spec
                or "evaluation" in status
            ):
                raise ValueError
            verify_change(path, status)
            tasks[name] = task
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            raise HTTPException(422, f"Cannot verify the local task or patch for {name}.") from exc
    return tasks


def catalog(tasks):
    """Project only the named components of these plans, without approval status."""
    entries = {}
    for task in tasks.values():
        plan = task["status"].get("plan") or {}
        components = {c["name"]: c for c in plan.get("components", [])}
        if len(components) != len(plan.get("components", [])):
            raise HTTPException(422, "A task lists the same component more than once.")
        agent = plan.get("agent")
        if agent and agent not in components:
            # A batch can share a profile across files. Keep its declared configuration
            # separate from each task's summary, materials, check module and receipt.
            profile = {
                "name": agent,
                "category": "Agent",
                "displayName": agent,
                "version": plan.get("agentVersion") or "Version unreported",
                "components": sorted(components),
                "componentVersions": {name: c["version"] for name, c in components.items()},
                "description": "Local Codex profile recorded in this batch.",
            }
            capabilities = plan.get("requiredCapabilities")
            if capabilities:
                if not isinstance(capabilities, list) or not all(isinstance(c, str) for c in capabilities):
                    raise HTTPException(422, "Invalid local profile capabilities.")
                profile["capabilities"] = sorted(set(capabilities))
            settings = {}
            for category, fields in (
                ("Model", ("requestedModel", "effort")),
                ("Harness", ("shell", "access", "output", "externalTools")),
                ("Runtime", ("mode", "test")),
            ):
                matches = [c for c in components.values() if c["category"] == category]
                if len(matches) == 1:
                    values = matches[0].get("settings") or {}
                    settings.update({key: values[key] for key in fields if key in values})
            if settings:
                profile["settings"] = settings
            components[agent] = profile
        for name, component in components.items():
            spec = {
                k: component[k]
                for k in (
                    "category",
                    "version",
                    "displayName",
                    "settings",
                    "description",
                    "capabilities",
                    "components",
                    "componentConditions",
                    "componentVersions",
                    "reference",
                )
                if k in component
            }
            if name in entries and entries[name]["spec"] != spec:
                raise HTTPException(422, f"Conflicting component revisions for {name} in this batch.")
            entries[name] = {
                "metadata": {
                    "name": name,
                    "namespace": NAMESPACE,
                    "uid": "local-" + name,
                    "generation": 1,
                    "resourceVersion": digest(spec),
                },
                "spec": spec,
            }
    return entries


class CodexProject(Rancher):
    def __init__(self, batch, password, *args):
        super().__init__(*args)
        self.batch = batch
        self.password = password
        self.token = secrets.token_urlsafe(32)

    def login(self, username, password):
        if username != ACCOUNT or not secrets.compare_digest(password.encode(), self.password.encode()):
            raise HTTPException(401, "Use the temporary operator login.")
        return self.token

    def who(self, token):
        if token != self.token:
            raise HTTPException(401, "Invalid local session.")
        return ACCOUNT

    def permitted(self, token, verb, resource, *args, **kwargs):
        return (
            token == self.token
            and verb in ("get", "list")
            and resource in ("engineeringtasks", "catalogentries")
        )

    def call(self, method, path, token=None, data=None, patch=False):
        self.who(token)
        if method == "POST" and path == "/v3/tokens?action=logout":
            return {}
        if method != "GET":
            raise HTTPException(403, "This Codex batch is read-only.")
        for resource in ("engineeringtasks", "catalogentries"):
            base = self.project + "/" + resource
            if path == base or path.startswith(base + "/"):
                items = read_tasks(self.batch)
                if resource == "catalogentries":
                    try:
                        items = catalog(items)
                    except (KeyError, TypeError, AttributeError) as exc:
                        raise HTTPException(422, "Cannot read the recorded component revisions.") from exc
                if path == base:
                    return {"items": list(items.values())}
                if item := items.get(path.removeprefix(base + "/")):
                    return item
        raise HTTPException(404, "Local record not found.")


@contextmanager
def review_app(batch, dist, origin, credentials=None):
    batch, dist = batch.resolve(), dist.resolve()
    if not batch.is_dir() or batch.is_relative_to(dist):
        raise ValueError("Choose a private batch directory outside the Studio build.")
    if not (dist / "index.html").is_file():
        raise ValueError("Set HT_STUDIO_DIST to the compiled Studio directory.")
    with tempfile.TemporaryDirectory(prefix="studio-codex-") as folder:
        root = Path(folder)
        login = credentials or root / "operator.json"
        if login.resolve().is_relative_to(batch) or login.resolve().is_relative_to(dist):
            raise ValueError("Choose a new credentials file outside the batch and Studio build.")
        static = root / "ui"
        static.mkdir()
        index = (dist / "index.html").read_text(encoding="utf-8")
        marker = '<meta name="hybridteam-codex-review" content="local">'
        (static / "index.html").write_text(index.replace("</head>", marker + "</head>", 1), encoding="utf-8")
        if (dist / "assets").is_dir():
            shutil.copytree(dist / "assets", static / "assets", symlinks=True)
        config = root / "sources.json"
        config.write_text('{"sites":[]}')
        env = {
            "KUBECONFIG": os.devnull,
            "HT_ORIGIN": origin,
            "HT_NAMESPACE": NAMESPACE,
            "HT_CLUSTER": "codex-local",
            "HT_PROJECT_NAME": "Local Codex · Read only",
            "HT_RANCHER_API": "https://project.invalid",
            "HT_RANCHER_PUBLIC": origin,
            "HT_STATIC": str(static),
            "HT_DATA": folder,
            "HT_SOURCES": str(config),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
        }
        password = secrets.token_urlsafe(24)
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(studio, "Rancher", partial(CodexProject, batch, password)),
            patch.object(studio.Scheduler, "serve", return_value=None),
            patch("socket.socket.connect", side_effect=AssertionError("Outbound connections are disabled.")),
        ):
            app = studio.create_app()

            @app.middleware("http")
            async def read_only(request, call_next):
                if request.headers.get("host") != urlsplit(origin).netloc:
                    return JSONResponse({"detail": "Use the local Studio address."}, status_code=403)
                if request.method not in ("GET", "HEAD") and not (
                    request.method == "POST" and request.url.path in ("/api/login", "/api/logout")
                ):
                    return JSONResponse({"detail": "This Codex batch is read-only."}, status_code=403)
                return await call_next(request)

            fd = os.open(login, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            try:
                with os.fdopen(fd, "w") as handle:
                    json.dump({"username": ACCOUNT, "password": password}, handle)
                yield app, login
            finally:
                login.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", required=True, type=Path)
    parser.add_argument("--credentials", type=Path)
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    dist = Path(os.getenv("HT_STUDIO_DIST") or os.getenv("HT_STATIC") or WORKSPACE / "ui/dist")
    if not 0 <= args.port <= 65535:
        parser.error("Choose a port from 0 through 65535.")
    try:
        with socket.socket() as listener:
            listener.bind((HOST, args.port))
            origin = f"http://{HOST}:{listener.getsockname()[1]}"
            with review_app(args.batch, dist, origin, args.credentials) as (app, login):
                server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False))
                signal.signal(signal.SIGTERM, signal.default_int_handler)
                listener.listen()
                print(origin, flush=True)
                print(f"Temporary operator login: {login}", file=sys.stderr, flush=True)
                server.run(sockets=[listener])
    except KeyboardInterrupt:
        pass
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
