"""Replay frozen bilingual requests against a shared projection and independent Studio readers."""

import random
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier

import psycopg
from fastapi import HTTPException

from lab import pilot_memory as memory

from .scoring import CHALLENGE_ARMS, accepted, metrics
from .search import PROJECT, Trial, timing

REPEATS = 3


@contextmanager
def reader(trial, socket):
    with (
        psycopg.connect(
            host=str(socket),
            port=5432,
            user="postgres",
            dbname="postgres",
            connect_timeout=5,
        ) as pg,
        trial.project.store.db() as db,
    ):
        pg.execute("SET TRANSACTION READ ONLY")
        db.execute("PRAGMA query_only=ON")
        client = Trial(trial.project, db, pg, trial.model, trial.docs.values())
        client.gates = trial.gates.copy()
        yield client


def measure(trial, socket, rows, readers, arm):
    """Time simultaneous requests after warming each connection. Count process CPU once per batch."""
    work = list(range(len(rows))) * REPEATS
    random.Random(28).shuffle(work)
    ready = Barrier(readers, timeout=30)

    def worker(indices):
        with reader(trial, socket) as client:
            backend = client.pg.execute("SELECT pg_backend_pid()").fetchone()[0]
            client.retrieve(arm, "Report token usage by verdict.")
            samples = []
            ready.wait()
            start, cpu = time.perf_counter(), time.process_time()
            for index in indices:
                row = rows[index]
                begin = time.perf_counter()
                actual = client.retrieve(arm, row["request"])
                elapsed = (time.perf_counter() - begin) * 1000
                if actual != row[arm]:
                    raise RuntimeError(
                        f"Ranking changed under load for {arm} at row {index}"
                    )
                samples.append((row["language"], elapsed))
            return (
                backend,
                start,
                cpu,
                time.perf_counter(),
                time.process_time(),
                samples,
            )

    with ThreadPoolExecutor(max_workers=readers) as pool:
        runs = list(pool.map(worker, [work[i::readers] for i in range(readers)]))
    backends, starts, cpu_starts, ends, cpu_ends, batches = zip(*runs, strict=True)
    if len(set(backends)) != readers:
        raise RuntimeError("Each reader needs a separate PostgreSQL session")
    if max(starts) >= min(ends):
        raise RuntimeError("The measured reader intervals did not overlap")
    seconds = max(ends) - min(starts)
    cpu = max(cpu_ends) - min(cpu_starts)
    samples = [sample for batch in batches for sample in batch]
    return {
        **timing([ms for _, ms in samples]),
        "byLanguage": {
            lang: timing([ms for code, ms in samples if code == lang])
            for lang in ("en", "pt")
        },
        "clients": readers,
        "queriesPerSecond": len(samples) / seconds,
        "meanClientCpuMs": 1000 * cpu / len(samples),
        "wallMs": 1000 * seconds,
    }


def withdrawal(trial, socket, readers, key):
    """Pause readers with ranked digests, commit a withdrawal, then resume without refreshing SQL."""
    ready = Barrier(readers + 1, timeout=30)
    resume = Barrier(readers + 1, timeout=30)
    request = "Report token usage by verdict."

    def offers(client):
        return {arm: client.retrieve(arm, request) for arm in CHALLENGE_ARMS}

    def worker():
        with reader(trial, socket) as client:
            before = offers(client)
            held = accepted(
                client.candidates("vector", request), client.gates["vector"]
            )
            ready.wait()
            resume.wait()
            stale = client.pg.execute(
                "SELECT approved AND is_current FROM ht_search WHERE project=%s AND digest=%s",
                (PROJECT, key),
            ).fetchone()
            if (
                stale != (True,)
                or key not in held
                or any("usage" not in v for v in before.values())
            ):
                raise RuntimeError(
                    "Withdrawal probe requires a visible match and a stale projection"
                )
            after = offers(client)
            if "usage" in client.resolve(held) or any(
                "usage" in v for v in after.values()
            ):
                raise RuntimeError("A reader returned a withdrawn revision")
            try:
                memory.reference(client.project, client.db, key)
            except HTTPException as exc:
                if exc.status_code != 409 or "memory revision" not in exc.detail:
                    raise
            else:
                raise RuntimeError("A reader could still pin a withdrawn revision")
            return {
                "before": before,
                "after": after,
                "staleProjection": True,
                "withdrawnPin": 409,
            }

    with ThreadPoolExecutor(max_workers=readers) as pool:
        futures = [pool.submit(worker) for _ in range(readers)]
        ready.wait()
        with trial.project.store.db(write=True) as writer:
            writer.execute(
                "INSERT INTO pilot_reviews VALUES(?,?,?,?)",
                (key, "withdraw", memory.ACCOUNT, memory.timestamp()),
            )
        resume.wait()
        return [f.result() for f in futures]


def compare(trial, rows, readers, socket, key):
    results = [
        {**row, **{arm: trial.retrieve(arm, row["request"]) for arm in CHALLENGE_ARMS}}
        for row in rows
    ]

    def quality(group):
        return {
            arm: metrics((set(row["expected"]), row[arm]) for row in group)
            for arm in CHALLENGE_ARMS
        }

    return {
        "results": results,
        "evaluation": quality(results),
        "groups": {
            field: {
                name: quality([row for row in results if row[field] == name])
                for name in sorted({row[field] for row in results})
            }
            for field in ("language", "family", "kind")
        },
        "repeats": REPEATS,
        "latency": {
            str(n): {
                arm: measure(trial, socket, results, n, arm) for arm in CHALLENGE_ARMS
            }
            for n in (1, readers)
        },
        "controls": {
            "projectionFilters": ["other project", "not approved", "superseded"],
            "withdrawal": withdrawal(trial, socket, readers, key),
        },
    }
