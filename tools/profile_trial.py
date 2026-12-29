"""Freeze a fixed-profile validation trial before opening the test partition."""

import argparse
import hashlib
import json
import os
import subprocess
import sys
from datetime import date
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import yaml

if __package__:
    from .delivery_cost import _unique_keys, summarize
else:
    from delivery_cost import _unique_keys, summarize

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = Path(__file__).with_suffix(".yaml")
FIELDS = {"id", "lineage", "date", "split", "family", "condition", "outcome", "context", "acceptance", "materials"}


with patch.object(sys, "path", [str(ROOT / "charts/hybridteam-catalog/files"), *sys.path]), \
        patch.object(sys, "dont_write_bytecode", True):
    from adaptation import engineering_plan
    from planner import digest
    from run_substrate import prompt_for


def catalog():
    rendered = subprocess.check_output(
        ["helm", "template", "profiles", str(ROOT / "charts/hybridteam-catalog"), "--kube-version=1.32.0",
         "--set", "workflow.enabled=true", "--show-only", "templates/project-components.yaml"],
        env={**os.environ, "KUBECONFIG": os.devnull, "HELM_NO_PLUGINS": "1"})
    return {item["metadata"]["name"]: item["spec"] for item in yaml.safe_load_all(rendered) if item}


def _offline_catalog(entries):
    return {key: {"spec": spec, "metadata": {"name": key, "namespace": "profile-trial", "uid": key, "generation": 1}}
            for key, spec in entries.items()}


def _task_input(task):
    brief = {k: task[k] for k in ("outcome", "context", "acceptance")}
    brief["constraints"] = "Return a proposal in the task using only the supplied material."
    return {"task": task["id"], "family": task["family"], "brief": brief, "materials": task["materials"]}


def _plan(study, offline, name, task, *, fixed):
    inputs = {"source": "brief", "materials": task["materials"], "preferredAgent": name}
    if fixed:
        inputs["requiredSkills"] = study["skills"]
    spec = {"brief": task["brief"], "requirements": inputs}
    fit = {"capabilities": [study["families"][task["family"]]["capability"]]}
    plan = engineering_plan(spec, fit, offline, None, "disabled")
    chosen = sorted(c["name"] for c in plan["components"] if c["category"] == "Skill")
    if not plan["ready"] or plan["agent"] != name or (fixed and chosen != sorted(study["skills"])):
        reason = " ".join(plan["gaps"]) or "The selected executor or skill set differs from the study."
        raise ValueError(f"Cannot freeze {name} for {task['task']}. {reason}")
    return spec, plan


def fixed_profiles(study, entries, validation):
    """Plan every validation input locally. Rendered specs have no live identity or binding evidence."""
    profiles = {}
    skills = study["skills"]
    if not skills or len(skills) != len(set(skills)) or len(set(study["profiles"])) < 2:
        raise ValueError("Provide a fixed skill set and at least two distinct executors.")
    if len(set(study["profiles"])) != len(study["profiles"]):
        raise ValueError("Duplicate profile.")
    offline = _offline_catalog(entries)
    for name in study["profiles"]:
        profile = entries[name]
        stack = [n for n in profile["components"] if entries[n]["category"] != "Skill"]
        if sorted(entries[n]["category"] for n in stack) != ["Harness", "Model", "Runtime"]:
            raise ValueError(f"Expected a single fixed execution stack on {name}.")
        for task in validation:
            _plan(study, offline, name, task, fixed=True)
        profiles[name] = digest({n: entries[n] for n in [name, *stack, *skills]})
    return profiles


def freeze(study, entries):
    """Expose only validation inputs. Lineage and reuse labels stay with the evaluator."""
    cutoff = date.fromisoformat(study["cutoff"])
    families = study["families"]
    if (study["version"] != "profile-trial-v1" or type(study["repeats"]) is not int
            or not 1 <= study["repeats"] <= 100 or not families):
        raise ValueError("Invalid trial or repeat count.")
    for rule in families.values():
        if (not rule["rubric"].strip() or not rule["verifier"].strip()
                or type(rule["minAcceptedPercent"]) is not int or not 1 <= rule["minAcceptedPercent"] <= 100):
            raise ValueError("Each family needs a rubric, verifier revision and quality floor.")
    ids, lineages, bodies = set(), {}, {}
    covered = {"validation": set(), "test": set()}
    validation = []
    for task in study["tasks"]:
        if set(task) != FIELDS or any(not isinstance(v, str) or not v.strip() or v != v.strip() for v in task.values()):
            raise ValueError("Only complete, unlabelled task inputs are allowed.")
        split = "validation" if date.fromisoformat(task["date"]) < cutoff else "test"
        key = task["id"]
        lineage = task["lineage"].casefold()
        body = digest([" ".join(task[k].casefold().split()) for k in ("outcome", "context", "materials")])
        if (key in ids or split != task["split"] or lineages.setdefault(lineage, split) != split
                or bodies.setdefault(body, split) != split):
            raise ValueError(f"Duplicate ID, time or lineage leak at {key}.")
        ids.add(key)
        if task["condition"] not in ("applicable", "exception", "no-reuse"):
            raise ValueError(f"Missing control label for {key}.")
        covered[split].add(task["family"])
        if split == "validation":
            validation.append(_task_input(task))
    if any(group != set(families) for group in covered.values()):
        raise ValueError("Both partitions must cover every family.")
    if {t["condition"] for t in study["tasks"]} != {"applicable", "exception", "no-reuse"}:
        raise ValueError("Include applicable, exception and no-reuse controls.")
    profiles = fixed_profiles(study, entries, validation)
    return {"trial": digest([study, profiles]), "profiles": profiles, "requiredSkills": study["skills"],
            "repeats": study["repeats"], "validation": validation}


