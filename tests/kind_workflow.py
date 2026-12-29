"""Rehearse a controller upgrade, interruption and rollback on a fresh, private kind cluster."""

import argparse
import json
import os
import secrets
import subprocess
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/hybridteam-catalog"
RESOURCE = "engineeringtasks.hybridteam.local"
VALUES = ("workflow.enabled=true,workflow.projectNamespace=project-a,workflow.users[0]=fixture-author,"
          "workflow.users[1]=fixture-other,workflow.organizationalMemory=true,workflow.image=python:3.12-alpine")
SYSTEM = "ht-system"
PROJECT = "project-a"
DEPLOY = "deployment/proof-workflow"
FIT = """
import json, sys
sys.path.insert(0, '/app')
import workflow
from adaptation import choices
from planner import digest
from elicitation import FIT_METHOD
tasks = json.loads(sys.stdin.read())
skills = choices(workflow.catalog())['skills']
if not skills or workflow.memory_state() != 'enabled':
    raise RuntimeError('Missing project catalog or Case review guard')
print(json.dumps({key: {'classification': 'engineering', 'method': FIT_METHOD, 'capabilities': [cap], 'gaps': [],
                        'inputDigest': digest([brief, 'brief', '', skills])}
                  for key, (brief, cap) in tasks.items()}))
"""


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


def call(*args, data=None, denied=None, timeout=160):
    result = subprocess.run(args, input=data, text=True, capture_output=True, timeout=timeout)
    if denied:
        check(result.returncode != 0 and denied in result.stderr,
              "Expected denial " + denied + ", got " + result.stderr[:320])
    elif result.returncode:
        raise RuntimeError(f"{args[0]} failed: {result.stderr[:600]}")
    return result.stdout.strip()


def project(*args, actor=None, **kwargs):
    identity = ["--as", actor] if actor else []
    return call("kubectl", *identity, "-n", PROJECT, *args, **kwargs)


def patch(name, value, *, status=False, actor="fixture-author", denied=None):
    sub = ["--subresource=status"] if status else []
    project("patch", RESOURCE, name, *sub, "--type=merge", "-p", json.dumps(value), actor=actor, denied=denied)


def install(chart):
    call("helm", "upgrade", "--install", "proof", str(chart), "-n", SYSTEM, "--set", VALUES,
         "--wait", "--timeout", "120s")
    call("kubectl", "-n", SYSTEM, "rollout", "status", DEPLOY, "--timeout=75s")


def prepare():
    # Use fixture capability classifications. There is no model or Substrate server here.
    tasks = {}
    for name, cap, outcome in (("guide", "docs.write", "Write a migration guide."),
                               ("execution", "tests.design", "Run the regression tests."),
                               ("interrupted", "tests.design", "Propose regression tests.")):
        brief = {"outcome": outcome, "context": "v2 renames fetch NAME to pull NAME.",
                 "constraints": "Use the supplied material.", "acceptance": "Check both forms."}
        tasks[name] = [brief, cap]
    fit = json.loads(call("kubectl", "-n", SYSTEM, "exec", "-i", DEPLOY, "--", "python", "-B", "-c", FIT,
                          data=json.dumps(tasks)))
    call("kubectl", "-n", SYSTEM, "scale", DEPLOY, "--replicas=0")
    call("kubectl", "-n", SYSTEM, "wait", "--for=delete", "pods",
         "-l", "app.kubernetes.io/name=proof-workflow", "--timeout=90s")
    for name, (brief, _) in tasks.items():
        task = {"apiVersion": "hybridteam.local/v1alpha1", "kind": "EngineeringTask",
                "metadata": {"name": name}, "spec": {"requestedBy": "fixture-author", "action": "elicit",
                "request": brief["outcome"], "brief": brief, "requirements": {"source": "brief"}}}
        project("create", "-f", "-", data=json.dumps(task), actor="fixture-author")
        patch(name, {"spec": {"action": "run" if name == "interrupted" else "plan"}})
        status = {"phase": "AwaitingConfirmation", "fit": fit[name]}
        if name == "interrupted":
            status.update(phase="Running", executionId="ht-fixture-lost", observedGeneration=2)
        patch(name, {"status": status}, status=True, actor=None)
    denial = "The signed-in activity owner"
    patch("guide", {"spec": {"planRevision": 3}}, actor="fixture-other", denied=denial)
    patch("guide", {"status": {"phase": "Succeeded"}}, status=True, denied="Forbidden")
    patch("interrupted", {"spec": {"action": "elicit"}}, denied="The task contract is fixed")
    print("PASS owner admission, status RBAC and immutability after dispatch", flush=True)


