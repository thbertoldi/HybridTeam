"""Reconcile project EngineeringTasks using the versioned catalog and Substrate."""

import concurrent.futures
import datetime
import hashlib
import json
import os
import re
import signal
import ssl
import threading
import urllib.error
import urllib.request
from pathlib import Path

from adaptation import GUARD, choices, engineering_plan
from case_intake import case_decision, intake_guard_current
from component_review import GUARD as COMPONENT_GUARD
from component_review import component_catalog, component_guard_current
from elicitation import FIT_METHOD, classify_brief, classify_engineering, elicit
from planner import digest, plan_task
from run_substrate import question_message

NAMESPACE = os.environ["PROJECT_NAMESPACE"]
API = "/apis/hybridteam.local/v1alpha1/namespaces/" + NAMESPACE
TOKEN_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")
TLS = ssl.create_default_context(cafile=str(TOKEN_DIR / "ca.crt"))
BASE = "https://kubernetes.default.svc"


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


def kube(path, method="GET", body=None):
    headers = {"Authorization": "Bearer " + (TOKEN_DIR / "token").read_text().strip(),
               "Content-Type": "application/json"}
    request = urllib.request.Request(BASE + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    with urllib.request.urlopen(request, context=TLS, timeout=18) as response:
        return json.load(response)


def access_check(subject, configmap, verb):
    expected_subject = "system:serviceaccount:" + NAMESPACE + ":hybridteam-ci-reader"
    if subject != expected_subject or configmap != "hybridteam-ci-report" or verb not in ("get", "patch", "update", "delete"):
        return False
    body = {"apiVersion": "authorization.k8s.io/v1", "kind": "LocalSubjectAccessReview",
            "spec": {"user": subject, "groups": ["system:authenticated", "system:serviceaccounts",
                                                  "system:serviceaccounts:" + NAMESPACE],
                     "resourceAttributes": {"namespace": NAMESPACE, "group": "", "resource": "configmaps",
                                            "name": configmap, "verb": verb}}}
    path = "/apis/authorization.k8s.io/v1/namespaces/" + NAMESPACE + "/localsubjectaccessreviews"
    return kube(path, "POST", body)["status"].get("allowed", False)


def update_status(task, status):
    meta = task["metadata"]
    data = {"apiVersion": task["apiVersion"], "kind": task["kind"], "spec": task["spec"],
            "metadata": {key: meta[key] for key in ("name", "namespace", "uid", "resourceVersion")},
            "status": {**status, "observedGeneration": meta["generation"]}}
    return kube(API + "/engineeringtasks/" + meta["name"] + "/status", "PUT", data)


def catalog():
    entries = {e["metadata"]["name"]: e for e in kube(API + "/catalogentries")["items"]}
    try:
        baseline = json.loads(Path("/etc/hybridteam/catalog/baseline.json").read_text())
    except (OSError, ValueError):
        baseline = {}
    guarded = any(e["spec"].get("reviewRequired") for e in entries.values())
    active = guarded and review_active(COMPONENT_GUARD, component_guard_current)
    return component_catalog(entries, NAMESPACE, baseline, active)


def review_active(name, verify):
    api = "/apis/admissionregistration.k8s.io/v1/"
    try:
        policy = kube(api + "validatingadmissionpolicies/" + name)
        binding = kube(api + "validatingadmissionpolicybindings/" + name)
        return verify(policy, binding)
    except (OSError, ValueError):
        return False


def memory_state():
    if os.getenv("ORGANIZATIONAL_MEMORY", "").lower() != "true":
        return "disabled"
    # Suggestions and component pins both depend on coverage of Case status writes.
    return "enabled" if review_active(GUARD, intake_guard_current) else "review policy unavailable"


def intake_namespace(meta):
    if meta.get("namespace") == NAMESPACE and memory_state() == "enabled":
        return NAMESPACE
    return None


def resolve_plan(spec, fit, entries):
    from run_substrate import resolve

    rejected = set()

    def verify(plan):
        # Case attribution never affects Substrate's binding. Avoid repeating the
        # same failing remote read for every tied Case in this one reconciliation.
        key = digest({k: v for k, v in plan.items() if k != "adaptation"})
        if key in rejected:
            raise ValueError("This binding already failed verification in the current plan.")
        try:
            return resolve(plan, NAMESPACE)
        except (ValueError, KeyError, urllib.error.URLError, TimeoutError):
            rejected.add(key)
            raise

    if fit["classification"] == "engineering":
        return engineering_plan(spec, fit, entries, verify, memory_state())
    return plan_task(spec, fit["classification"], entries, access_check, verify)


def finish_run(task, status):
    # An unrelated metadata update must not lose a completed managed run.
    for i in range(4):
        try:
            return update_status(task, status)
        except urllib.error.HTTPError as exc:
            if exc.code != 409 or i == 3:
                raise
            fresh = kube(API + "/engineeringtasks/" + task["metadata"]["name"])
            if (fresh["metadata"]["uid"] != task["metadata"]["uid"] or fresh["spec"] != task["spec"] or
                    fresh.get("status", {}).get("executionId") != status.get("executionId")):
                raise
            task = fresh


def legacy_question(status):
    if status.get("phase") == "Succeeded" and status.get("plan", {}).get("source") == "brief":
        receipt = status.get("run", {})
        if not any(e.get("outputContract") for e in receipt.get("evidence", [])):
            return question_message(receipt.get("result", ""))
    return ""


def reconcile(task):
    spec, meta = task["spec"], task["metadata"]
    status = task.get("status", {})
    action = spec["action"]
    try:
        if missing := legacy_question(status):
            receipt = status["run"]
            checks = [{**c, "passed": False, "observed": "Executor requested input."}
                      if c["label"] == "Artifact returned for owner review" else c for c in receipt["checks"]]
            next_status = {**status, "phase": "Failed", "run": {**receipt, "checks": checks, "missingInput": missing},
                           "message": "This historical run returned a question in place of an artifact. Its original reply is preserved."}
        elif action == "elicit":
            next_status = elicit(spec, status, catalog(), os.getenv("ELICITATION_URL", os.environ["OLLAMA_URL"]),
                                 os.getenv("ELICITATION_MODEL", os.environ["MODEL"]), case_namespace=intake_namespace(meta))
        elif action == "plan":
            if status.get("phase") not in ("AwaitingConfirmation", "Planned", "Blocked", "Failed"):
                raise ValueError("Answer the elicitor and review its brief before confirming.")
            fit = status.get("fit")
            entries = catalog()
            options = choices(entries)
            inputs = spec["requirements"]
            key = digest([spec["brief"], inputs.get("source"), inputs.get("materials", ""), options["skills"]])
            if not fit or fit.get("method") != FIT_METHOD or fit.get("inputDigest") != key:
                url, model = os.environ["OLLAMA_URL"], os.environ["MODEL"]
                if inputs["source"] == "brief":
                    fit = classify_engineering(url, model, spec["brief"], inputs.get("materials", ""), options["skills"])
                else:
                    fit = classify_brief(url, model, spec["brief"])
                fit["inputDigest"] = key
            plan = resolve_plan(spec, fit, entries)
            if not plan["ready"] and fit["classification"] == "unsupported":
                plan["gaps"].append(fit["reason"])
            next_status = {**status, "brief": spec.get("brief", {}), "phase": "Planned" if plan["ready"] else "Blocked",
                           "classification": fit["classification"], "fit": fit, "plan": plan, "executorChoices": options,
                           "confirmedBy": spec["requestedBy"], "confirmedAt": now()}
            next_status.pop("caseDecision", None)
            if status.get("caseSuggestion") and spec.get("caseDecision"):
                decision = case_decision(spec, status, entries, intake_namespace(meta))
                if decision:
                    next_status["caseDecision"] = decision
        elif status.get("run") and status["phase"] in ("Succeeded", "Failed"):
            next_status = dict(status)
            if spec.get("evaluation"):
                next_status["evaluation"] = {**spec["evaluation"], "by": spec["requestedBy"], "at": now()}
        elif status.get("phase") == "Running":
            # A controller restart cannot safely start a second external execution.
            next_status = {**status, "phase": "Failed", "message":
                           "The controller restarted during the managed run. Inspect the recorded execution ID before starting a new task."}
        elif status.get("phase") == "Planned" and status.get("plan", {}).get("ready"):
            current = resolve_plan(spec, status.get("fit") or {"classification": status.get("classification")}, catalog())
            if not current["ready"] or current["fingerprint"] != status["plan"]["fingerprint"]:
                next_status = {**status, "phase": "Blocked", "plan": current, "message":
                               "The configuration or destination access changed. Review the updated plan before running."}
            else:
                execution_id = "ht-" + hashlib.sha256((meta["uid"] + current["fingerprint"]).encode()).hexdigest()[:22]
                running = {**status, "plan": current, "phase": "Running", "executionId": execution_id,
                           "startedAt": now(), "startedBy": spec["requestedBy"]}
                running.pop("message", None)
                task = update_status(task, running)
                try:
                    from run_substrate import run_task
                    receipt = run_task(spec, current, NAMESPACE, execution_id)
                    if not receipt.get("taskId") or not receipt.get("sessionId"):
                        raise ValueError("Substrate returned no task or session reference.")
                    checked = receipt.get("checks", [])
                    passed = bool(checked) and all(c.get("passed") is True for c in checked)
                    next_status = {**running, "phase": "Succeeded" if passed else "Failed",
                                   "run": receipt, "finishedAt": now()}
                    if receipt.get("missingInput"):
                        next_status["message"] = "The executor stopped. Include the missing input in a revised task: " + receipt["missingInput"]
                    elif not passed:
                        next_status["message"] = "The managed run finished and its output did not meet every execution check."
                except Exception as exc:
                    next_status = {**running, "phase": "Failed", "finishedAt": now(),
                                   "message": "Managed execution: " + str(exc)[:1200]}
                finish_run(task, next_status)
                return
        else:
            raise ValueError("Confirm a current, sufficient configuration before starting the executor.")
        if next_status.get("phase") not in ("Failed", "Blocked"):
            next_status.pop("message", None)
        update_status(task, next_status)
    except urllib.error.HTTPError as exc:
        if exc.code not in (404, 409):
            message = "The project service returned HTTP " + str(exc.code) + " while processing this step."
            print(meta["name"], message, flush=True)
            update_status(task, {**status, "phase": "Failed", "message": message})
    except Exception as exc:
        message = str(exc)[:1200]
        print(meta["name"], type(exc).__name__, message, flush=True)
        update_status(task, {**status, "phase": "Failed", "message": message})


def main():
    configured = os.getenv("MAX_CONCURRENT_TASKS", "3")
    if not re.fullmatch("[1-8]", configured):
        raise ValueError("MAX_CONCURRENT_TASKS must be an integer from 1 to 8.")
    limit = int(configured)
    running = {}
    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    with concurrent.futures.ThreadPoolExecutor(max_workers=limit) as pool:
        while not stopping.is_set():
            try:
                # Keep a UID reserved through the entire list request. A job that
                # finishes during the read may still appear pending in that snapshot.
                for key, job in list(running.items()):
                    if job.done():
                        try:
                            job.result()
                        except Exception as exc:
                            print("Could not record task state:", type(exc).__name__, str(exc)[:250], flush=True)
                        del running[key]
                tasks = kube(API + "/engineeringtasks")["items"]
                Path("/tmp/last-project-read").touch()
                for task in tasks:
                    if len(running) >= limit or stopping.is_set():
                        break
                    meta, status = task["metadata"], task.get("status", {})
                    if meta.get("deletionTimestamp") or meta["uid"] in running:
                        continue
                    if (status.get("observedGeneration") == meta["generation"] and status.get("phase") != "Running"
                            and not legacy_question(status)):
                        continue
                    running[meta["uid"]] = pool.submit(reconcile, task)
            except (OSError, ValueError) as exc:
                print("Project watch:", type(exc).__name__, str(exc)[:250], flush=True)
            stopping.wait(1.5)


if __name__ == "__main__":
    main()