def _paired_changes(reference, candidate, before, after):
    """Compare the same task and repetition, retaining reversals hidden by totals."""
    changes = {name: [] for name in ("lostAcceptance", "gainedAcceptance", "pendingReview",
                                     "newCheckFailures", "newCriticalFailures")}
    for key in sorted(reference):
        left, right = reference[key], candidate[key]
        if left["checksPassed"] and not right["checksPassed"]:
            changes["newCheckFailures"].append(key)
        if not left["critical"] and right["critical"]:
            changes["newCriticalFailures"].append(key)
        pair = [row["receipt"] for row in (left, right)]
        if any(t["evaluation"] is None and t["attempts"][-1]["phase"] == "Succeeded" for t in pair):
            changes["pendingReview"].append(key)
        elif (pair[0]["evaluation"] == "accepted") != (pair[1]["evaluation"] == "accepted"):
            direction = "lostAcceptance" if pair[0]["evaluation"] == "accepted" else "gainedAcceptance"
            changes[direction].append(key)
    for field in ("accepted", "costPerAcceptedMicros", "totalMicros", "activeSeconds"):
        unresolved = changes["pendingReview"] and field in ("accepted", "costPerAcceptedMicros")
        changes[field] = None if unresolved or None in (before[field], after[field]) else after[field] - before[field]
    return changes


def compare(study, plan, rows, *, bindings=None):
    """Choose by cost per accepted delivery only after every quality gate passes."""
    if digest([study, plan["profiles"]]) != plan["trial"]:
        raise ValueError("The study or profile definitions changed after freezing.")
    tasks = {t["task"]: t["family"] for t in plan["validation"]}
    expected = {(p, t, r) for p in plan["profiles"] for t in tasks for r in range(1, plan["repeats"] + 1)}
    groups = {p: [] for p in plan["profiles"]}
    seen_attempts, seen_bills = set(), set()
    for row in rows:
        profile, key, repeat = row["profile"], row["task"], row["repeat"]
        receipt = row["receipt"]
        slot = profile, key, repeat
        if (type(repeat) is not int or slot not in expected or row["trial"] != plan["trial"]
                or row["configuration"] != plan["profiles"][profile] or receipt["task"] != f"{key}/{repeat}"
                or receipt["family"] != tasks[key] or row["verifier"] != study["families"][tasks[key]]["verifier"]
                or type(row["critical"]) is not bool or type(row["checksPassed"]) is not bool):
            raise ValueError("Unexpected, repeated or unpinned validation result.")
        expected.remove(slot)
        for attempt in receipt["attempts"]:
            if attempt["id"] in seen_attempts:
                raise ValueError("An attempt cannot be counted twice.")
            seen_attempts.add(attempt["id"])
            if attempt.get("agent") != profile:
                raise ValueError("Attempt reports a different agent.")
            if bindings is not None and any(attempt.get(k) != v for k, v in bindings[profile].items()):
                raise ValueError("Each validation attempt must report the frozen model and provider.")
            for charge in attempt.get("costs", {}).values():
                if isinstance(charge, dict) and "observedMicros" in charge:
                    if charge["source"] in seen_bills:
                        raise ValueError("An observed charge cannot be counted twice.")
                    seen_bills.add(charge["source"])
        groups[profile].append(row)
    if expected:
        raise ValueError(f"Missing {len(expected)} validation results. Record failures and pending tasks.")
    results, eligible = {}, []
    reference = study["profiles"][0]
    families = {name: {"minAcceptedPercent": rule["minAcceptedPercent"], "profiles": {}, "differences": {}}
                for name, rule in study["families"].items()}
    reference_cases = {}
    complete = True
    for profile in study["profiles"]:
        records = groups[profile]
        batch = {k: study[k] for k in ("currency", "humanMicrosPerHour")}
        delivery = summarize({**batch, "tasks": [r["receipt"] for r in records]})
        report = delivery["summary"]
        failures = []
        if report["pending"] or report["totalMicros"] is None:
            complete = False
            failures.append("unresolved review or cost")
        if any(r["critical"] or (r["receipt"]["evaluation"] == "accepted" and not r["checksPassed"]) for r in records):
            failures.append("critical failure or acceptance without required evidence")
        for family, view in families.items():
            cases = {r["receipt"]["task"]: r for r in records if r["receipt"]["family"] == family}
            attempts = [a for t in delivery["tasks"] if t["family"] == family for a in t["attempts"]]
            stats = delivery["byFamily"][family]
            stats.update(
                critical=sum(r["critical"] for r in cases.values()),
                failedChecks=sum(not r["checksPassed"] for r in cases.values()),
                acceptedWithoutChecks=sum(r["receipt"]["evaluation"] == "accepted" and not r["checksPassed"]
                                          for r in cases.values()),
                missingCostStages=sorted({stage for a in attempts for stage in a["missingCosts"]}),
                missingActiveStages=sorted(k for k, v in stats["activeByStage"].items() if v is None),
            )
            if stats["accepted"] * 100 < stats["tasks"] * view["minAcceptedPercent"]:
                failures.append(f"{family} below quality floor")
            view["profiles"][profile] = stats
            if profile == reference:
                reference_cases[family] = cases
            else:
                view["differences"][profile] = _paired_changes(
                    reference_cases[family], cases, view["profiles"][reference], stats
                )
        results[profile] = {"configuration": plan["profiles"][profile], "summary": report, "blocked": failures}
        if not failures:
            eligible.append((Fraction(report["totalMicros"], report["accepted"]), profile))
    return {"trial": plan["trial"], "partition": "validation", "testEvaluated": False, "promotionEvaluated": False,
            "currency": study["currency"], "referenceProfile": reference, "byFamily": families,
            "profiles": results, "selected": min(eligible)[1] if complete and eligible else None}


