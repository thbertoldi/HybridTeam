"""Reconcile project EngineeringTasks using the versioned catalog and Substrate."""

import concurrent.futures
import datetime
import hashlib
import http.client
import json
import os
import re
import signal
import ssl
import threading
import time
import urllib.error
import urllib.request
from functools import cache
from pathlib import Path

from adaptation import GUARD, choices, engineering_plan
from case_intake import case_decision, intake_guard_current
from component_review import GUARD as COMPONENT_GUARD
from component_review import component_catalog, component_guard_current
from elicitation import FIT_METHOD, classify_brief, classify_engineering, elicit
from planner import digest, filled, plan_task
from run_substrate import question_message

NAMESPACE = os.environ.get("PROJECT_NAMESPACE", "")
API = "/apis/hybridteam.local/v1alpha1/namespaces/" + NAMESPACE
TOKEN_DIR = Path("/var/run/secrets/kubernetes.io/serviceaccount")
BASE = "https://kubernetes.default.svc"
STATUS_ERRORS = (OSError, http.client.HTTPException, json.JSONDecodeError)
POLL_SECONDS = 1.5

# Local to the single controller. A restart must leave no live reservations.
_live_runs = set()
_live_runs_lock = threading.Lock()


def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


@cache
def cluster_tls():
    """Initialize the controller's trust store without making imports require a service account."""
    if not NAMESPACE:
        raise ValueError("PROJECT_NAMESPACE is required to operate the controller.")
    return ssl.create_default_context(cafile=str(TOKEN_DIR / "ca.crt"))


def kube(path, method="GET", body=None):
    context = cluster_tls()
    headers = {"Authorization": "Bearer " + (TOKEN_DIR / "token").read_text().strip(),
               "Content-Type": "application/json"}
    request = urllib.request.Request(BASE + path, method=method, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        response = urllib.request.urlopen(request, context=context, timeout=18)
    except urllib.error.HTTPError as exc:
        # Callers use the status code only. Release the response before a retry.
        exc.close()
        raise
    with response:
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


def save_step(task, status):
    """Leave unconfirmed writes to the next reconciliation. Only a matching reply permits dispatch."""
    try:
        return update_status(task, status)
    except STATUS_ERRORS as exc:
        if not isinstance(exc, urllib.error.HTTPError) or exc.code not in (404, 409):
            print(task["metadata"]["name"], "Could not confirm the task status write.", type(exc).__name__, flush=True)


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


def same_revision(task, fresh):
    original, meta = task["metadata"], fresh["metadata"]
    return (not meta.get("deletionTimestamp") and original.get("uid")
            and all(meta.get(k) == original.get(k) for k in ("name", "namespace", "uid", "generation"))
            and fresh["spec"] == task["spec"])


def finish_run(task, status):
    """Retry only the status write, and only over the original Running snapshot."""
    running = task["status"]
    if (running.get("phase") != "Running" or running.get("executionId") != status.get("executionId")
            or running.get("observedGeneration") != task["metadata"]["generation"]):
        return
    for attempt in range(4):
        try:
            if attempt:
                time.sleep(0.1 * 2 ** (attempt - 1))
                fresh = kube(API + "/engineeringtasks/" + task["metadata"]["name"])
                # The last PUT may have succeeded despite a lost response. A
                # receipt or any other status change belongs to its writer.
                if not same_revision(task, fresh) or fresh.get("status") != running:
                    return
                task = fresh
            return update_status(task, status)
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):
                return
            if exc.code not in (408, 409, 429) and exc.code < 500:
                raise
        except STATUS_ERRORS:
            pass
    print(task["metadata"]["name"], "Could not confirm the final execution status.", flush=True)


def interrupted(running, reason):
    return {**running, "phase": "Failed", "effectStatus": "unknown", "interruptedAt": now(),
            "message": reason + " The external outcome is unknown. Check the execution ID at the destination "
                       "before starting a new task."}


