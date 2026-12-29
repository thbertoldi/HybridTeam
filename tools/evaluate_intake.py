"""Replay paired Case intake trials offline. All decisions and external responses are synthetic."""

import argparse
import hashlib
import json
import os
import platform
import subprocess
import sys
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/hybridteam-catalog"
EXAMPLES = ROOT / "docs/examples/intake-cases.yaml"
SUITES = {"original": Path(__file__).with_name("evaluate_intake_tasks.yaml"),
          "extra": Path(__file__).with_name("evaluate_intake_extra.yaml")}
BEFORE = Path(__file__).with_name("evaluate_intake_before.json")
NAMESPACE = "intake-trial"
MODES = ("off", "consult", "suggest")
CAPABILITIES = {"count": "code.revise", "guide": "docs.write"}
PROPOSALS = {
    "code.revise": "Show one example using the supplied setting.",
    "code.review": "Explain one issue and its impact.",
    "docs.write": "Describe the change in plain language.",
}

# Load the shipped modules without a service account or bytecode writes in the chart.
with patch.object(sys, "path", [str(CHART / "files"), *sys.path]), patch.object(sys, "dont_write_bytecode", True), \
        patch.dict(os.environ, {"PROJECT_NAMESPACE": NAMESPACE}, clear=True), patch("ssl.create_default_context"):
    import case_intake
    import elicitation
    import run_substrate
    import workflow
    from planner import digest


def helm(*args):
    return subprocess.check_output(["helm", *args], text=True, env={
        "PATH": os.environ["PATH"], "KUBECONFIG": os.devnull, "HELM_NO_PLUGINS": "1"})


def render():
    output = helm("template", "intake", str(CHART), "--kube-version=1.32.0",
                  "--set", f"workflow.enabled=true,workflow.projectNamespace={NAMESPACE}")
    chart = {"entries": [], "guard": {}}
    for doc in yaml.safe_load_all(output):
        if not doc:
            continue
        meta = doc["metadata"]
        name = meta["name"]
        meta.update(uid=f"fixture-{name}", generation=1, resourceVersion="1")
        if doc["kind"] == "CatalogEntry" and meta.get("namespace") == NAMESPACE:
            chart["entries"].append(doc)
        elif name == "intake-catalog-baseline":
            chart["baseline"] = doc["data"]["baseline.json"]
        elif name == "intake-workflow" and doc["kind"] == "Deployment":
            env = doc["spec"]["template"]["spec"]["containers"][0]["env"]
            chart["model"] = next(item["value"] for item in env if item["name"] == "MODEL")
        elif name == "intake-workflow" and doc["kind"] == "ConfigMap":
            files = doc["data"]
            for module in ("workflow", "case_intake", "component_review", "elicitation", "adaptation", "planner",
                           "task_contract", "task_scope", "composition", "run_substrate"):
                if files[module + ".py"].strip() != (CHART / "files" / (module + ".py")).read_text().strip():
                    raise ValueError(f"Rendered controller differs from {module}.py")
            chart["controller"] = digest(files)
        elif name == workflow.GUARD:
            doc["status"] = {"observedGeneration": 1}
            resource = {"ValidatingAdmissionPolicy": "validatingadmissionpolicies",
                        "ValidatingAdmissionPolicyBinding": "validatingadmissionpolicybindings"}[doc["kind"]]
            chart["guard"][f"/apis/admissionregistration.k8s.io/v1/{resource}/{name}"] = doc
    chart["examples"] = list(yaml.safe_load_all(EXAMPLES.read_text()))
    if any(case.get("status") or case["spec"].get("componentVersions") for case in chart["examples"]):
        raise ValueError("The input must contain unsigned proposals without component pins.")
    return chart


def synthetic_cases(proposals, state):
    """Apply a fixture state to fresh in-memory copies only."""
    if state not in ("current", "unsigned", "stale", "reapproved", "rejected", "foreign", "duplicate", "unavailable"):
        raise ValueError(f"Unknown Case state {state}")
    cases = deepcopy(proposals)
    for case in cases:
        meta = case["metadata"]
        generation = 2 if state in ("stale", "reapproved") else 1
        meta.update(namespace="other-project" if state == "foreign" else NAMESPACE,
                    generation=generation, uid="fixture-" + meta["name"], resourceVersion=str(generation))
        if generation == 2:
            case["spec"]["description"] += " Revised fixture."
        if state != "unsigned":
            case["status"] = {"decision": "Rejected" if state == "rejected" else "Approved",
                              "approvedBy": "synthetic-reviewer", "observedGeneration": 1 if state == "stale" else generation}
    if state == "duplicate":
        twins = deepcopy(cases)
        for twin in twins:
            meta = twin["metadata"]
            meta.update(name="second-" + meta["name"], uid="second-" + meta["uid"])
        cases.extend(twins)
    return cases


