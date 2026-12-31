"""Studio and Prometheus views of retained executor receipts in one project."""

import json
import re
import sys
from collections import Counter
from datetime import datetime, timedelta, timezone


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


def cached_input_tokens(run):
    usage = run.get("usage") if isinstance(run, dict) else None
    if not isinstance(usage, dict):
        return None
    inputs = usage.get("inputTokens")
    cached = usage.get("cachedInputTokens")
    if type(inputs) is int and type(cached) is int and 0 <= cached <= inputs:
        return cached
    return None


def label_value(value):
    if not isinstance(value, str) or not value:
        return "unknown"
    return value.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def retained_runs(tasks):
    for task in tasks or ():
        status = task.get("status") if isinstance(task, dict) else None
        run = status.get("run") if isinstance(status, dict) else None
        if isinstance(run, dict) and run:
            yield task, status, run


def tool_names(run):
    calls = run.get("toolCalls")
    if isinstance(calls, list):
        for call in calls:
            if isinstance(call, dict):
                yield call.get("name")


def usage_label(value):
    # Keep identifiers such as model:tag and vendor/model. Reject URLs and free text.
    if isinstance(value, str) and "://" not in value and re.fullmatch(r"[\w][\w.:/+\-]*", value):
        return value
    return "unknown"


def zoned_time(value):
    # fromisoformat alone normalizes invalid offsets such as +00:75.
    if isinstance(value, str) and "T" in value and re.search(r"(?:Z|[+-](?:[01]\d|2[0-3])(?::?[0-5]\d)?)\Z", value):
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is not None:
                return parsed
        except ValueError:
            pass
    return None


def run_readings(task, status):
    started = zoned_time(status.get("startedAt"))
    finished = zoned_time(status.get("finishedAt"))
    duration_ms = None
    if started and finished and finished >= started:
        duration_ms = (finished - started) // timedelta(milliseconds=1)

    # A new evaluation can be pending while the previous status is still visible.
    meta = task.get("metadata")
    generation = meta.get("generation") if isinstance(meta, dict) else None
    observed = status.get("observedGeneration")
    evaluation = status.get("evaluation")
    verdict = evaluation.get("verdict") if isinstance(evaluation, dict) else None
    if (type(generation) is not int or generation <= 0 or type(observed) is not int
            or generation != observed or verdict not in ("accepted", "needs-work")):
        verdict = None
    return finished, duration_ms, verdict


def _kubernetes_usage(run):
    kubernetes = run.get("kubernetes")
    jobs = kubernetes.get("jobs") if isinstance(kubernetes, dict) else None
    if not isinstance(jobs, list) or not jobs:
        return None

    timed_jobs = 0
    job_us = 0
    cleaned_jobs = 0
    for job in jobs:
        if not isinstance(job, dict):
            return None
        if job.get("cleaned") is True:
            cleaned_jobs += 1
        started = zoned_time(job.get("started"))
        finished = zoned_time(job.get("finished"))
        if started and finished and finished >= started:
            timed_jobs += 1
            job_us += (finished - started) // timedelta(microseconds=1)

    return {
        "jobs": len(jobs),
        "timedJobs": timed_jobs,
        "jobUs": job_us if timed_jobs else None,
        "cleanedJobs": cleaned_jobs,
    }


