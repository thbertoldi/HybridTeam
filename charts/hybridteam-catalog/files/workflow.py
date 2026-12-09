"""Reconcile project EngineeringTasks using the versioned catalog and Substrate."""

import concurrent.futures
import datetime
import hashlib
import json
import os
from pathlib import Path
import signal
import ssl
import threading
import urllib.error
import urllib.request

from elicitation import FIT_METHOD, classify_brief, elicit
from planner import plan_task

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
    return {e["metadata"]["name"]: e for e in kube(API + "/catalogentries")["items"]}


def resolve_plan(spec, classification):
    from run_substrate import resolve
    return plan_task(spec, classification, catalog(), access_check, lambda plan: resolve(plan, NAMESPACE))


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


def reconcile(task):
    spec, meta = task["spec"], task["metadata"]
    status = task.get("status", {})
    action = spec["action"]
    try:
        if action == "elicit":
            next_status = elicit(spec, status, catalog(), os.environ["OLLAMA_URL"], os.environ["MODEL"])
        elif action == "plan":
            if status.get("phase") not in ("AwaitingConfirmation", "Planned", "Blocked", "Failed"):
                raise ValueError("Answer the elicitor and review its brief before confirming.")
            fit = status.get("fit")
            if not fit or fit.get("method") != FIT_METHOD or spec.get("brief") != status.get("brief"):
                fit = classify_brief(os.environ["OLLAMA_URL"], os.environ["MODEL"], spec["brief"])
            plan = resolve_plan(spec, fit["classification"])
            if not plan["ready"] and fit["classification"] == "unsupported":
                plan["gaps"].append(fit["reason"])
            next_status = {**status, "brief": spec.get("brief", {}), "phase": "Planned" if plan["ready"] else "Blocked",
                           "classification": fit["classification"], "fit": fit, "plan": plan,
                           "confirmedBy": spec["requestedBy"], "confirmedAt": now()}
        elif status.get("run") and status["phase"] in ("Succeeded", "Failed"):
            next_status = dict(status)
            if spec.get("evaluation"):
                next_status["evaluation"] = {**spec["evaluation"], "by": spec["requestedBy"], "at": now()}
        elif status.get("phase") == "Running":
            # A controller restart cannot safely start a second external execution.
            next_status = {**status, "phase": "Failed", "message":
                           "The controller restarted during the managed run. Inspect the recorded execution ID before starting a new task."}
        elif status.get("phase") == "Planned" and status.get("plan", {}).get("ready"):
            current = resolve_plan(spec, status.get("classification"))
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
                    if not passed:
                        next_status["message"] = "The managed run finished and its output did not meet every acceptance check."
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
    running = {}
    stopping = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stopping.set())
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        while not stopping.is_set():
            try:
                tasks = kube(API + "/engineeringtasks")["items"]
                Path("/tmp/last-project-read").touch()
                for key, job in list(running.items()):
                    if job.done():
                        try:
                            job.result()
                        except Exception as exc:
                            print("Could not record task state:", type(exc).__name__, str(exc)[:250], flush=True)
                        del running[key]
                for task in tasks:
                    if len(running) >= 3 or stopping.is_set():
                        break
                    meta, status = task["metadata"], task.get("status", {})
                    if meta.get("deletionTimestamp") or meta["uid"] in running:
                        continue
                    if status.get("observedGeneration") == meta["generation"] and status.get("phase") != "Running":
                        continue
                    running[meta["uid"]] = pool.submit(reconcile, task)
            except (OSError, ValueError) as exc:
                print("Project watch:", type(exc).__name__, str(exc)[:250], flush=True)
            stopping.wait(1.5)


if __name__ == "__main__":
    main()
