"""Start a local Studio or exercise the packaged application on a private port."""

import argparse
import base64
import hashlib
import http.client
import json
import os
import re
import signal
import socket
import subprocess
import sys
import sysconfig
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STATIC = ROOT / "ui/dist"
HOST = "127.0.0.1"
COMMAND = [
    sys.executable,
    "-BS",
    "-m",
    "uvicorn",
    "hybridteam_workspace.app:create_app",
    "--factory",
    "--no-access-log",
    "--no-proxy-headers",
]
PATHS = {"PYTHONPATH": str(ROOT / "vendor"), "HT_STATIC": str(STATIC)}


def get(port, path, expected=200):
    client = http.client.HTTPConnection(HOST, port, timeout=3)
    try:
        client.request("GET", path)
        response = client.getresponse()
        if response.status != expected:
            raise RuntimeError(f"GET {path} returned {response.status}, expected {expected}")
        return response.read()
    finally:
        client.close()


def smoke(server, port, files):
    deadline = time.monotonic() + 15
    while True:
        if server.poll() is not None:
            raise RuntimeError("Studio exited during startup")
        try:
            health = get(port, "/healthz")
            break
        except ConnectionRefusedError:
            if time.monotonic() >= deadline:
                raise RuntimeError("Studio did not start within 15 seconds")
            time.sleep(0.05)
    if json.loads(health) != {"ready": True}:
        raise RuntimeError("Unexpected Studio health response")
    page = get(port, "/")
    if hashlib.sha256(page).hexdigest() != files["/index.html"] or b'id="app"' not in page:
        raise RuntimeError("Studio did not serve its packaged index")
    linked = set(re.findall(r'(?:src|href)="(/assets/[^"]+)"', page.decode()))
    assets = set(files) - {"/index.html"}
    if not linked <= assets or not {".js", ".css"} <= {Path(path).suffix for path in linked}:
        raise RuntimeError("Studio index does not reference the bundled JavaScript and CSS")
    for path in sorted(assets):
        data = get(port, path)
        if not data or hashlib.sha256(data).hexdigest() != files[path]:
            raise RuntimeError(f"Unexpected content for {path}")
    for path in ("/api/session", "/api/tasks", "/api/catalog"):
        get(port, path, 401)
    print(
        f"Studio smoke passed: /healthz, /, {len(assets)} assets, anonymous session/tasks/catalog denied (401)",
        flush=True,
    )


def stop(signum, _frame):
    sys.exit(128 + signum)


def isolated(keep_running, files):
    # An empty database cannot contain timers. Never inherit a real project or its credentials.
    with tempfile.TemporaryDirectory() as folder, socket.socket() as listener:
        listener.bind((HOST, 0))
        port = listener.getsockname()[1]
        sources = Path(folder) / "sources.json"
        sources.write_text('{"sites":[]}')
        env = {
            **PATHS,
            "HT_CLUSTER": "preview",
            "HT_NAMESPACE": "preview",
            "HT_DATA": folder,
            "HT_SOURCES": str(sources),
            "HT_WORKSPACE_KEY": base64.urlsafe_b64encode(os.urandom(32)).decode(),
            # A browser on the local preview origin cannot submit a sign-in.
            "HT_ORIGIN": "https://preview.invalid",
            "HT_RANCHER_API": "https://127.0.0.1:1",
        }
        fd = listener.fileno()
        signal.signal(signal.SIGTERM, stop)
        server = subprocess.Popen([*COMMAND, "--fd", str(fd)], env=env, pass_fds=(fd,), cwd=ROOT)
        listener.close()
        try:
            smoke(server, port, files)
            if keep_running:
                print(f"Anonymous Studio preview at http://{HOST}:{port}/  (Ctrl+C to stop)", flush=True)
                sys.exit(server.wait())
        except KeyboardInterrupt:
            if not keep_running:
                raise
        finally:
            if server.poll() is None:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()


def main():
    parser = argparse.ArgumentParser(prog="studio", description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("smoke", help="Run isolated HTTP checks and exit")
    commands.add_parser("preview", help="Leave the isolated sign-in page open on loopback")
    serve = commands.add_parser("serve", help="Run a configured Studio using the operator's HT_* settings")
    serve.add_argument("--port", type=int, default=18472)
    args = parser.parse_args()
    studio = json.loads((ROOT / "COMPATIBILITY.json").read_text())["studio"]
    target = studio["runtime"]
    if sysconfig.get_config_var("SOABI") != target["abi"] or sysconfig.get_platform() != target["platform"]:
        parser.error(f"This package requires {target['python']} for {target['platform']} ({target['abi']})")
    if args.mode == "serve":
        command = [*COMMAND, "--host", HOST, "--port", str(args.port), "--workers", "1"]
        os.execve(sys.executable, command, {**os.environ, **PATHS})
    isolated(args.mode == "preview", studio["staticSHA256"])


if __name__ == "__main__":
    main()
