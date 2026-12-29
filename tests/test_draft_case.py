"""Offline capture from a synthetic planned run, followed by isolated reuse checks."""

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
CHART = ROOT / "charts/hybridteam-catalog"
TOOL = ROOT / "tools/draft_case.py"
sys.path.insert(0, str(CHART / "files"))
sys.path.insert(0, str(TOOL.parent))
import draft_case
from adaptation import engineering_plan
from component_review import component_catalog
from planner import digest
from run_substrate import run_task

CURATION = {"opt_in": True, "name": "retry-counts", "version": "1.0.0",
            "lesson": "Check zero separately from Boolean values.",
            "applicability": "Python integer counts.", "counterexample": "A duration can include fractions."}


class AcceptedRun(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        output = subprocess.check_output(["helm", "template", "trial", str(CHART), "--set", "workflow.enabled=true"])
        cls.catalog = {}
        for entry in yaml.safe_load_all(output):
            if entry and entry["kind"] == "CatalogEntry":
                meta = entry["metadata"]
                meta.update(uid=meta["name"] + "-uid", generation=1)
                cls.catalog[meta["name"]] = entry
        cls.schema = yaml.safe_load((CHART / "crds/catalogentries.yaml").read_text())["spec"]["versions"][0]["schema"]["openAPIV3Schema"]

    def setUp(self):
        self.entries = deepcopy(self.catalog)
        self.fit = {"classification": "engineering", "capabilities": [self.capability], "gaps": []}
        self.spec = {"action": "run", "requestedBy": "private-owner", "request": "private-request",
                     "brief": {"outcome": self.outcome, "context": "private-context",
                               "constraints": "Use supplied text.", "acceptance": "private-check"},
                     "requirements": {"source": "brief", "materials": "private-materials"},
                     "evaluation": {"verdict": "accepted", "comment": "private-comment"}}

        def binding(plan):
            model = next(c for c in plan["components"] if c["category"] == "Model")
            return {"agent": plan["templateRef"], "agentRevision": "private-revision",
                    "model": model["settings"]["model"], "modelProvider": model["settings"]["provider"],
                    "modelConfig": model["settings"]["executorBinding"], "modelDigest": model["reference"].split("@sha256:")[1],
                    "harness": "kagent/kagent-default", "workerPool": "kagent/kagent-default", "sandboxClass": "gvisor",
                    "modelEndpoint": "private-endpoint"}

        plan = engineering_plan(self.spec, self.fit, self.entries, binding, "enabled")
        namespace = self.entries[plan["agent"]]["metadata"]["namespace"]
        uid = "synthetic-task-uid"
        execution = "ht-" + hashlib.sha256((uid + plan["fingerprint"]).encode()).hexdigest()[:22]
        turn = {"task_id": "private-substrate-task", "state": "TASK_STATE_COMPLETED",
                "reply": json.dumps({"artifact": "private-output", "missingInput": ""})}
        with patch("run_substrate.resolve", return_value=plan["runtimeBinding"]), \
                patch("run_substrate.send_task", return_value=("private-session", turn)), \
                patch("run_substrate.rpc", return_value={}):
            receipt = run_task(self.spec, plan, namespace, execution)
        self.task = {"apiVersion": "hybridteam.local/v1alpha1", "kind": "EngineeringTask",
                     "metadata": {"name": "private-task", "uid": uid, "namespace": namespace, "generation": 4},
                     "spec": self.spec, "status": {"phase": "Succeeded", "classification": "engineering",
                     "observedGeneration": 4, "executionId": execution, "plan": plan, "run": receipt,
                     "evaluation": {**self.spec["evaluation"], "by": self.spec["requestedBy"], "at": "2026-01-01T00:00:00Z"}}}


class DraftCaseTest(AcceptedRun):
    capability = "code.review"
    outcome = "Review the retry count."

    def cli(self, source, payload=None, opt_in=True):
        args = [sys.executable, "-B", str(TOOL), source]
        if opt_in:
            args.append("--opt-in")
        for key, value in CURATION.items():
            if key != "opt_in":
                args.extend(["--" + key, value])
        return subprocess.run(args, input=payload, capture_output=True, text=True, check=False)

    def test_file_and_stdin_emit_an_unsigned_bounded_case(self):
        data = json.dumps(self.task)
        with tempfile.TemporaryDirectory(dir="/tmp") as folder:
            path = Path(folder, "task.json")
            path.write_text(data)
            result = self.cli(path)
            self.assertEqual(list(Path(folder).iterdir()), [path])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.cli("-", data).stdout, result.stdout)
        self.assertNotIn("private-", result.stdout)
        draft = json.loads(result.stdout)
        self.assertEqual(set(draft), {"apiVersion", "kind", "metadata", "spec"})
        self.assertEqual(draft["metadata"], {"name": CURATION["name"], "namespace": "hybridteam-demo"})
        spec = draft["spec"]
        self.assertEqual(spec["category"], "Case")
        self.assertEqual(spec["description"], CURATION["lesson"])
        self.assertEqual(spec["settings"]["ownerVerdict"], "accepted")
        self.assertNotIn("intakeRequiredTerms", spec["settings"])
        self.assertIn("synthetic-task-uid/generations/4/runs/" + self.task["status"]["executionId"], spec["reference"])
        plan = self.task["status"]["plan"]
        pins = {c["name"]: c["version"] for c in plan["components"]}
        pins[plan["agent"]] = plan["agentVersion"]
        self.assertEqual(spec["componentVersions"], pins)
        self.assertCountEqual(spec["components"], pins)
        revisions = {name: [version, self.entries[name]["metadata"]["uid"],
                            self.entries[name]["metadata"]["generation"]] for name, version in pins.items()}
        self.assertEqual(spec["settings"]["componentRevisionDigest"], digest(revisions))
        for _, uid, _ in revisions.values():
            self.assertNotIn(uid, result.stdout)

    def test_cli_fails_closed_without_echoing_input(self):
        for payload, opt_in in ((json.dumps(self.task), False), ('{"private-key":', True),
                                ('{"private-key":1,"private-key":2}', True), ("[]", True), ('{"kind":"EngineeringTask"}', True)):
            result = self.cli("-", payload, opt_in)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(result.stdout)
            self.assertNotIn("private-", result.stderr)
            self.assertNotIn("Traceback", result.stderr)

    def test_curator_fields_and_opt_in(self):
        for change in ({"opt_in": False}, {"name": "Uppercase"}, {"version": "https://invalid"},
                       {"lesson": "a\nb"}, {"lesson": "Bearer private-value"}, {"applicability": " "},
                       {"counterexample": "x" * 241}):
            with self.subTest(change=change), self.assertRaises(draft_case.InvalidDraft):
                draft_case.draft_case(self.task, **{**CURATION, **change})

    def test_rejects_stale_unsuccessful_unassessed_and_inconsistent_runs(self):
        for path, value in (
            ("metadata.generation", 5), ("status.observedGeneration", True), ("status.phase", "Failed"),
            ("status.classification", "ci-report"), ("status.plan.adaptation.memory", "disabled"),
            ("status.plan.adaptation.memory", "review policy unavailable"), ("status.evaluation.by", "another-owner"),
            ("status.evaluation.verdict", "needs-work"), ("spec.evaluation.comment", "other"),
            ("status.run.executionId", "another-run"), ("status.run.state", "TASK_STATE_FAILED"),
            ("status.run.toolCalls", ["unexpected"]), ("status.run.checks", [{"passed": False}]),
            ("status.run.skills.0.version", "different"), ("status.run.skills.0.instructions", "changed"),
            ("status.run.modelDigest", "different"),
            ("status.run.agentRevision", "different"), ("status.plan.agentVersion", "2.0.0"),
            ("status.plan.components.0.version", "different"), ("spec.brief.acceptance", "changed"),
        ):
            task = deepcopy(self.task)
            steps = path.split(".")
            parent = task
            for step in steps[:-1]:
                parent = parent[int(step)] if isinstance(parent, list) else parent[step]
            parent[steps[-1]] = value
            with self.subTest(path=path), self.assertRaises(draft_case.InvalidDraft):
                draft_case.draft_case(task, **CURATION)
        for field in ("spec", "status"):
            task = deepcopy(self.task)
            del task[field]["evaluation"]
            self.assertNotEqual(self.cli("-", json.dumps(task)).returncode, 0)

    def test_invalid_selection_is_rejected_even_with_consistent_hashes(self):
        for category in ("Permission", "Tool", "Skill"):
            task = deepcopy(self.task)
            status = task["status"]
            plan = status["plan"]
            plan["components"].append({**plan["components"][0], "category": category,
                                       "name": "extra" if category != "Skill" else plan["agent"]})
            del plan["fingerprint"]
            plan["fingerprint"] = digest({"plan": plan, "brief": self.spec["brief"], "requirements": self.spec["requirements"]})
            status["executionId"] = status["run"]["executionId"] = "ht-" + hashlib.sha256(
                (task["metadata"]["uid"] + plan["fingerprint"]).encode()).hexdigest()[:22]
            with self.subTest(category=category), self.assertRaises(draft_case.InvalidDraft):
                draft_case.draft_case(task, **CURATION)

    def test_review_and_live_resources_are_still_required(self):
        entry = draft_case.draft_case(self.task, **CURATION)
        entry["metadata"].update(uid="synthetic-case", generation=1)
        self.entries[entry["metadata"]["name"]] = entry

        def plan(verify=None, memory="enabled"):
            return engineering_plan(self.spec, self.fit, self.entries, verify, memory)

        self.assertIsNone(plan()["adaptation"]["case"])
        entry["status"] = {"decision": "Approved", "approvedBy": "fixture-reviewer", "observedGeneration": 1}
        # Narrative applicability is for readers. Unscoped pins cannot influence planning.
        self.assertIsNone(plan()["adaptation"]["case"])
        entry["spec"]["settings"].update(scopeRequiredTerms="retry count, review", scopeExcludedTerms="timeout")
        entry["metadata"]["generation"] = 2
        self.assertIsNone(plan()["adaptation"]["case"])
        entry["status"]["observedGeneration"] = 2
        self.assertIn("review-change", plan()["adaptation"]["retained"])
        self.assertIsNone(plan(memory="review policy unavailable")["adaptation"]["case"])
        entry["metadata"]["generation"] = 3
        self.assertIsNone(plan()["adaptation"]["case"])
        entry["metadata"]["generation"] = 2

        def revoked(_):
            raise ValueError("Synthetic runtime permission revoked")

        self.assertFalse(plan(revoked)["ready"])
        self.entries["review-change"]["spec"]["enabled"] = False
        self.assertFalse(plan()["ready"])

    def test_reapproval_at_the_same_version_drops_the_case_but_keeps_the_catalog(self):
        case = json.loads(self.cli("-", json.dumps(self.task)).stdout)
        name = case["metadata"]["name"]
        case["metadata"].update(uid="case-uid", generation=1)
        case["spec"]["settings"].update(scopeRequiredTerms="retry count, review", scopeExcludedTerms="timeout")
        case["status"] = {"decision": "Approved", "approvedBy": "fixture-reviewer", "observedGeneration": 1}
        self.entries[name] = case
        for component in case["spec"]["components"]:
            self.entries[component]["spec"]["reviewRequired"] = True
            self.entries[component]["status"] = deepcopy(case["status"])

        def plan():
            eligible = component_catalog(self.entries, case["metadata"]["namespace"], {}, True)
            return engineering_plan(self.spec, self.fit, eligible, None, "enabled")

        original = plan()
        self.assertTrue(original["ready"])
        self.assertEqual(original["adaptation"]["case"]["matchBasis"], "uid-generation")
        self.assertIn("review-change", original["adaptation"]["retained"])
        skill = self.entries["review-change"]
        skill["metadata"]["generation"] += 1
        skill["spec"]["settings"]["instructions"] = "Review changed retry semantics."
        self.assertFalse(plan()["ready"])
        skill["status"]["observedGeneration"] += 1
        revised = plan()
        self.assertTrue(revised["ready"])
        self.assertIsNone(revised["adaptation"]["case"])
        self.assertEqual(revised["adaptation"]["retained"], [])
        self.assertIn("review-change", [item["name"] for item in revised["components"]])
        del self.entries[name]
        self.assertEqual(revised, plan())

    def test_new_case_requires_every_recorded_revision_and_legacy_only_matches_versions(self):
        entry = draft_case.draft_case(self.task, **CURATION)
        entry["metadata"].update(uid="case-uid", generation=1)
        entry["status"] = {"decision": "Approved", "approvedBy": "reviewer", "observedGeneration": 1}
        spec = entry["spec"]
        spec["settings"].update(scopeRequiredTerms="retry count, review", scopeExcludedTerms="timeout")
        self.entries[entry["metadata"]["name"]] = entry

        def adaptation():
            plan = engineering_plan(self.spec, self.fit, self.entries, None, "enabled")
            self.assertTrue(plan["ready"])
            return plan["adaptation"]

        spec["components"].reverse()  # The Kubernetes set can be reordered.
        self.assertEqual(adaptation()["case"]["matchBasis"], "uid-generation")
        for component in spec["components"]:
            for change in ({"uid": "recreated"}, {"generation": 2}):
                with self.subTest(component=component, change=change), patch.dict(self.entries[component]["metadata"], change):
                    self.assertIsNone(adaptation()["case"])
        for invalid in ("", "bad", "0" * 64, None):
            with self.subTest(invalid=invalid), patch.dict(spec["settings"], componentRevisionDigest=invalid):
                self.assertIsNone(adaptation()["case"])
        with patch.dict(spec["componentVersions"], additional="1.0.0"):
            self.assertIsNone(adaptation()["case"])
        del spec["settings"]["componentRevisionDigest"]
        self.entries["review-change"]["metadata"]["generation"] = 2
        legacy = adaptation()
        self.assertEqual(legacy["case"]["matchBasis"], "version-only")
        self.assertIn("review-change", legacy["retained"])

    def test_catalog_schema(self):
        try:
            import jsonschema
        except ImportError:
            self.skipTest("Optional schema checker unavailable")
        jsonschema.validate(draft_case.draft_case(self.task, **CURATION), self.schema)


