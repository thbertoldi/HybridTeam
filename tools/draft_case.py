"""Create one unsigned Case from a trusted local export of an accepted engineering task."""

import argparse
import hashlib
import json
import re
import sys

API = "hybridteam.local/v1alpha1"
LABEL = r"[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?"
VERSION = r"[A-Za-z0-9][A-Za-z0-9._+-]{0,63}"
SENSITIVE = re.compile(
    r"://|@|-----BEGIN|\b(?:bearer|password|passwd|authorization|credentials?|secret|api[ _-]?key)\b"
    r"|\btoken\s*[:=]|\b(?:gh[pousr]_|sk-|AKIA|xox[baprs]-)|[A-Za-z0-9_]{40}", re.IGNORECASE)


class InvalidDraft(ValueError):
    """Only fixed diagnostic messages may leave the process."""


def require(condition, message):
    if not condition:
        raise InvalidDraft(message)


def filled(text):
    return isinstance(text, str) and bool(text.strip())


def public(text, pattern):
    require(filled(text) and text.isprintable() and text == text.strip()
            and re.fullmatch(pattern, text) and not SENSITIVE.search(text),
            "Invalid or sensitive public field. Check names, revisions and curator text.")
    return text


def generation(value):
    return type(value) is int and 0 < value < 2**63


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def verify_run(meta, spec, status):
    require(not meta.get("deletionTimestamp") and generation(meta["generation"])
            and generation(status["observedGeneration"]) and status["observedGeneration"] == meta["generation"],
            "The task must have current status and be active.")
    owner, assessment, recorded = spec["requestedBy"], spec["evaluation"], status["evaluation"]
    require(filled(owner) and not owner.strip().startswith("system:") and recorded["by"] == owner
            and filled(recorded["at"]) and assessment["verdict"] == recorded["verdict"] == "accepted"
            and filled(assessment["comment"]) and assessment["comment"] == recorded["comment"],
            "A matching recorded acceptance by the task owner is required.")
    run, plan = status["run"], status["plan"]
    require(spec["action"] == "run" and status["phase"] == "Succeeded" and status["classification"] == "engineering"
            and plan["ready"] is True and plan["source"] == spec["requirements"]["source"] == "brief"
            and not plan["gaps"] and not plan["destinationAccess"] and plan["adaptation"]["memory"] == "enabled",
            "A successful engineering run with organizational memory enabled is required.")
    require(run["state"] == "TASK_STATE_COMPLETED" and filled(run["taskId"]) and filled(run["sessionId"])
            and not run.get("missingInput") and run["toolCalls"] == [] and isinstance(run["checks"], list)
            and run["checks"] and all(check["passed"] is True for check in run["checks"]),
            "The execution receipt must show a completed, tool-free run with passing checks.")

    # Recompute the engineering planner fingerprint and the controller's execution ID.
    unsigned = dict(plan)
    fingerprint = unsigned.pop("fingerprint")
    payload = {"plan": unsigned, "brief": spec["brief"], "requirements": spec["requirements"]}
    expected = sha(json.dumps(payload, sort_keys=True, separators=(",", ":")))
    uid = public(meta["uid"], r"[A-Za-z0-9][A-Za-z0-9-]{0,63}")
    execution = "ht-" + sha(uid + expected)[:22]
    require(fingerprint == expected and execution == status["executionId"] == run["executionId"],
            "The task, confirmed plan and execution receipt do not agree.")
    return uid, execution


