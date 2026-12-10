"""Prometheus text snapshots of execution receipts visible in one project."""

import json
import sys
from collections import Counter


def token_samples(run):
    if not isinstance(run, dict):
        return []
    usage = run.get("usage")
    if not isinstance(usage, dict):
        return []
    result = []
    for key, direction in (("inputTokens", "input"), ("outputTokens", "output")):
        count = usage.get(key)
        if type(count) is int and count >= 0:
            result.append((direction, count))
    return result


def label_value(value):
    if not isinstance(value, str) or not value:
        return "unknown"
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def receipt_metrics(tasks):
    tokens = Counter()
    calls = Counter()
    coverage = dict.fromkeys(("complete", "partial", "unreported"), 0)
    for task in tasks:
        run = (task.get("status") or {}).get("run")
        if not isinstance(run, dict) or not run:
            continue
        samples = token_samples(run)
        level = {0: "unreported", 1: "partial", 2: "complete"}[len(samples)]
        coverage[level] += 1
        for direction, count in samples:
            key = (label_value(run.get("modelProvider")), label_value(run.get("model")), direction)
            tokens[key] += count
        for call in run.get("toolCalls") or []:
            if isinstance(call, dict):
                calls[label_value(call.get("name"))] += 1

    lines = [
        "# HELP hybridteam_run_receipts Retained executor receipts by token reporting coverage.",
        "# TYPE hybridteam_run_receipts gauge",
    ]
    for level, count in coverage.items():
        lines.append(f'hybridteam_run_receipts{{usage="{level}"}} {count}')
    lines.extend(
        (
            "# HELP hybridteam_recorded_model_tokens Reported executor tokens in retained project receipts.",
            "# TYPE hybridteam_recorded_model_tokens gauge",
        )
    )
    for (provider, model, direction), count in sorted(tokens.items()):
        lines.append(
            f'hybridteam_recorded_model_tokens{{provider="{provider}",model="{model}",direction="{direction}"}} {count}'
        )
    lines.extend(
        (
            "# HELP hybridteam_observed_tool_calls Recorded tool call events in retained executor receipts.",
            "# TYPE hybridteam_observed_tool_calls gauge",
        )
    )
    for tool, count in sorted(calls.items()):
        lines.append(f'hybridteam_observed_tool_calls{{tool="{tool}"}} {count}')
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    try:
        listing = json.load(sys.stdin)
    except json.JSONDecodeError:
        sys.exit("Expected JSON from kubectl get engineeringtasks.hybridteam.local -o json.")
    if (
        not isinstance(listing, dict)
        or not isinstance(listing.get("items"), list)
        or (listing.get("metadata") or {}).get("continue")
    ):
        sys.exit("Provide one complete Kubernetes EngineeringTask list as JSON.")
    tasks = listing["items"]
    if any(
        task.get("kind") != "EngineeringTask"
        or not task.get("apiVersion", "").startswith("hybridteam.local/")
        for task in tasks
    ):
        sys.exit("The list contains a resource outside the HybridTeam EngineeringTask API.")
    if len({task["metadata"]["namespace"] for task in tasks}) > 1:
        sys.exit("Select one project namespace per snapshot.")
    sys.stdout.write(receipt_metrics(tasks))