def inspect():
    stop = time.monotonic() + 60
    while time.monotonic() < stop:
        records = json.loads(project("get", RESOURCE, "-o", "json"))["items"]
        by_name = {r["metadata"]["name"]: r for r in records}
        if len(records) == 3 and all(t["status"]["phase"] in ("Blocked", "Failed") for t in records):
            break
        time.sleep(1)
    else:
        raise RuntimeError("The controller did not settle all three tasks.")
    for name, family, detail in (("guide", "migration-guide", "egress policy"),
                                 ("execution", "test-execution", "authorized runner")):
        status = by_name[name]["status"]
        check(status["phase"] == "Blocked" and not status.get("executionId"), f"Unexpected dispatch of {name}")
        plan = status["plan"]
        contract = plan["deliveryContract"]
        check(contract["family"] == family and not contract["allowedOperations"], "Wrong contract or access")
        check(detail in " ".join(plan["gaps"]), f"Unrelated block in {name}: {plan['gaps']}")
    recovery = by_name["interrupted"]["status"]
    check(recovery["phase"] == "Failed" and recovery["executionId"] == "ht-fixture-lost"
          and recovery.get("effectStatus") == "unknown" and "run" not in recovery, "Unexpected recovery state")
    print("PASS distinct blockers for missing runtime readiness and unsupported execution", flush=True)
    print("PASS interrupted task retained its execution ID and unknown outcome", flush=True)
    return {k: [v["metadata"]["uid"], v["spec"], v["status"]] for k, v in by_name.items()}


def rehearse(args, context):
    call("kubectl", "apply", "--server-side", "-f", str(args.crds))
    for namespace in ("kagent", SYSTEM, PROJECT):
        call("kubectl", "create", "namespace", namespace)
    install(args.previous_chart)
    prepare()
    # Helm restores the desired replica even if the release is already at this version.
    # Helm preserves existing CRDs during an upgrade.
    call("kubectl", "apply", "-f", str(CHART / "crds/catalogentries.yaml"))
    install(CHART)
    skill = {"apiVersion": "hybridteam.local/v1alpha1", "kind": "CatalogEntry",
             "metadata": {"name": "large-instructions"}, "spec": {"category": "Skill",
             "displayName": "Skill capacity", "version": "1.0.0", "reference": "fixture",
             "settings": {"instructions": "é" * 131072}}}
    received = json.loads(project("create", "--dry-run=server", "-f", "-", "-o", "json",
                                  data=json.dumps(skill, ensure_ascii=False)))
    check(received["spec"]["settings"] == skill["spec"]["settings"], "Large skill changed in admission")
    skill["spec"]["settings"]["instructions"] += "!"
    project("create", "--dry-run=server", "-f", "-", data=json.dumps(skill, ensure_ascii=False),
            denied="262144 UTF-8 bytes")
    print("PASS 256 KiB skill round trip and rejection above the transport limit", flush=True)
    baseline = inspect()
    call("bash", str(ROOT / "tests/catalog-rbac.sh"), context, "proof")
    print("PASS catalog RBAC and review guards", flush=True)
    call("helm", "rollback", "proof", "1", "-n", SYSTEM, "--wait", "--timeout", "120s")
    call("kubectl", "-n", SYSTEM, "rollout", "status", DEPLOY, "--timeout=75s")
    time.sleep(3)
    check(inspect() == baseline, "Task identity, contract or status changed during rollback.")
    print("PASS release rollback preserved all three task records", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--crds", type=Path, default=ROOT / ".upstream-work/kagent/helm/kagent-crds/templates")
    parser.add_argument("--previous-chart", type=Path,
                        default=ROOT / "deploy/ai-factory/releases/hybridteam-catalog-0.3.7.tgz",
                        help="Trusted chart directory or package for the first install")
    args = parser.parse_args()
    check((args.crds / "api.kagent.dev_agents.yaml").is_file(), "Supply the kagent CRD manifest directory.")
    check((args.previous_chart / "Chart.yaml").is_file()
          or (args.previous_chart.is_file() and args.previous_chart.suffix == ".tgz"),
          "Supply a local chart directory or .tgz package.")
    name = "delivery-" + secrets.token_hex(5)
    with tempfile.TemporaryDirectory(prefix="ht-kind-") as work:
        os.environ.update(KUBECONFIG=str(Path(work) / "config"), KIND_EXPERIMENTAL_PROVIDER="docker")
        check(name not in call("kind", "get", "clusters").splitlines(), "Name already in use.")
        try:
            call("kind", "create", "cluster", "--name", name, "--image", "kindest/node:v1.32.0",
                 "--kubeconfig", os.environ["KUBECONFIG"], "--wait", "90s")
            context = "kind-" + name
            check(call("kubectl", "config", "current-context") == context, "Not the disposable cluster.")
            call("kind", "load", "docker-image", "python:3.12-alpine", "--name", name)
            rehearse(args, context)
        finally:
            call("kind", "delete", "cluster", "--name", name)


if __name__ == "__main__":
    main()
