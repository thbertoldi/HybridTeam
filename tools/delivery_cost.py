"""Reconcile one offline delivery cohort. Amounts are integer millionths of one currency."""

import argparse
import json
import re
import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from workspace.hybridteam_workspace.metrics import usage_receipts

COST_STAGES = ("selection", "inference", "tools", "verification", "operations", "lab")
HUMAN_STAGES = ("specification", "clarification", "intervention", "review", "correction", "curation")
TOKENS = ("inputTokens", "cachedInputTokens", "outputTokens")
PHASES = ("Succeeded", "Failed", "Blocked", "Cancelled", "TimedOut")


def _fields(row, allowed, name):
    if not isinstance(row, dict) or row.keys() - set(allowed):
        raise ValueError(f"Expected {name} with only these fields: {', '.join(allowed)}")


def _label(value, name, seen=None):
    if not isinstance(value, str) or not re.fullmatch(r"[\w][\w.:/+\-]*", value) or "://" in value:
        raise ValueError(f"Expected an identifier for {name}")
    if seen is not None:
        if value in seen:
            raise ValueError(f"Duplicate {name}: {value}")
        seen.add(value)
    return value


def _count(value, name):
    if value is not None and (type(value) is not int or value < 0):
        raise ValueError(f"Expected a nonnegative integer or null for {name}")
    return value


def _measures(row, fields, name):
    _fields(row, fields, name)
    return {key: _count(row.get(key), key) for key in fields}