class Trial:
    """A fresh project API and scripted model transcript for one arm of one task."""

    def __init__(self, chart, task, state):
        self.chart = chart
        self.state = state
        self.capability = task.get("capability", CAPABILITIES[task["family"]])
        self.inputs = []

    def kube(self, path, method="GET", body=None):
        if method == "PUT" and path == workflow.API + "/engineeringtasks/example/status":
            self.saved = body["status"]
            return body
        if method == "GET" and path == workflow.API + "/catalogentries":
            return {"items": deepcopy(self.chart["entries"]) + synthetic_cases(self.chart["examples"], self.state)}
        if method == "GET" and path in self.chart["guard"]:
            if self.state == "unavailable":
                raise PermissionError("Synthetic guard read denial")
            return deepcopy(self.chart["guard"][path])
        raise AssertionError(f"Unexpected API call {method} {path}")

    def model_turn(self, url, model, system, contents, schema):
        if "ownerPassages" in contents:
            if len(contents["ownerPassages"]) != 3:
                raise ValueError("Expected one passage each for outcome, context and constraints.")
            self.inputs.append(digest([system, contents, schema]))
            return {"brief": {"outcome": [1], "context": [2], "constraints": [3], "acceptance": []},
                    "classification": "engineering", "suggestedAcceptance": PROPOSALS[self.capability],
                    "sourceIntent": "unspecified", "includeMarker": False, "question": ""}, {}
        if "availableCapabilities" in contents:
            return {"delivery": "return_artifact", "capabilities": [self.capability],
                    "missingInputs": [], "destinationActions": []}, {}
        raise AssertionError("Unexpected model call")

    def step(self, task, phase):
        self.saved = {}
        workflow.reconcile(deepcopy(task))
        if self.saved.get("phase") != phase:
            raise RuntimeError(f"Expected {phase}, got {self.saved.get('phase')}: {self.saved.get('message')}")
        return self.saved

    def consult(self):
        # The harness exposes a read-only pool, without ranking it or feeding it into the task.
        if not workflow.review_active(workflow.GUARD, case_intake.intake_guard_current):
            return []
        return [source for name, entry in sorted(workflow.catalog().items())
                if (source := case_intake._reviewed_case(name, entry, NAMESPACE))]

    def plan(self, task, draft, action):
        branch = deepcopy(task)
        branch["metadata"].update(generation=2, resourceVersion="2")
        branch["status"] = draft
        spec = branch["spec"]
        check = draft["acceptanceProposal"]
        if action != "ignore":
            offer = draft["caseSuggestion"]
            if action != "copy":
                decision = "edited" if action == "unrelatedEdit" else action
                spec["caseDecision"] = {"suggestionId": offer["id"], "decision": decision}
            if action == "unrelatedEdit":
                spec["caseDecision"]["editedCheck"] = "Keep the response concise."
                check += "\n" + spec["caseDecision"]["editedCheck"]
            elif action != "dismissed":
                check += "\n" + offer["acceptance"]
                if action == "edited":
                    addition = " Include a short example."
                    spec["caseDecision"]["editedCheck"] = offer["acceptance"] + addition
                    check += addition
        spec.update(action="plan", brief={**draft["brief"], "acceptance": check},
                    requirements=draft["suggestedRequirements"])
        return self.step(branch, "Planned")

    def run(self, request, mode, after):
        task = {"apiVersion": "hybridteam.local/v1alpha1", "kind": "EngineeringTask",
                "metadata": {"namespace": NAMESPACE, "name": "example", "uid": "fixture-task",
                             "generation": 1, "resourceVersion": "1"},
                "spec": {"request": request, "action": "elicit", "requestedBy": "synthetic-owner"}}
        env = {"ORGANIZATIONAL_MEMORY": str(mode == "suggest").lower(), "OLLAMA_URL": "unused", "MODEL": self.chart["model"]}
        with patch.dict(os.environ, env, clear=True), patch.object(workflow, "Path") as path, \
                patch.object(workflow, "kube", self.kube), patch.object(elicitation, "model_turn", self.model_turn), \
                patch.object(elicitation, "verify_model", return_value="offline"), \
                patch.object(run_substrate, "resolve", return_value={"binding": "synthetic"}), \
                patch("socket.socket.connect", side_effect=AssertionError("Network forbidden")):
            path.return_value.read_text.return_value = self.chart["baseline"]
            pool = self.consult() if mode == "consult" else []
            draft = self.step(task, "AwaitingConfirmation")
            offer = draft.get("caseSuggestion")
            self.state = after
            actions = ["ignore"]
            if offer:
                actions.extend(["dismissed", "copy", "accepted", "edited", "unrelatedEdit"])
            plans = {action: self.plan(task, draft, action) for action in actions}
        return {"consultable": pool, "offer": offer, "inputDigests": self.inputs,
                "draftDigest": digest([draft["brief"], draft["acceptanceProposal"], draft["suggestedRequirements"]]),
                "clarificationTurns": draft["answerCount"], "plans": plans}