def execute_claim(task):
    """Submit once from an acknowledged Running write. Never retry submission here."""
    running = task["status"]
    execution_id = running["executionId"]
    try:
        from run_substrate import run_task
        receipt = run_task(task["spec"], running["plan"], NAMESPACE, execution_id)
        if (receipt.get("executionId") != execution_id or not filled(receipt.get("taskId"))
                or not filled(receipt.get("sessionId"))):
            raise ValueError("Missing or mismatched execution receipt.")
        checks = receipt.get("checks")
        passed = (receipt.get("state") == "TASK_STATE_COMPLETED" and not receipt.get("missingInput")
                  and isinstance(checks, list) and checks
                  and all(isinstance(c, dict) and c.get("passed") is True for c in checks))
        result = {**running, "phase": "Succeeded" if passed else "Failed", "effectStatus": "receipt-recorded",
                  "run": receipt, "finishedAt": now()}
        if receipt.get("missingInput"):
            result["message"] = "The executor stopped. Include the missing input in a revised task."
        elif not passed:
            result["message"] = "The managed run finished and its output did not meet every execution check."
    except Exception:
        result = interrupted(running, "The controller could not confirm an execution receipt.")
    finish_run(task, result)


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
    if meta.get("deletionTimestamp") or (action == "run" and meta.get("namespace", NAMESPACE) != NAMESPACE):
        return
    if status.get("phase") == "Running":
        with _live_runs_lock:
            if (meta["uid"], status.get("executionId")) in _live_runs:
                return
        finish_run(task, interrupted(status, "The controller restarted during the managed run."))
        return
    if status.get("executionId") and not (action == "run" and status.get("run")
                                          and status.get("phase") in ("Succeeded", "Failed")):
        return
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
        elif status.get("phase") == "Planned" and status.get("plan", {}).get("ready"):
            current = resolve_plan(spec, status.get("fit") or {"classification": status.get("classification")}, catalog())
            if not current["ready"] or current["fingerprint"] != status["plan"]["fingerprint"]:
                next_status = {**status, "phase": "Blocked", "plan": current, "message":
                               "The configuration or destination access changed. Review the updated plan before running."}
            else:
                execution_id = "ht-" + hashlib.sha256((meta["uid"] + current["fingerprint"]).encode()).hexdigest()[:22]
                next_status = {**status, "plan": current, "phase": "Running", "executionId": execution_id,
                               "effectStatus": "unknown", "startedAt": now(), "startedBy": spec["requestedBy"]}
        else:
            raise ValueError("Confirm a current, sufficient configuration before starting the executor.")
        if next_status.get("phase") not in ("Failed", "Blocked"):
            next_status.pop("message", None)
    except urllib.error.HTTPError as exc:
        if exc.code in (404, 409):
            return
        message = "The project service returned HTTP " + str(exc.code) + " while processing this step."
        next_status = {**status, "phase": "Failed", "message": message}
    except Exception as exc:
        print(meta["name"], type(exc).__name__, flush=True)
        next_status = {**status, "phase": "Failed", "message": "The controller could not prepare this task step."}

    if next_status["phase"] != "Running":
        save_step(task, next_status)
        return

    # Running can be visible before the PUT returns. Protect the claim through
    # the last receipt write, without holding the lock during any I/O.
    key = (meta["uid"], next_status["executionId"])
    with _live_runs_lock:
        if key in _live_runs:
            return
        _live_runs.add(key)
    try:
        saved = save_step(task, next_status)
        if (saved and same_revision(task, saved)
                and saved.get("status") == {**next_status, "observedGeneration": meta["generation"]}):
            execute_claim(saved)
    finally:
        with _live_runs_lock:
            _live_runs.remove(key)


def main():
    if not NAMESPACE:
        raise ValueError("PROJECT_NAMESPACE is required to operate the controller.")
    configured = os.getenv("MAX_CONCURRENT_TASKS", "3")
    if not re.fullmatch("[1-8]", configured):
        raise ValueError("MAX_CONCURRENT_TASKS must be an integer from 1 to 8.")
    limit = int(configured)
    running = {}
    retry_after = {}
    wake = threading.Event()
    stopping = False

    def stop(*_):
        nonlocal stopping
        stopping = True
        wake.set()

    signal.signal(signal.SIGTERM, stop)
    with concurrent.futures.ThreadPoolExecutor(max_workers=limit) as pool:
        while not stopping:
            # Clear before checking futures so completions during the list or
            # before wait() still trigger a fresh snapshot.
            wake.clear()
            try:
                # Keep a UID reserved through the entire list request. A job that
                # finishes during the read may still appear pending in that snapshot.
                for key, job in list(running.items()):
                    if job.done():
                        try:
                            job.result()
                        except Exception as exc:
                            print("Could not record task state:", type(exc).__name__, flush=True)
                        del running[key]
                tasks = kube(API + "/engineeringtasks")["items"]
                Path("/tmp/last-project-read").touch()
                # A failed status write can leave the same revision eligible.
                # Wake for other work without retrying it faster than the poll.
                stamp = time.monotonic()
                retry_after = {k: t for k, t in retry_after.items() if t > stamp}
                for task in tasks:
                    if len(running) >= limit or stopping:
                        break
                    meta, status = task["metadata"], task.get("status", {})
                    revision = (meta["uid"], meta.get("resourceVersion"))
                    if meta.get("deletionTimestamp") or meta["uid"] in running or revision in retry_after:
                        continue
                    if (status.get("observedGeneration") == meta["generation"] and status.get("phase") != "Running"
                            and not legacy_question(status)):
                        continue
                    job = pool.submit(reconcile, task)
                    running[meta["uid"]] = job
                    retry_after[revision] = stamp + POLL_SECONDS
                    job.add_done_callback(lambda _: wake.set())
            except (OSError, ValueError, http.client.HTTPException) as exc:
                print("Project watch:", type(exc).__name__, flush=True)
            if not stopping:
                wake.wait(POLL_SECONDS)


if __name__ == "__main__":
    cluster_tls()
    main()