def _rounded(numerator, divisor):
    """Round half up once per charge, without floating-point money."""
    return (numerator + divisor // 2) // divisor


def _inference(usage, rates):
    inputs, cached, outputs = (usage[key] for key in TOKENS)
    regular, discounted, generated = (rates[key] for key in TOKENS)
    if None in (inputs, outputs, regular, generated):
        return None
    cost = inputs * regular + outputs * generated
    if cached != 0 and regular != discounted:
        if cached is None or discounted is None:
            return None
        cost += cached * (discounted - regular)
    return _rounded(cost, 1_000_000)


def _charge(stage, line, usage, bills):
    if line is None or (type(line) is int and line == 0):
        return line
    keys = ["observedMicros", "estimatedMicros"]
    if stage == "inference":
        keys.append("perMillionMicros")
    _fields(line, ["source", *keys], stage)
    choices = [key for key in keys if key in line]
    if len(choices) != 1:
        raise ValueError(f"Choose one cost basis for {stage}")
    key = choices[0]
    source = _label(
        line.get("source"),
        "bill line" if key == "observedMicros" else "estimate source",
        bills if key == "observedMicros" else None,
    )
    if key == "perMillionMicros":
        rates = _measures(line[key], TOKENS, key)
        return {"source": source, key: rates, "estimatedMicros": _inference(usage, rates)}
    return {"source": source, key: _count(line[key], key)}


def _sum(values, *, partial=False):
    known = [n for n in values if n is not None]
    if not known or (not partial and len(known) != len(values)):
        return None
    return sum(known)


def _attempt(row, rate, ids, bills):
    _fields(
        row,
        (
            "id",
            "phase",
            "agent",
            "provider",
            "model",
            "durationMs",
            "toolCalls",
            "usage",
            "costs",
            "activeSeconds",
            "waitSeconds",
        ),
        "attempt",
    )
    attempt_id = _label(row.get("id"), "attempt id", ids)
    if row.get("phase") not in PHASES:
        raise ValueError(f"Expected a terminal phase for {attempt_id}")
    usage = _measures(row.get("usage", {}), TOKENS, "usage")
    cached = usage["cachedInputTokens"]
    if cached is not None and (usage["inputTokens"] is None or cached > usage["inputTokens"]):
        raise ValueError("Cached input is part of the reported input")
    activity = _measures(row.get("activeSeconds", {}), HUMAN_STAGES, "activeSeconds")
    seconds = _sum(list(activity.values()))
    labor = None
    if seconds == 0:
        labor = 0
    elif seconds is not None and rate is not None:
        labor = {"estimatedMicros": _rounded(seconds * rate, 3600), "source": "humanMicrosPerHour"}

    lines = row.get("costs", {})
    _fields(lines, COST_STAGES, "costs")
    costs = {s: _charge(s, lines.get(s), usage, bills) for s in COST_STAGES}
    costs["human"] = labor
    amounts = {
        s: line.get("observedMicros", line.get("estimatedMicros")) if isinstance(line, dict) else line
        for s, line in costs.items()
    }
    entries = [c for c in costs.values() if isinstance(c, dict)]
    observed = _sum([c.get("observedMicros") for c in entries], partial=True)
    estimated = _sum([c.get("estimatedMicros") for c in entries], partial=True)
    return {
        "id": attempt_id,
        "phase": row["phase"],
        **{k: _label(row[k], k) for k in ("agent", "provider", "model") if k in row},
        "durationMs": _count(row.get("durationMs"), "durationMs"),
        "toolCalls": _count(row.get("toolCalls"), "toolCalls"),
        "usage": usage,
        "activeByStage": activity,
        "activeSeconds": seconds,
        "knownActiveSeconds": _sum(list(activity.values()), partial=True),
        "waitSeconds": _count(row.get("waitSeconds"), "waitSeconds"),
        "costs": costs,
        "missingCosts": [s for s, value in amounts.items() if value is None],
        "observedMicros": observed,
        "estimatedMicros": estimated,
        "totalMicros": _sum(list(amounts.values())),
    }


def _summary(tasks):
    attempts = [a for t in tasks for a in t["attempts"]]
    accepted = sum(t["evaluation"] == "accepted" for t in tasks)
    unjudged = [t for t in tasks if t["evaluation"] is None]
    pending = sum(t["attempts"][-1]["phase"] == "Succeeded" for t in unjudged)
    total = _sum([a["totalMicros"] for a in attempts])
    seconds = _sum([a["activeSeconds"] for a in attempts])
    return {
        "tasks": len(tasks),
        "attempts": len(attempts),
        "failedAttempts": sum(a["phase"] in ("Failed", "TimedOut") for a in attempts),
        "accepted": accepted,
        "needsWork": len(tasks) - accepted - len(unjudged),
        "pending": pending,
        "noDelivery": len(unjudged) - pending,
        "usage": {k: _sum([a["usage"][k] for a in attempts]) for k in TOKENS},
        "toolCalls": _sum([a["toolCalls"] for a in attempts]),
        "unpricedAttempts": sum(a["totalMicros"] is None for a in attempts),
        "observedMicros": _sum([a["observedMicros"] for a in attempts], partial=True),
        "estimatedMicros": _sum([a["estimatedMicros"] for a in attempts], partial=True),
        "totalMicros": total,
        "costPerAcceptedMicros": _rounded(total, accepted) if total is not None and accepted else None,
        "activeByStage": {k: _sum([a["activeByStage"][k] for a in attempts]) for k in HUMAN_STAGES},
        "activeSeconds": seconds,
        "knownActiveSeconds": _sum([a["knownActiveSeconds"] for a in attempts], partial=True),
        "waitSeconds": _sum([a["waitSeconds"] for a in attempts]),
        "knownWaitSeconds": _sum([a["waitSeconds"] for a in attempts], partial=True),
        "acceptedPerHumanHour": accepted * 3600 / seconds if seconds else None,
    }


def summarize(batch):
    """Count each delivery once and include every attempt in its cost and attention."""
    _fields(batch, ("currency", "humanMicrosPerHour", "tasks"), "batch")
    currency = batch.get("currency")
    if not isinstance(currency, str) or not re.fullmatch("[A-Z]{3}", currency):
        raise ValueError("Use a single three-letter currency code")
    rate = _count(batch.get("humanMicrosPerHour"), "humanMicrosPerHour")
    if not isinstance(batch.get("tasks"), list) or not batch["tasks"]:
        raise ValueError("Supply a nonempty task list")
    task_ids, attempt_ids, bills = set(), set(), set()
    tasks, families = [], {}
    for row in batch["tasks"]:
        _fields(row, ("task", "family", "evaluation", "attempts"), "task")
        name = _label(row.get("task"), "task id", task_ids)
        family = _label(row.get("family"), "family")
        if not isinstance(row.get("attempts"), list) or not row["attempts"]:
            raise ValueError(f"Missing attempts for {name}")
        attempts = [_attempt(a, rate, attempt_ids, bills) for a in row["attempts"]]
        verdict = row.get("evaluation")
        if verdict not in (None, "accepted", "needs-work"):
            raise ValueError(f"Invalid evaluation for {name}")
        if verdict and attempts[-1]["phase"] != "Succeeded":
            raise ValueError(f"An evaluation requires a final delivery for {name}")
        task = {"task": name, "family": family, "evaluation": verdict, "attempts": attempts}
        task["summary"] = _summary([task])
        tasks.append(task)
        families.setdefault(family, []).append(task)
    return {
        "currency": currency,
        "humanMicrosPerHour": rate,
        "summary": _summary(tasks),
        "byFamily": {k: _summary(v) for k, v in families.items()},
        "tasks": tasks,
    }


def from_task(record, family, *, task_id=None, attempt_id=None):
    """Project one terminal EngineeringTask execution into a fillable task entry."""
    status = record.get("status") if isinstance(record, dict) else None
    if not isinstance(status, dict) or status.get("phase") not in PHASES:
        raise ValueError("Expected a terminal EngineeringTask")
    run = status.get("run")
    # A controller restart can leave a failed execution ID with no worker receipt.
    if not run and status["phase"] == "Failed" and status.get("executionId"):
        run = {"executionId": status["executionId"]}
        record = {**record, "status": {**status, "run": run}}
    receipts = usage_receipts([record])
    if not receipts:
        raise ValueError("Expected an EngineeringTask with a retained run")
    receipt = receipts[0]
    name = receipt["task"] if receipt["task"] != "unknown" else task_id
    execution = run.get("executionId") or status.get("executionId") or attempt_id
    if (task_id and name != task_id) or any(
        value is not None and value != execution
        for value in (attempt_id, run.get("executionId"), status.get("executionId"))
    ):
        raise ValueError("Conflicting task or execution ids")
    calls = run.get("toolCalls")
    return {
        "task": _label(name, "task id"),
        "family": _label(family, "family"),
        "evaluation": receipt["evaluation"],
        "attempts": [
            {
                "id": _label(execution, "attempt id"),
                **{k: receipt[k] for k in ("agent", "provider", "model", "durationMs", "phase")},
                "toolCalls": len(calls) if isinstance(calls, list) else None,
                "usage": {k: receipt.get(k) for k in TOKENS},
                "costs": dict.fromkeys(COST_STAGES),
                "activeSeconds": dict.fromkeys(HUMAN_STAGES),
                "waitSeconds": None,
            }
        ],
    }


def _unique_keys(items):
    row = dict(items)
    if len(row) != len(items):
        raise ValueError("Duplicate JSON fields in receipt")
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", default="-", help="JSON file or - for standard input")
    parser.add_argument(
        "--from-task", action="store_true", help="Emit a fillable batch for one EngineeringTask"
    )
    for flag in ("family", "currency", "task-id", "attempt-id"):
        parser.add_argument("--" + flag, help="For --from-task")
    args = parser.parse_args()
    if not args.from_task and any((args.currency, args.family, args.task_id, args.attempt_id)):
        parser.error("Import options require --from-task")
    try:
        raw = sys.stdin.read() if args.file == "-" else Path(args.file).read_text(encoding="utf-8")
        data = json.loads(raw, object_pairs_hook=_unique_keys)
        if args.from_task:
            task = from_task(data, args.family, task_id=args.task_id, attempt_id=args.attempt_id)
            data = {"currency": args.currency, "humanMicrosPerHour": None, "tasks": [task]}
        report = summarize(data)
        print(json.dumps(data if args.from_task else report, indent=2, allow_nan=False))
    except (ValueError, OSError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