def usage_receipts(tasks):
    """Return only the fields needed for the project usage view, with undated runs last."""
    rows = []
    for task, status, run in retained_runs(tasks):
        meta, plan = task.get("metadata"), status.get("plan")
        samples = dict(token_samples(run))
        calls = Counter(usage_label(name) for name in tool_names(run))
        finished, duration_ms, verdict = run_readings(task, status)
        row = {
            "task": usage_label(meta.get("name") if isinstance(meta, dict) else None),
            "phase": usage_label(status.get("phase")),
            "agent": usage_label(plan.get("agent") if isinstance(plan, dict) else None),
            "provider": usage_label(run.get("modelProvider")),
            "model": usage_label(run.get("model")),
            "inputTokens": samples.get("input"),
            "outputTokens": samples.get("output"),
            "tools": [{"name": name, "count": count} for name, count in sorted(calls.items())],
            "finishedAt": status["finishedAt"] if finished else None,
            "durationMs": duration_ms,
            "evaluation": verdict,
        }
        source = run.get("modelSource")
        if type(source) is str and source == "requested" and row["model"] != "unknown":
            row["modelSource"] = "requested"
        cached = cached_input_tokens(run)
        if cached is not None:
            row["cachedInputTokens"] = cached
        job_summary = _kubernetes_usage(run)
        if job_summary is not None:
            duration_us = job_summary.pop("jobUs")
            job_summary["jobMs"] = duration_us // 1000 if duration_us is not None else None
            attempted = run["kubernetes"].get("modelAttempted")
            if type(attempted) is bool:
                job_summary["modelAttempted"] = attempted
                if not samples:
                    job_summary["usageStatus"] = "unreported" if attempted else "not-attempted"
                elif attempted:
                    job_summary["usageStatus"] = "complete" if len(samples) == 2 else "partial"
            row["kubernetes"] = job_summary
        rows.append((finished or datetime.min.replace(tzinfo=timezone.utc), row))
    rows.sort(key=lambda pair: pair[0], reverse=True)
    return [row for _, row in rows]


def elicitation_usage(tasks):
    """Project only recorded clarification turns, including tasks without a run."""
    rows = []
    for task in tasks or ():
        status = task.get("status") if isinstance(task, dict) else None
        turns = status.get("elicitationTurns") if isinstance(status, dict) else None
        if not isinstance(turns, list):
            continue
        meta = task.get("metadata")
        name = usage_label(meta.get("name") if isinstance(meta, dict) else None)
        for index, turn in enumerate(turns, 1):
            if not isinstance(turn, dict) or not turn:
                continue
            samples = dict(token_samples(turn))
            result = turn.get("result")
            row = {
                "task": name, "turn": index, "result": result if result in ("question", "draft") else None,
                "inputTokens": samples.get("input"), "outputTokens": samples.get("output"),
            }
            cached = cached_input_tokens(turn)
            if cached is not None:
                row["cachedInputTokens"] = cached
            rows.append(row)
    return rows


