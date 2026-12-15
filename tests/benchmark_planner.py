"""Measure planning against synthetic Case catalogs, without a cluster or inference."""

import json
import math
import platform
import statistics
import time
import tracemalloc
from copy import deepcopy

from test_engineering import EngineeringTest

REPEATS = 21


def measure(size, dense):
    fixture = EngineeringTest()
    fixture.setUp()
    fixture.case()
    prototype = fixture.entries.pop("prior-review")
    if not dense:
        # Retain a valid profile and a skill unrelated to the code review.
        spec = prototype["spec"]
        spec["components"].remove("z-review-interfaces")
        del spec["componentVersions"]["z-review-interfaces"]
    for index in range(size):
        case = deepcopy(prototype)
        name = f"example-{index:05d}"
        case["metadata"].update(name=name, uid=f"{name}-uid")
        fixture.entries[name] = case

    warmup = fixture.plan()
    if not warmup["ready"] or bool(warmup["adaptation"]["case"]) != dense:
        raise RuntimeError("The fixture no longer exercises the intended Case selection path")
    samples = []
    for _ in range(REPEATS):
        start = time.perf_counter_ns()
        fixture.plan()
        samples.append((time.perf_counter_ns() - start) / 1_000_000)

    # Allocation tracing significantly changes latency. Use a separate pass.
    tracemalloc.start()
    try:
        fixture.plan()
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    return {
        "cases": size,
        "compatible": size if dense else 0,
        "median_ms": round(statistics.median(samples), 3),
        "p95_ms": round(sorted(samples)[math.ceil(REPEATS * 0.95) - 1], 3),
        "peak_python_allocations_MiB": round(peak / 1024**2, 3),
    }


def main():
    EngineeringTest.setUpClass()
    rows = [measure(0, False)]
    for size in (100, 1_000, 5_000):
        rows.extend((measure(size, False), measure(size, True)))
    print(json.dumps({
        "python": platform.python_version(),
        "task": "code.review",
        "scope": "In-memory planning only, with synthetic Cases and no runtime binding checks",
        "repeats": REPEATS,
        "results": rows,
    }, indent=2))


if __name__ == "__main__":
    main()