def differences(result, baseline):
    def operational(plan):
        # The fingerprint includes the brief. Memory mode is also recorded on unadapted plans.
        comparable = dict(plan)
        del comparable["fingerprint"]
        comparable["adaptation"] = {k: v for k, v in plan["adaptation"].items() if k != "memory"}
        # Acceptance text and its line IDs mirror the brief. Keep changes in
        # evidence requirements and allowed operations in the operational diff.
        comparable["deliveryContract"] = {k: v for k, v in plan["deliveryContract"].items()
                                          if k not in ("objective", "acceptance", "criterionIds", "constraints")}
        return comparable

    def changed(a, b):
        return sorted(key for key in a.keys() | b.keys() if a.get(key) != b.get(key))

    plan, original = result["plan"], baseline["plan"]
    return {"receipt": result.get("caseDecision"), "briefChanges": changed(result["brief"], baseline["brief"]),
            "acceptance": result["brief"]["acceptance"], "executorCase": plan["adaptation"]["case"],
            "planChanges": changed(operational(plan), operational(original)),
            "fingerprintChanged": plan["fingerprint"] != original["fingerprint"]}


def paired(chart, task, before="current", after=None):
    arms = {mode: Trial(chart, task, before).run(task["request"], mode, after or before) for mode in MODES}
    if any(arm["inputDigests"] != arms["off"]["inputDigests"] for arm in arms.values()):
        raise ValueError(f"Unpaired model inputs for {task['id']}")
    baseline = arms["off"]["plans"]["ignore"]
    for arm in arms.values():
        arm["plans"] = {action: differences(plan, baseline) for action, plan in arm["plans"].items()}
    return arms


def score(rows):
    positive = [r for r in rows if r["target"]]
    wrong = [r for r in rows if r["offered"] != r["target"]]
    hits = sum(r["target"] == r["offered"] for r in positive)
    offers = sum(bool(r["offered"]) for r in rows)
    negatives = [r for r in rows if not r["target"]]
    false_alarms = sum(bool(r["offered"]) for r in negatives)
    return {"tasks": len(rows), "targets": len(positive), "offers": offers, "hits": hits,
            "falsePositives": [r["id"] for r in wrong if r["offered"]],
            "misses": [r["id"] for r in wrong if r["target"]],
            "correctAbstentions": len(negatives) - false_alarms,
            "negativeOfferRate": round(false_alarms / len(negatives), 4) if negatives else None,
            "precision": round(hits / offers, 4) if offers else None,
            "recall": round(hits / len(positive), 4) if positive else None}


