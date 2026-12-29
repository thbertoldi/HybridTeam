"""Run python3 tests/test_controller_pool.py for one offline burst per size and limit.

Queue time runs from the first list snapshot to worker entry. The first wave
rendezvous checks pool occupancy before planning. Later queue samples include
that delay and worker completion notifications. Planning rechecks one synthetic
code review Case with a local binding. Simulated wait measures sleep in the fake executor.
These are wall times for a single controller, with no cluster or model calls.
"""

import json
import math
import os
import statistics
import threading
import unittest
from concurrent.futures import Future
from time import perf_counter, sleep
from types import SimpleNamespace
from unittest.mock import patch

import test_engineering
from test_workflow_concurrency import task, workflow

WAIT_MS = 5


def timings(samples):
    return {"median": round(statistics.median(samples), 3),
            "p95": round(sorted(samples)[math.ceil(0.95 * len(samples)) - 1], 3)}


class ControllerPoolTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_engineering.EngineeringTest.setUpClass()
        cls.fixture = test_engineering.EngineeringTest()
        cls.fixture.setUp()
        cls.fixture.case()

    def drive(self, rows, lock, expected, limit):
        """Start a fresh controller against the current in-memory task snapshot."""
        first_wave = threading.Barrier(min(limit, len(expected)), timeout=5)
        reconcile = workflow.reconcile
        released = None
        queue = []
        active = peak = 0

        def read(path):
            nonlocal released
            self.assertEqual(path, workflow.API + "/engineeringtasks")
            released = released or perf_counter()
            self.assertLess(perf_counter() - released, 10, "Controller did not drain")
            with lock:
                items = list(rows.values())
            if all(r["status"]["phase"] in ("Succeeded", "Failed", "Blocked") for r in items):
                register.call_args.args[1](workflow.signal.SIGTERM, None)
            return {"items": items + items}  # Repeat UIDs within and across polls.

        def worker(row):
            nonlocal active, peak
            elapsed = (perf_counter() - released) * 1000
            with lock:
                queue.append((row["metadata"]["uid"], elapsed))
                active += 1
                peak = max(peak, active)
                synchronize = len(queue) <= first_wave.parties
            try:
                if synchronize:
                    first_wave.wait()
                reconcile(row)
            finally:
                with lock:
                    active -= 1

        with patch("workflow.signal.signal") as register, patch("workflow.Path.touch"), \
                patch("workflow.kube", read), patch("workflow.reconcile", worker):
            workflow.main()
        self.assertCountEqual([uid for uid, _ in queue], expected)
        self.assertEqual(peak, first_wave.parties)
        return peak, [elapsed for _, elapsed in queue]

    def burst(self, size, limit):
        fixture = self.fixture
        plan = fixture.plan(verify=lambda _: {"local": True})
        self.assertTrue(plan["ready"] and plan["adaptation"]["case"])
        uids = [f"burst-{size}-{limit}-{i}" for i in range(size)]
        rows = {uid: task(uid) for uid in uids}
        for row in rows.values():
            row["spec"].update(fixture.task, requestedBy="fixture")
            row["status"].update(plan=plan, fit={**fixture.fit, "classification": "engineering"})

        lock = threading.Lock()
        planning, waits, dispatched = [], [], []
        last_running = None
        resolve_plan = workflow.resolve_plan

        def write(row, status):
            nonlocal last_running
            meta = row["metadata"]
            with lock:
                if status["phase"] == "Succeeded":
                    last_running = row
                rows[meta["uid"]] = {**row, "status": {**status, "observedGeneration": meta["generation"]}}
                return rows[meta["uid"]]

        def plan_again(*args):
            start = perf_counter()
            result = resolve_plan(*args)
            elapsed = (perf_counter() - start) * 1000
            with lock:
                planning.append(elapsed)
            return result

        def dispatch(spec, current, namespace, execution_id):
            with lock:
                dispatched.append(execution_id)
            start = perf_counter()
            sleep(WAIT_MS / 1000)
            elapsed = (perf_counter() - start) * 1000
            with lock:
                waits.append(elapsed)
            return {"executionId": execution_id, "taskId": execution_id, "sessionId": "fixture",
                    "state": "TASK_STATE_COMPLETED", "checks": [{"passed": True}]}

        with patch.dict(os.environ), patch("workflow.catalog", lambda: fixture.entries), \
                patch("workflow.memory_state", lambda: "enabled"), patch("run_substrate.resolve", lambda *_: {"local": True}), \
                patch("run_substrate.run_task", dispatch), patch("workflow.update_status", write), \
                patch("workflow.resolve_plan", plan_again):
            if limit == 3:
                os.environ.pop("MAX_CONCURRENT_TASKS", None)
            else:
                os.environ["MAX_CONCURRENT_TASKS"] = str(limit)
            peak, queue = self.drive(rows, lock, uids, limit)
            self.assertEqual({r["status"]["phase"] for r in rows.values()}, {"Succeeded"})
            self.assertEqual(len(set(dispatched)), size)
            self.assertCountEqual(dispatched, [r["status"]["executionId"] for r in rows.values()])

            # Replay the snapshot just before the last terminal status was saved.
            uid = last_running["metadata"]["uid"]
            self.assertEqual(last_running["status"]["phase"], "Running")
            rows[uid] = last_running
            before = len(dispatched)
            self.drive(rows, lock, [uid], limit)
            self.assertEqual(rows[uid]["status"]["phase"], "Failed")
            self.assertEqual(rows[uid]["status"]["executionId"], last_running["status"]["executionId"])
            self.assertIn("restarted", rows[uid]["status"]["message"])
            self.assertEqual((len(planning), len(dispatched), len(waits)), (size, size, size))

        return {"tasks": size, "limit": limit, "peak": peak, "dispatches": before,
                "restart_redispatches": len(dispatched) - before, "poll_ms": int(workflow.POLL_SECONDS * 1000),
                "sleep_target_ms": WAIT_MS,
                "queue_ms": timings(queue), "planning_ms": timings(planning), "simulated_wait_ms": timings(waits)}

    def test_completion_wakes_for_pending_work_without_spinning_on_unchanged_tasks(self):
        wake = threading.Event()
        notifications = []
        clock = 0.0
        completed = Future()
        completed.set_result(None)
        # A failed write leaves task a eligible. Admit b immediately, retry a on
        # the normal poll, and accept a new revision without waiting again.
        a, b, revised = task("a"), task("b"), task("a")
        a["metadata"]["resourceVersion"] = "1"
        revised["metadata"]["resourceVersion"] = "2"
        snapshots = iter([[a, b], [a, b], [a], [a], [revised], [], None])

        def read(path):
            items = next(snapshots)
            if items is None:
                register.call_args.args[1](workflow.signal.SIGTERM, None)
                items = [task("after-stop")]
            return {"items": items}

        def wait(timeout):
            nonlocal clock
            self.assertEqual(timeout, 1.5)
            notifications.append(wake.is_set())
            if not wake.is_set():
                clock += timeout
            return wake.is_set()

        with patch.dict(os.environ, MAX_CONCURRENT_TASKS="1"), \
                patch.object(workflow, "time", SimpleNamespace(monotonic=lambda: clock)), \
                patch.object(workflow, "threading", SimpleNamespace(Event=lambda: wake)), \
                patch.object(wake, "wait", wait), patch("workflow.signal.signal") as register, \
                patch("workflow.Path.touch"), patch("workflow.kube", read), \
                patch("workflow.concurrent.futures.ThreadPoolExecutor") as executor:
            submit = executor.return_value.__enter__.return_value.submit
            submit.return_value = completed
            workflow.main()
        self.assertEqual([c.args[1] for c in submit.call_args_list], [a, b, a, revised])
        self.assertEqual(notifications, [True, True, False, True, True, False])

    def test_pool_admission_dispatch_and_restart(self):
        for size in (1, 10, 50):
            for limit in (1, 3, 8):
                with self.subTest(tasks=size, limit=limit):
                    result = self.burst(size, limit)
                    if __name__ == "__main__":
                        print(json.dumps(result))


if __name__ == "__main__":
    unittest.main()
