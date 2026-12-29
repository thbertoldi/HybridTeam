"""Freeze a fixed-profile validation trial before opening the test partition."""

import argparse
import hashlib
import json
import os
import subprocess
from datetime import date
from fractions import Fraction
from pathlib import Path

import yaml

if __package__:
    from .delivery_cost import _unique_keys, summarize
else:
    from delivery_cost import _unique_keys, summarize

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = Path(__file__).with_suffix(".yaml")
FIELDS = {"id", "lineage", "date", "split", "family", "condition", "outcome", "context", "acceptance", "materials"}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def catalog():
    rendered = subprocess.check_output(
        ["helm", "template", "profiles", str(ROOT / "charts/hybridteam-catalog"), "--kube-version=1.32.0",
         "--set", "workflow.enabled=true", "--show-only", "templates/project-components.yaml"],
        env={**os.environ, "KUBECONFIG": os.devnull, "HELM_NO_PLUGINS": "1"})
    return {item["metadata"]["name"]: item["spec"] for item in yaml.safe_load_all(rendered) if item}


def fixed_profiles(study, entries):
    profiles = {}
    skills = study["skills"]
    needs = {family["capability"] for family in study["families"].values()}
    if not skills or len(skills) != len(set(skills)) or len(set(study["profiles"])) < 2:
        raise ValueError("Provide a fixed skill set and at least two distinct executors.")
    for name in study["profiles"]:
        profile = entries[name]
        pins = profile["componentVersions"]
        stack = [n for n in profile["components"] if entries[n]["category"] != "Skill"]
        if (profile["category"] != "Agent" or not profile["enabled"] or not profile["settings"].get("briefTemplate")
                or not needs.issubset(profile["capabilities"]) or not set(skills).issubset(profile["components"])
                or sorted(entries[n]["category"] for n in stack) != ["Harness", "Model", "Runtime"]
                or any(entries[n]["category"] != "Skill" for n in skills)
                or not needs.issubset(c for n in skills for c in entries[n]["capabilities"])
                or any(not entries[n]["enabled"] or pins[n] != entries[n]["version"] for n in stack + skills)):
            raise ValueError(f"Incomplete or incompatible fixed profile {name}.")
        profiles[name] = digest({n: entries[n] for n in [name, *stack, *skills]})
    if len(profiles) != len(study["profiles"]):
        raise ValueError("Duplicate profile.")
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
            brief = {k: task[k] for k in ("outcome", "context", "acceptance")}
            brief["constraints"] = "Return a proposal in the task using only the supplied material."
            validation.append({"task": key, "family": task["family"], "brief": brief, "materials": task["materials"]})
    if any(group != set(families) for group in covered.values()):
        raise ValueError("Both partitions must cover every family.")
    if set(t["condition"] for t in study["tasks"]) != {"applicable", "exception", "no-reuse"}:
        raise ValueError("Include applicable, exception and no-reuse controls.")
    profiles = fixed_profiles(study, entries)
    return {"trial": digest([study, profiles]), "profiles": profiles, "requiredSkills": study["skills"],
            "repeats": study["repeats"], "validation": validation}


def compare(study, plan, rows):
    """Choose by cost per accepted delivery only after every quality gate passes."""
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
            for charge in attempt.get("costs", {}).values():
                if isinstance(charge, dict) and "observedMicros" in charge:
                    if charge["source"] in seen_bills:
                        raise ValueError("An observed charge cannot be counted twice.")
                    seen_bills.add(charge["source"])
        groups[profile].append(row)
    if expected:
        raise ValueError(f"Missing {len(expected)} validation results. Record failures and pending tasks.")
    results, eligible = {}, []
    complete = True
    for profile, records in groups.items():
        batch = {k: study[k] for k in ("currency", "humanMicrosPerHour")}
        report = summarize({**batch, "tasks": [r["receipt"] for r in records]})["summary"]
        failures = []
        if report["pending"] or report["totalMicros"] is None:
            complete = False
            failures.append("unresolved review or cost")
        if any(r["critical"] or (r["receipt"]["evaluation"] == "accepted" and not r["checksPassed"]) for r in records):
            failures.append("critical failure or acceptance without required evidence")
        for family, rule in study["families"].items():
            cases = [r["receipt"] for r in records if r["receipt"]["family"] == family]
            if sum(t["evaluation"] == "accepted" for t in cases) * 100 < len(cases) * rule["minAcceptedPercent"]:
                failures.append(f"{family} below quality floor")
        results[profile] = {"summary": report, "blocked": failures}
        if not failures:
            eligible.append((Fraction(report["totalMicros"], report["accepted"]), profile))
    return {"trial": plan["trial"], "profiles": results, "selected": min(eligible)[1] if complete and eligible else None}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--study", type=Path, default=DEFAULT)
    parser.add_argument("--results", type=Path, help="JSON array of validation results")
    args = parser.parse_args()
    try:
        study = yaml.safe_load(args.study.read_text())
        plan = freeze(study, catalog())
        if args.results:
            result = compare(study, plan, json.loads(args.results.read_text(), object_pairs_hook=_unique_keys))
        else:
            result = plan
    except (OSError, KeyError, ValueError, TypeError, yaml.YAMLError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