def summarize(rows):
    result = {}
    for mode in MODES:
        arms = [row["arms"][mode] for row in rows]
        actions = {}
        for action in {action for arm in arms for action in arm["plans"]}:
            plans = [arm["plans"][action] for arm in arms if action in arm["plans"]]
            actions[action] = {"branches": len(plans),
                               "attributed": sum((p["receipt"] or {}).get("used") is True for p in plans),
                               "briefChanges": sum(bool(p["briefChanges"]) for p in plans),
                               "planChanges": sum(bool(p["planChanges"]) for p in plans)}
        result[mode] = {"manualOpportunities": sum(bool(arm["consultable"]) for arm in arms),
                        "draftDifferences": sum(arm["draftDigest"] != row["arms"]["off"]["draftDigest"]
                                                for arm, row in zip(arms, rows)),
                        "clarificationTurns": sum(arm["clarificationTurns"] for arm in arms),
                        "offers": sum(bool(arm["offer"]) for arm in arms), "syntheticChoices": actions}
    return result


def comparison(rows, suite, fixture):
    """Score archived offers only after the current controller has run."""
    history = json.loads(BEFORE.read_text())
    prior = history.pop("suites")[suite]
    if hashlib.sha256(fixture).hexdigest() != prior["sha256"]:
        return {"comparable": False, "reason": "Task inputs or labels differ from the archived suite."}
    before = [{**r, "offered": prior["offers"].get(r["id"])} for r in rows]
    changes = [{"id": r["id"], "before": old["offered"], "after": r["offered"], "target": r["target"]}
               for old, r in zip(before, rows) if old["offered"] != r["offered"]]
    return {**history, "comparable": True, "before": score(before), "changes": changes}


def evaluate(suite="original"):
    chart = render()
    trials = SUITES[suite]
    fixture = trials.read_bytes()
    fixtures = yaml.safe_load(fixture)
    tasks = {task["id"]: task for task in fixtures["tasks"]}
    if len(tasks) != len(fixtures["tasks"]):
        raise ValueError("Duplicate evaluation task identifier")
    names = {case["metadata"]["name"] for case in chart["examples"]}
    rows = []
    for task in tasks.values():
        if task["target"] is not None and task["target"] not in names:
            raise ValueError(f"Unknown target for {task['id']}")
        arms = paired(chart, task)
        offer = arms["suggest"]["offer"]
        rows.append({**task, "offered": offer["case"]["name"] if offer else None, "arms": arms})
    controls = []
    for probe in fixtures["controls"]:
        task = tasks[probe["task"]]
        arms = paired(chart, task, probe.get("before", "current"), probe.get("after"))
        expected = task["target"] if "after" in probe else None
        offer = arms["suggest"]["offer"]
        controls.append({**probe, "expected": expected, "offered": offer["case"]["name"] if offer else None, "arms": arms})
    summary = {
        "suite": suite, "comparison": comparison(rows, suite, fixture),
        "relevance": score(rows), "challenge": score([r for r in rows if r["kind"] != "example"]),
        "byFamily": {family: score([r for r in rows if r["family"] == family]) for family in CAPABILITIES},
        "arms": summarize(rows), "controlArms": summarize(controls),
        "controlOfferMismatches": [r["id"] for r in controls if r["offered"] != r["expected"]],
        "intakes": len(MODES) * (len(rows) + len(controls)),
        "plans": sum(len(arm["plans"]) for r in rows + controls for arm in r["arms"].values()),
    }
    return {"scope": "Offline synthetic controller trials. No live model, cluster, reviewer or execution.",
            "revisions": {"controllerSha256": chart["controller"], "chart": yaml.safe_load((CHART / "Chart.yaml").read_text())["version"],
                          "projectSha256": digest([chart["entries"], chart["baseline"], chart["guard"]]),
                          "python": platform.python_version(), "pyyaml": yaml.__version__,
                          "helm": helm("version", "--short").strip(), "model": None,
                          "files": {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                    for path in (trials, EXAMPLES, BEFORE, Path(__file__))}},
            "unobserved": {"humanConsultation": None, "humanChoice": None, "humanRelevance": None,
                           "deliveryQuality": None, "deliveryAcceptance": None,
                           "harm": None, "rework": None, "timePerAcceptedDelivery": None, "costPerAcceptedDelivery": None},
            "summary": summary, "tasks": rows, "controls": controls}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=SUITES, default="original", help="Run the original or additional requests.")
    parser.add_argument("--summary", action="store_true", help="Omit the individual trials.")
    args = parser.parse_args()
    report = evaluate(args.suite)
    if args.summary:
        del report["tasks"], report["controls"]
    print(json.dumps(report, indent=2, sort_keys=True))