class LessonReuseTest(AcceptedRun):
    """Exercise the same captured revision as an intake rule and a planning hint."""

    capability = "code.revise"
    outcome = "Implement a Python token count reader."

    @classmethod
    def setUpClass(cls):
        import evaluate_intake as replay

        cls.replay = replay
        cls.chart = replay.render()
        cls.catalog = {entry["metadata"]["name"]: entry for entry in cls.chart["entries"]}
        tasks = yaml.safe_load(replay.SUITES["original"].read_text())["tasks"]
        cls.tasks = {task["id"]: task for task in tasks}

    def setUp(self):
        super().setUp()
        self.case = draft_case.draft_case(self.task, **CURATION)
        self.assertNotIn("status", self.case)
        # A curator adds the optional rule before any synthetic review.
        target = self.tasks["count-example"]["target"]
        source, = (c for c in self.chart["examples"] if c["metadata"]["name"] == target)
        self.case["spec"]["settings"].update(source["spec"]["settings"])

    def trial(self, name="count-example", mode="suggest", before="current", after=None):
        task = self.tasks[name]
        trial = self.replay.Trial({**self.chart, "examples": [self.case]}, task, before)
        # Other controller tests may have imported workflow for a different project.
        namespace = self.replay.NAMESPACE
        with patch.multiple(self.replay.workflow, NAMESPACE=namespace,
                            API=f"/apis/hybridteam.local/v1alpha1/namespaces/{namespace}"):
            return trial.run(task["request"], mode, after or before)

    def test_choice_credit_is_independent_of_retaining_the_same_skill(self):
        off, on = self.trial(mode="off"), self.trial()
        self.assertEqual(off["inputDigests"], on["inputDigests"])
        self.assertEqual(off["draftDigest"], on["draftDigest"])
        self.assertIsNone(off["offer"])
        baseline = off["plans"]["ignore"]
        self.assertNotIn("caseDecision", baseline)
        self.assertIsNone(baseline["plan"]["adaptation"]["case"])
        offer = on["offer"]
        self.assertEqual(offer["case"]["name"], self.case["metadata"]["name"])
        self.assertNotIn("componentVersions", offer["case"])
        combined = baseline["brief"]["acceptance"] + "\n" + offer["acceptance"]
        self.assertEqual(on["plans"]["accepted"]["brief"]["acceptance"], combined)
        self.assertEqual(on["plans"]["edited"]["brief"]["acceptance"], combined + " Include a short example.")
        for branch, used in (("accepted", True), ("edited", True), ("dismissed", False),
                             ("unrelatedEdit", False), ("ignore", None)):
            with self.subTest(branch=branch):
                status = on["plans"][branch]
                if used is None:
                    self.assertNotIn("caseDecision", status)
                else:
                    self.assertEqual(status["caseDecision"], {
                        "decision": "edited" if branch == "unrelatedEdit" else branch,
                        "suggestionId": offer["id"], "used": used})
                acceptance = status["brief"]["acceptance"]
                self.assertEqual(offer["acceptance"] in acceptance, bool(used))
                if branch in ("dismissed", "ignore"):
                    self.assertEqual(status["brief"], baseline["brief"])
                plan = status["plan"]
                self.assertEqual(plan["agent"], baseline["plan"]["agent"])
                self.assertEqual(plan["components"], baseline["plan"]["components"])
                self.assertFalse(plan["destinationAccess"])
                adaptation = plan["adaptation"]
                self.assertIn("revise-code", adaptation["retained"])
                for key in ("uid", "generation", "version", "approvedBy"):
                    self.assertEqual(adaptation["case"][key], offer["case"][key])
                for key in ("componentVersions", "reference"):
                    self.assertEqual(adaptation["case"][key], self.case["spec"][key])

    def test_unsigned_and_withdrawn_lesson_confers_no_credit(self):
        unsigned = self.trial(before="unsigned")
        self.assertIsNone(unsigned["offer"])
        self.assertIsNone(unsigned["plans"]["ignore"]["plan"]["adaptation"]["case"])
        withdrawn = self.trial(after="rejected")
        accepted = withdrawn["plans"]["accepted"]
        self.assertIn(withdrawn["offer"]["acceptance"], accepted["brief"]["acceptance"])
        self.assertFalse(accepted["caseDecision"]["used"])
        self.assertIsNone(accepted["plan"]["adaptation"]["case"])

    def test_excluded_case_cannot_lend_a_compatible_pin(self):
        for name in ("guide-example", "fractional-timeout"):
            with self.subTest(task=name):
                on, off = self.trial(name), self.trial(name, mode="off")
                self.assertIsNone(on["offer"])
                status = on["plans"]["ignore"]
                self.assertNotIn("caseDecision", status)
                self.assertEqual(status["brief"], off["plans"]["ignore"]["brief"])
                self.assertEqual(status["plan"]["components"], off["plans"]["ignore"]["plan"]["components"])
                adaptation = status["plan"]["adaptation"]
                self.assertIsNone(adaptation["case"])
                self.assertEqual(adaptation["retained"], [])


if __name__ == "__main__":
    unittest.main()
