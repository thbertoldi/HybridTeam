"""Exercise controller admission and restart handling without a Kubernetes cluster."""

from concurrent.futures import Future
from itertools import chain
import os
from pathlib import Path
import subprocess
import sys
import threading
import unittest
from unittest.mock import patch

import yaml

CHART = Path(__file__).resolve().parents[1] / "charts/hybridteam-catalog"
sys.path.insert(0, str(CHART / "files"))
with patch.dict(os.environ, PROJECT_NAMESPACE="fixture"), patch("ssl.create_default_context"):
    import workflow


def task(uid, phase="Planned"):
    return {"metadata": {"name": uid, "uid": uid, "generation": 2}, "spec": {"action": "run"},
            "status": {"phase": phase, "observedGeneration": 1 if phase == "Planned" else 2}}


class WorkflowConcurrencyTest(unittest.TestCase):
    def test_failed_binding_is_checked_once_per_plan_and_retried_on_the_next(self):
        def plan(spec, fit, entries, verify, memory):
            for index in range(100):
                with self.assertRaises(ValueError):
                    verify({"agent": "first", "adaptation": {"case": str(index)}})
            return verify({"agent": "other"})

        with patch("workflow.engineering_plan", side_effect=plan), patch("workflow.memory_state", return_value="enabled"), \
                patch("run_substrate.resolve", side_effect=[ValueError("offline"), {"ok": 1}] * 2) as resolve:
            for _ in range(2):
                self.assertEqual(workflow.resolve_plan({}, {"classification": "engineering"}, {}), {"ok": 1})
            self.assertEqual([call.args[0]["agent"] for call in resolve.call_args_list], ["first", "other"] * 2)

    def controller(self, snapshots, limit=None, submit=None):
        """Drive the real polling loop with deterministic reads, completions and SIGTERM."""
        stop = threading.Event()
        batches = chain(snapshots, [None])

        def read(path):
            self.assertEqual(path, workflow.API + "/engineeringtasks")
            items = next(batches)
            if items is None:
                register.call_args.args[1](workflow.signal.SIGTERM, None)
                items = [task("after-stop")]
            return {"items": items}

        with patch.dict(os.environ), patch("workflow.signal.signal") as register, \
                patch("workflow.threading") as threads, patch.object(stop, "wait"), \
                patch("workflow.kube", side_effect=read), patch("workflow.Path.touch"), \
                patch("workflow.concurrent.futures.ThreadPoolExecutor") as executor:
            if limit is None:
                os.environ.pop("MAX_CONCURRENT_TASKS", None)
            else:
                os.environ["MAX_CONCURRENT_TASKS"] = limit
            threads.Event.return_value = stop
            pool = executor.return_value.__enter__.return_value
            pool.submit.side_effect = submit or (lambda *_: Future())
            workflow.main()
            return executor.call_args.kwargs["max_workers"], [
                call.args[1]["metadata"]["uid"] for call in pool.submit.call_args_list]

    def test_limit_bounds_both_workers_and_submissions_across_polls(self):
        deleted = task("deleted")
        deleted["metadata"]["deletionTimestamp"] = "deleting"
        pending = [task(str(i)) for i in range(12)]
        batch = [deleted, task("done", "Succeeded"), pending[0], *pending]
        for value, expected in [(None, 3), ("1", 1), ("5", 5), ("8", 8)]:
            with self.subTest(limit=value):
                workers, submitted = self.controller([batch, batch], value)
                self.assertEqual(workers, expected)
                self.assertEqual(submitted, [str(i) for i in range(expected)])

    def test_completion_during_a_read_cannot_replay_the_stale_snapshot(self):
        first = Future()

        def snapshots():
            yield [task("a")]
            yield [task("a", "Running"), task("b")]
            first.set_result(None)
            yield [task("a", "Running"), task("b"), task("c")]
            yield [task("a", "Succeeded"), task("b"), task("c")]

        _, submitted = self.controller(snapshots(), "2", [first, Future(), Future()])
        self.assertEqual(submitted, ["a", "b", "c"])

    def test_restart_records_interrupted_execution_without_dispatch(self):
        interrupted = task("lost", "Running")
        interrupted["status"]["executionId"] = "ht-existing"

        def execute(reconcile, item):
            reconcile(item)
            finished = Future()
            finished.set_result(None)
            return finished

        with patch("workflow.update_status") as update, patch("run_substrate.run_task") as dispatch:
            _, submitted = self.controller([[interrupted], [task("lost", "Failed")]], "1", execute)
        self.assertEqual(submitted, ["lost"])
        dispatch.assert_not_called()
        update.assert_called_once()
        status = update.call_args.args[1]
        self.assertEqual(status["phase"], "Failed")
        self.assertEqual(status["executionId"], "ht-existing")
        self.assertIn("restarted", status["message"])

    def render(self, value=None):
        args = ["helm", "template", "example", str(CHART), "--kube-version", "1.30.0",
                "--set", "workflow.enabled=true", "--show-only", "templates/workflow.yaml"]
        if value is not None:
            args.extend(["--set", "workflow.maxConcurrentTasks=" + value])
        return subprocess.run(args, text=True, capture_output=True)

    def test_chart_sets_the_limit_on_a_single_recreating_controller(self):
        for value in (None, "1", "8"):
            with self.subTest(limit=value):
                rendered = self.render(value)
                self.assertEqual(rendered.returncode, 0, rendered.stderr)
                deployment = next(d for d in yaml.safe_load_all(rendered.stdout)
                                  if d and d["kind"] == "Deployment" and d["metadata"]["name"] == "example-workflow")
                spec = deployment["spec"]
                self.assertEqual(spec["replicas"], 1)
                self.assertEqual(spec["strategy"]["type"], "Recreate")
                env = spec["template"]["spec"]["containers"][0]["env"]
                self.assertEqual([v["value"] for v in env if v["name"] == "MAX_CONCURRENT_TASKS"], [value or "3"])

    def test_chart_and_process_reject_invalid_limits(self):
        for value in ("", "0", "-1", "9", "1.5", "true", "many"):
            with self.subTest(limit=value):
                with self.assertRaisesRegex(ValueError, "MAX_CONCURRENT_TASKS"):
                    self.controller([], value)
                rendered = self.render(value)
                self.assertNotEqual(rendered.returncode, 0)
                self.assertIn("workflow.maxConcurrentTasks", rendered.stderr)
