"""Replay the fixture through the active Agent Server using the stored report profile."""

from pathlib import Path
from time import monotonic, sleep

import requests

ROOT = Path.home() / ".openhands/agent-canvas"
REPORT = Path("/projects/ci-inspection/report.txt")
API = "http://127.0.0.1:8000/api"


def main():
    client = requests.Session()
    client.headers["X-Session-API-Key"] = (ROOT / "api-key.txt").read_text().strip()

    def get(path, **params):
        response = client.get(API + path, params=params, timeout=15)
        response.raise_for_status()
        return response.json()

    profile = get("/agent-profiles/hybridteam-report")["profile"]
    response = client.post(API + "/conversations", json={
        "workspace": {"working_dir": str(REPORT.parent)},
        "agent_profile_id": profile["id"],
        "max_iterations": 6,
        "autotitle": False,
        "initial_message": {"role": "user", "run": True, "content": [{
            "type": "text",
            "text": f"Use the file_editor tool to view {REPORT}. Report the exact marker from the result.",
        }]},
    }, timeout=30)
    response.raise_for_status()
    conversation = response.json()["id"]
    print(f"Conversation {conversation}", flush=True)
    route = f"/conversations/{conversation}"
    deadline = monotonic() + 240
    while monotonic() < deadline:
        status = get(route)["execution_status"]
        if status in {"finished", "error", "stuck", "paused"}:
            break
        sleep(2)
    else:
        raise SystemExit("The session is still in progress after four minutes")

    marker = dict(line.split("=", 1) for line in REPORT.read_text().splitlines())["marker"]
    events = get(route + "/events/search", limit=100)["items"]
    reads = {e["tool_call_id"] for e in events if e["kind"] == "ActionEvent"
             and e["tool_name"] == "file_editor" and e["action"].get("command") == "view"
             and e["action"].get("path") == str(REPORT)}
    observed = any(e["kind"] == "ObservationEvent" and e["tool_call_id"] in reads
                   and not e["observation"].get("is_error") and marker in str(e["observation"]["content"])
                   for e in events)
    replies = [e["llm_message"] for e in events if e["kind"] == "MessageEvent"
               and e["llm_message"]["role"] == "assistant"]
    confirmed = bool(replies and marker in str(replies[-1]["content"]))
    print(f"State={status} file_read={observed} final_marker={confirmed}")
    if status != "finished" or not (observed and confirmed):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
