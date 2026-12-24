"""Run two synthetic OTLP/HTTP samples against a trusted local Collector binary."""

import argparse
import hashlib
import http.client
import json
import os
import socket
import subprocess
import tempfile
import time
from pathlib import Path


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def sample(binary, folder, remove):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    config = folder / "test.yaml"
    env = {"HOME": str(folder), "PATH": "/usr/bin:/bin"}
    config.write_text(f"""receivers:
  otlp/fixture:
    protocols:
      http:
        endpoint: 127.0.0.1:{port}
processors:
  attributes/sanitize:
    actions:
      - key: fixture.restricted
        action: delete
exporters:
  debug:
    verbosity: detailed
service:
  telemetry:
    metrics:
      level: none
  pipelines:
    traces:
      receivers: [otlp/fixture]
      processors: {("[attributes/sanitize]" if remove else "[]")}
      exporters: [debug]
""")
    label = "after" if remove else "before"
    command = [str(binary), "--config=" + str(config)]
    subprocess.run(
        [command[0], "validate", command[1]],
        check=True,
        cwd=folder,
        env=env,
        capture_output=True,
        timeout=10,
    )
    now = time.time_ns()
    trace_id = os.urandom(16).hex()
    marker = "ht-fixture-" + os.urandom(8).hex()
    span = {
        "name": "skill-rehearsal",
        "traceId": trace_id,
        "spanId": os.urandom(8).hex(),
        "startTimeUnixNano": str(now - 1000000),
        "endTimeUnixNano": str(now),
        "attributes": [
            {"key": "fixture.keep", "value": {"stringValue": marker}},
            {
                "key": "fixture.restricted",
                "value": {"stringValue": "synthetic-drop-me"},
            },
        ],
    }
    payload = json.dumps({"resourceSpans": [{"scopeSpans": [{"spans": [span]}]}]})
    logs = folder / "debug.log"
    with logs.open("wb") as out:
        proc = subprocess.Popen(
            command,
            cwd=folder,
            env=env,
            stdout=out,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
        try:
            for _ in range(150):
                require(proc.poll() is None, "Collector failed to start")
                if "Everything is ready" in logs.read_text():
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError("Collector did not become ready")
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
            try:
                conn.request(
                    "POST", "/v1/traces", payload, {"Content-Type": "application/json"}
                )
                res = conn.getresponse()
                body = json.loads(res.read())
                require(
                    res.status == 200
                    and not int(body.get("partialSuccess", {}).get("rejectedSpans", 0)),
                    "export rejected",
                )
            finally:
                conn.close()
            for _ in range(50):
                if marker in logs.read_text():
                    break
                time.sleep(0.05)
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
    evidence = logs.read_text()
    require(proc.returncode == 0, "Collector shutdown failed")
    require(
        evidence.count(marker) == 1 and evidence.count(trace_id) == 1,
        "Expected one matching span and one kept attribute",
    )
    require(
        evidence.count("fixture.restricted")
        == evidence.count("synthetic-drop-me")
        == int(not remove),
        "Unexpected attribute count",
    )
    return {
        "variant": label,
        "validateExit": 0,
        "inputSpans": 1,
        "httpStatus": res.status,
        "matchingSpans": evidence.count(trace_id),
        "keptAttribute": evidence.count(marker),
        "restrictedAttribute": evidence.count("fixture.restricted"),
        "shutdownExit": proc.returncode,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "binary",
        type=Path,
        help="Trusted Collector executable with OTLP, attributes and debug",
    )
    target = parser.parse_args().binary.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        version = (
            subprocess.check_output(
                [str(target), "--version"],
                cwd=root,
                env={"HOME": tmp},
                timeout=10,
                stderr=subprocess.STDOUT,
            )
            .decode()
            .strip()
        )
        with target.open("rb") as raw:
            digest = hashlib.file_digest(raw, "sha256").hexdigest()
        print(
            json.dumps(
                {
                    "binary": version,
                    "sha256": digest,
                    "scope": "loopback OTLP/HTTP to debug exporter",
                    "checks": [sample(target, root, False), sample(target, root, True)],
                },
                indent=2,
            )
        )
