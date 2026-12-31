"""Serve the local GitHub → Studio → Codex pilot. Dispatch is off unless explicitly enabled."""

import argparse
import fcntl
import json
import os
import secrets
import shutil
import signal
import socket
import stat
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

import uvicorn
from cryptography.fernet import Fernet
from fastapi.responses import JSONResponse

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE))
from hybridteam_workspace import app as studio
from lab.pilot_project import ACCOUNT, NAMESPACE, PilotProject

HOST = "127.0.0.6"


def admin_password(folder):
    # The private state directory is separate from both the checkout and the served assets.
    fd = os.open(folder / "admin-password", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError("Use a private admin-password file owned by the operator (0600).")
        value = stream.read(1025)
    if len(value) > 1024 or not value.rstrip(b"\n").strip() or b"\n" in value.rstrip(b"\n"):
        raise ValueError("Expected a single non-empty local password.")
    return value.rstrip(b"\n").decode()


@contextmanager
def application(folder, dist, origin, scope, *, enabled=False, memory=False, transport=None,
                local_admin=False, documents=False, project_runs=False):
    folder, dist = folder.resolve(), dist.resolve()
    if folder.is_relative_to(dist) or folder.is_relative_to(WORKSPACE.parent) or dist.is_relative_to(folder):
        raise ValueError("Choose a private directory outside the source tree and the Studio build.")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if folder.stat().st_mode & 0o077 or folder.stat().st_uid != os.getuid():
        raise ValueError("Use a private directory owned by the operator (0700).")
    if not (dist / "index.html").is_file():
        raise ValueError("Set HT_STUDIO_DIST to a compiled Studio build.")
    with (
        (folder / "operator.lock").open("a") as lock,
        tempfile.TemporaryDirectory(prefix="ht-studio-") as stage,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        static = Path(stage)
        page = (dist / "index.html").read_text()
        if os.getenv("HT_STUDIO_LOCALE") == "pt-BR":
            page = page.replace('<html lang="en">', '<html lang="pt-BR">')
        marker = '<meta name="hybridteam-codex-pilot" content="local">'
        (static / "index.html").write_text(page.replace("</head>", marker + "</head>", 1))
        shutil.copytree(dist / "assets", static / "assets")
        login = folder / "operator.json"
        if local_admin and (urlsplit(origin).hostname != HOST or urlsplit(origin).scheme != "http"):
            raise ValueError("The local admin login requires the loopback Studio.")
        password = admin_password(folder) if local_admin else secrets.token_urlsafe(24)
        pilot = PilotProject(folder, password, scope, enabled=enabled, memory=memory, transport=transport,
                             documents=documents, project_runs=project_runs)
        pilot.local_admin = local_admin
        env = {
            "HT_CLUSTER": "local-codex",
            "HT_NAMESPACE": NAMESPACE,
            "HT_ORIGIN": origin,
            "HT_DATA": str(folder),
            "HT_PROJECT_NAME": "HybridTeam · Local pilot",
            "HT_RANCHER_API": "https://project.invalid",
            "HT_RANCHER_PUBLIC": "https://project.invalid",
            "HT_STATIC": str(static),
            "HT_WORKSPACE_KEY": Fernet.generate_key().decode(),
        }
        previous = {key: os.environ.get(key) for key in env}
        try:
            os.environ.update(env)
            app = studio.create_app(pilot=pilot)
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value

        @app.middleware("http")
        async def local_only(request, call_next):
            if request.headers.get("host") != urlsplit(origin).netloc:
                return JSONResponse({"detail": "Use the local Studio address."}, status_code=403)
            return await call_next(request)

        fd = os.open(login, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "w") as output:
                json.dump({"username": "admin" if local_admin else ACCOUNT, "password": password}, output)
            yield app, login
        finally:
            login.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--scope", required=True, type=Path)
    parser.add_argument("--local-admin", action="store_true",
                        help="Sign in as admin with the private state/admin-password file on loopback only.")
    parser.add_argument("--allow-project-runs", action="store_true",
                        help="Enable separately confirmed check design and Kubernetes execution per project task.")
    parser.add_argument("--documents", action="store_true",
                        help="Enable direct document tasks with a separately confirmed Codex call per task.")
    parser.add_argument(
        "--allow-one-run", action="store_true", help="Permit one Codex turn for this scope in this directory."
    )
    parser.add_argument(
        "--lessons", action="store_true", help="Enable private project memory and reviewed Case draft export."
    )
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if not 0 <= args.port <= 65535:
        parser.error("Use a port in 0..65535.")
    dist = Path(os.getenv("HT_STUDIO_DIST") or WORKSPACE / "ui/dist")
    try:
        # Reuse a closed loopback address on POSIX, never a live listener's port.
        with socket.create_server((HOST, args.port)) as listener:
            origin = f"http://{HOST}:{listener.getsockname()[1]}"
            with application(
                args.state, dist, origin, args.scope, enabled=args.allow_one_run, memory=args.lessons,
                local_admin=args.local_admin, documents=args.documents, project_runs=args.allow_project_runs,
            ) as (app, login):
                server = uvicorn.Server(uvicorn.Config(app, access_log=False, proxy_headers=False))
                signal.signal(signal.SIGTERM, signal.default_int_handler)
                print(origin, flush=True)
                print(f"Temporary local login: {login}", file=sys.stderr, flush=True)
                server.run(sockets=[listener])
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