def _prompt_measurement(spec, plan):
    """Use the runtime's exact brief prompt, including capability-specific review guidance."""
    prompt, skills = prompt_for(spec, plan, "")
    data = prompt.encode("utf-8")
    return {"skills": [s["name"] for s in skills], "promptBytes": len(data),
            "promptSHA256": hashlib.sha256(data).hexdigest()}


def _pair(study, offline, name, task):
    """Keep the contract and stack fixed. Only remove skills from the frozen set."""
    def stack(plan):
        return [c for c in plan["components"] if c["category"] != "Skill"]

    fixed_spec, fixed = _plan(study, offline, name, task, fixed=True)
    minimal_spec, minimal = _plan(study, offline, name, task, fixed=False)
    if (fixed["deliveryContract"]["family"] != task["family"]
            or fixed["deliveryContract"] != minimal["deliveryContract"]
            or fixed["requiredCapabilities"] != minimal["requiredCapabilities"] or stack(fixed) != stack(minimal)):
        raise ValueError(f"Unmatched contract or execution stack for {task['task']}.")
    left = _prompt_measurement(fixed_spec, fixed)
    right = _prompt_measurement(minimal_spec, minimal)
    if not set(right["skills"]) <= set(left["skills"]):
        raise ValueError(f"Minimal plan for {task['task']} uses skills outside the frozen profile.")
    return {"profile": name, "task": task["task"], "family": task["family"],
            "requiredCapabilities": fixed["requiredCapabilities"], "fixed": left, "minimal": right}


def specialization(study, entries, rows=None):
    """Plan test pairs only after a fixed profile qualifies on validation quality and cost."""
    plan = freeze(study, entries)
    bindings = {}
    for name in plan["profiles"]:
        model = next(entries[n]["settings"] for n in entries[name]["components"] if entries[n]["category"] == "Model")
        bindings[name] = {k: model[k] for k in ("model", "provider")}
    if len({b["model"] for b in bindings.values()}) != 1 or any("unknown" in b.values() for b in bindings.values()):
        raise ValueError("Specialization requires the same model and known providers across fixed profiles.")
    offline = _offline_catalog(entries)
    pairs = [_pair(study, offline, name, task) for name in plan["profiles"] for task in plan["validation"]]
    validation = compare(study, plan, rows, bindings=bindings) if rows is not None else None
    selected = validation["selected"] if validation else None
    if selected:
        pairs = [_pair(study, offline, selected, _task_input(t)) for t in study["tasks"] if t["split"] == "test"]
    return {"trial": plan["trial"], "plannedPartition": "test" if selected else "validation",
            "testEvaluated": False, "repeats": plan["repeats"], "bindings": bindings,
            "validation": validation, "selected": selected, "pairs": pairs}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=DEFAULT)
    parser.add_argument("--results", type=Path, help="JSON array of validation results")
    parser.add_argument("--specialization", action="store_true",
                        help="Plan fixed and minimal prompts on validation, or on test for a qualified fixed profile. "
                             "Requires model and provider on each attempt in --results. No execution.")
    args = parser.parse_args()
    try:
        study = yaml.safe_load(args.study.read_text())
        entries = catalog()
        rows = json.loads(args.results.read_text(), object_pairs_hook=_unique_keys) if args.results else None
        if args.results and not isinstance(rows, list):
            raise ValueError("Expected an array of validation results.")
        if args.specialization:
            result = specialization(study, entries, rows)
        else:
            plan = freeze(study, entries)
            result = compare(study, plan, rows) if rows is not None else plan
    except (OSError, KeyError, ValueError, TypeError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