def receipt_metrics(tasks):
    tokens = Counter()
    delivery_tokens = Counter()
    cached_tokens = Counter()
    calls = Counter()
    coverage = dict.fromkeys(("complete", "partial", "unreported"), 0)
    durations = dict.fromkeys(("known", "unknown"), 0)
    evaluations = dict.fromkeys(("accepted", "needs-work", "unreported"), 0)
    elapsed_ms = 0
    cleanup_counts = dict.fromkeys(("confirmed", "unconfirmed", "pending"), 0)
    timed_jobs = 0
    job_us = 0
    for task, status, run in retained_runs(tasks):
        _, duration_ms, verdict = run_readings(task, status)
        verdict = verdict or "unreported"
        evaluations[verdict] += 1
        durations["unknown" if duration_ms is None else "known"] += 1
        if duration_ms is not None:
            elapsed_ms += duration_ms
        samples = token_samples(run)
        level = {0: "unreported", 1: "partial", 2: "complete"}[len(samples)]
        coverage[level] += 1
        provider = usage_label(run.get("modelProvider"))
        model = usage_label(run.get("model"))
        for direction, count in samples:
            tokens[provider, model, direction] += count
            delivery_tokens[verdict, direction] += count
        cached = cached_input_tokens(run)
        if cached is not None:
            cached_tokens[provider, model] += cached
        for name in tool_names(run):
            calls[label_value(name)] += 1
        kubernetes = _kubernetes_usage(run)
        if kubernetes is not None:
            confirmed = kubernetes["cleanedJobs"]
            pending = 0
            if status.get("phase") == "Running":
                pending = sum("cleaned" not in job for job in run["kubernetes"]["jobs"])
            cleanup_counts["confirmed"] += confirmed
            cleanup_counts["unconfirmed"] += kubernetes["jobs"] - confirmed - pending
            cleanup_counts["pending"] += pending
            if kubernetes["jobUs"] is not None:
                timed_jobs += kubernetes["timedJobs"]
                job_us += kubernetes["jobUs"]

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
    if cached_tokens:
        lines.extend(
            (
                "# HELP hybridteam_recorded_cached_input_tokens Cached tokens included in reported input tokens.",
                "# TYPE hybridteam_recorded_cached_input_tokens gauge",
            )
        )
        for (provider, model), count in sorted(cached_tokens.items()):
            lines.append(
                f'hybridteam_recorded_cached_input_tokens{{provider="{provider}",model="{model}"}} {count}'
            )
    lines.extend(
        (
            "# HELP hybridteam_observed_tool_calls Recorded tool call events in retained executor receipts.",
            "# TYPE hybridteam_observed_tool_calls gauge",
        )
    )
    for tool, count in sorted(calls.items()):
        lines.append(f'hybridteam_observed_tool_calls{{tool="{tool}"}} {count}')
    lines.extend((
        "# HELP hybridteam_recorded_run_duration_seconds Sum of known elapsed times in retained executor receipts.",
        "# TYPE hybridteam_recorded_run_duration_seconds gauge",
    ))
    if durations["known"]:
        seconds, milliseconds = divmod(elapsed_ms, 1000)
        lines.append(f"hybridteam_recorded_run_duration_seconds {seconds}.{milliseconds:03d}")
    lines.extend((
        "# HELP hybridteam_run_duration_receipts Retained executor receipts by elapsed time coverage.",
        "# TYPE hybridteam_run_duration_receipts gauge",
    ))
    for duration, count in durations.items():
        lines.append(f'hybridteam_run_duration_receipts{{duration="{duration}"}} {count}')
    lines.extend((
        "# HELP hybridteam_delivery_evaluations Retained executor receipts by current delivery evaluation.",
        "# TYPE hybridteam_delivery_evaluations gauge",
    ))
    for verdict, count in evaluations.items():
        lines.append(f'hybridteam_delivery_evaluations{{verdict="{verdict}"}} {count}')
    lines.extend((
        "# HELP hybridteam_delivery_tokens Reported executor tokens by current delivery verdict and direction.",
        "# TYPE hybridteam_delivery_tokens gauge",
    ))
    for (verdict, direction), count in sorted(delivery_tokens.items()):
        lines.append(f'hybridteam_delivery_tokens{{verdict="{verdict}",direction="{direction}"}} {count}')
    if any(cleanup_counts.values()):
        lines.extend((
            "# HELP hybridteam_kubernetes_jobs Kubernetes Jobs by cleanup status in retained receipts.",
            "# TYPE hybridteam_kubernetes_jobs gauge",
        ))
        for cleanup, count in cleanup_counts.items():
            lines.append(f'hybridteam_kubernetes_jobs{{cleanup="{cleanup}"}} {count}')
        if timed_jobs:
            seconds, micros = divmod(job_us, 1_000_000)
            fraction = f"{micros:06d}" if micros % 1000 else f"{micros // 1000:03d}"
            lines.extend((
                "# HELP hybridteam_kubernetes_job_seconds Sum of known Kubernetes Job durations in seconds.",
                "# TYPE hybridteam_kubernetes_job_seconds gauge",
                f"hybridteam_kubernetes_job_seconds {seconds}.{fraction}",
            ))
        lines.extend((
            "# HELP hybridteam_kubernetes_jobs_timed Kubernetes Jobs with known durations in retained receipts.",
            "# TYPE hybridteam_kubernetes_jobs_timed gauge",
            f"hybridteam_kubernetes_jobs_timed {timed_jobs}",
        ))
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