def verified_pins(plan, run):
    binding = plan["runtimeBinding"]
    require(filled(binding["agentRevision"]) and run["agent"] == plan["templateRef"] == binding["agent"]
            and all(run.get(key) == value for key, value in binding.items()),
            "The runtime receipt differs from the confirmed binding.")
    pins, stack, skills = {}, {}, []

    def pin(name, version, uid, revision):
        public(name, LABEL + r"(?:\." + LABEL + ")*")
        require(len(name) <= 253 and name not in pins and filled(uid) and generation(revision),
                "Selected entries need unique names, UIDs and current revisions.")
        pins[name] = public(version, VERSION)

    pin(plan["agent"], plan["agentVersion"], plan["agentUID"], plan["agentGeneration"])
    components = plan["components"]
    require(isinstance(components, list) and 1 <= len(components) <= 63, "Invalid component count.")
    for item in components:
        pin(item["name"], item["version"], item["uid"], item["generation"])
        category, settings = item["category"], item["settings"]
        if category == "Skill":
            instructions = settings.get("instructions") or settings.get("instruction")
            require(filled(instructions), "Missing selected skill instructions.")
            skills.append((item["name"], item["version"], sha(instructions.strip())))
        else:
            require(category in ("Model", "Harness", "Runtime") and category not in stack,
                    "Only the tool-free engineering stack can be captured.")
            stack[category] = item

    require(skills and skills == [(s["name"], s["version"], s["sha256"]) for s in run["skills"]]
            and all(sha(s["instructions"]) == s["sha256"] for s in run["skills"]),
            "The executed skills must match the selected revisions.")
    model, harness, runtime = stack["Model"], stack["Harness"]["settings"], stack["Runtime"]["settings"]
    require(run["model"] == model["settings"]["model"] and run["modelProvider"] == model["settings"]["provider"]
            and run["modelConfig"] == model["settings"]["executorBinding"]
            and model["reference"] == f'ollama://{run["model"]}@sha256:{run["modelDigest"]}'
            and run["harness"] == harness["harnessRef"] and run["sandboxClass"] == runtime["sandboxClass"]
            and run["workerPool"] == runtime["workerPool"] == harness["workerPool"],
            "The model, harness or runtime cannot be verified against the receipt.")
    return pins


def draft_case(task, *, opt_in, name, version, lesson, applicability, counterexample):
    require(opt_in is True, "Case capture requires explicit opt-in.")
    require(isinstance(task, dict) and task.get("apiVersion") == API and task.get("kind") == "EngineeringTask",
            "Supply one exported EngineeringTask.")
    meta, spec, status = task["metadata"], task["spec"], task["status"]
    uid, execution = verify_run(meta, spec, status)
    plan = status["plan"]
    pins = verified_pins(plan, status["run"])
    # Bind the approved catalog revisions without publishing component UIDs.
    revisions = {plan["agent"]: [plan["agentVersion"], plan["agentUID"], plan["agentGeneration"]]}
    revisions.update({item["name"]: [item["version"], item["uid"], item["generation"]]
                      for item in plan["components"]})
    revision_digest = sha(json.dumps(revisions, sort_keys=True, separators=(",", ":")))
    namespace = public(meta["namespace"], LABEL)
    require(name not in pins, "Choose a Case name distinct from the selected components.")
    return {
        "apiVersion": API, "kind": "CatalogEntry",
        "metadata": {"namespace": namespace, "name": public(name, LABEL)},
        "spec": {
            "category": "Case", "displayName": name, "version": public(version, VERSION),
            "description": public(lesson, r".{1,240}"),
            "reference": f'hybridteam://{namespace}/tasks/{uid}/generations/{meta["generation"]}/runs/{execution}',
            "components": list(pins), "componentVersions": pins,
            "settings": {"applicability": public(applicability, r".{1,240}"),
                         "counterexample": public(counterexample, r".{1,240}"),
                         "componentRevisionDigest": revision_digest,
                         "taskUID": uid, "taskGeneration": str(meta["generation"]), "executionId": execution,
                         "ownerVerdict": status["evaluation"]["verdict"]},
        },
    }


def unique_fields(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "Duplicate JSON fields are not supported.")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("export", help="Local JSON file or - for stdin")
    parser.add_argument("--opt-in", action="store_true", required=True, help="Permit this one offline capture")
    for field in ("name", "version", "lesson", "applicability", "counterexample"):
        parser.add_argument("--" + field, required=True)
    args = vars(parser.parse_args())
    path = args.pop("export")
    try:
        if path == "-":
            task = json.load(sys.stdin.buffer, object_pairs_hook=unique_fields)
        else:
            with open(path, "rb") as source:
                task = json.load(source, object_pairs_hook=unique_fields)
        draft = draft_case(task, **args)
    except InvalidDraft as exc:
        parser.error(str(exc))
    except (OSError, ValueError, TypeError, AttributeError, KeyError, RecursionError):
        parser.error("Unreadable or incomplete EngineeringTask JSON. Check the export and its run evidence.")
    print(json.dumps(draft, indent=2))


if __name__ == "__main__":
    main()
