"""One synthetic project. Run from workspace with the Studio environment. No network calls."""

import json
import sqlite3
import statistics
import tempfile
import time
from pathlib import Path

from cryptography.fernet import Fernet
from hybridteam_workspace.store import Store

from lab import pilot_memory as memory


class Reader:
    """Count application SQL calls inside a read transaction, excluding connection setup."""

    def __init__(self, db):
        self.db = db
        self.statements = 0

    def execute(self, sql, args=()):
        self.statements += 1
        return self.db.execute(sql, args)


def seed(db, start, count):
    """Bulk-load manual examples in a fresh directory to exclude setup time."""
    for i in range(start, count):
        key = f"example-{i}"
        name = f"Receipt {i}" if i < 2 else f"Version policy {i}"
        scope = (
            "Reporting token usage by verdict"
            if i < 2
            else "API migration guide for versioning REST endpoints"
        )
        doc = memory.Document(
            kind="Knowledge",
            name=key,
            title=name,
            version="1.0.0",
            applies=scope,
            body="Document the expected behavior with a checked example. " * 5,
            exception="Pricing and invoices.",
            source="Synthetic record",
        ).model_dump()
        digest = memory.fingerprint([key, 1, doc, None])
        db.execute(
            "INSERT INTO pilot_notes VALUES(?,?,?,?,?,?,?)",
            (
                key,
                1,
                digest,
                json.dumps(doc),
                "null",
                memory.ACCOUNT,
                memory.timestamp(),
            ),
        )
        db.execute(
            "INSERT INTO pilot_reviews VALUES(?,?,?,?)",
            (digest, "approve", memory.ACCOUNT, memory.timestamp()),
        )


def wording_probe(db):
    """Expose misses and unwanted suggestions without treating them as correct behavior."""
    for query, wanted in (
        ("Report token usage by verdict.", True),
        ("Break down model consumption by the owner's acceptance decision.", True),
        ("Mostrar consumo de tokens por parecer da entrega.", True),
        ("Compare the pricing of token usage by verdict.", False),
        ("Compare the prices of token usage by verdict.", False),
    ):
        matched = bool(memory.lookup(None, db, query)["suggestions"])
        print(json.dumps({"query": query, "wanted": wanted, "matched": matched}, ensure_ascii=False))


def main():
    with tempfile.TemporaryDirectory() as d:
        store = Store(Path(d), Fernet.generate_key(), "disposable")
        with store.db(write=True) as db:
            db.execute("CREATE TABLE pilot_tasks(data TEXT)")
            memory.initialize(None, db)
        with store.db(write=True) as writer:
            writer.execute("CREATE TABLE contention(test INTEGER)")
            other = sqlite3.connect(store.path, timeout=0.05)
            try:
                assert (
                    other.execute("SELECT count(*) FROM pilot_notes").fetchone()[0] == 0
                )
                start = time.monotonic()
                try:
                    other.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError as err:
                    print(
                        json.dumps(
                            {
                                "sqlite": sqlite3.sqlite_version,
                                "mode": writer.execute(
                                    "PRAGMA journal_mode"
                                ).fetchone()[0],
                                "concurrentRead": True,
                                "writer2": err.sqlite_errorname,
                                "waitMs": round(1000 * (time.monotonic() - start), 1),
                            }
                        ),
                        flush=True,
                    )
                    assert err.sqlite_errorname == "SQLITE_BUSY"
                else:
                    raise AssertionError("Both writers acquired the same database")
            finally:
                other.close()
        with store.db(write=True) as db:
            seed(db, 0, 1)
            wording_probe(db)
        previous = 1
        for n in (100, 1000, 5000):
            with store.db(write=True) as db:
                seed(db, previous, n)
            previous = n
            elapsed, cpu = [], []
            for _ in range(12):
                with store.db() as db:
                    db.execute("BEGIN")
                    counter = Reader(db)
                    started, ticks = time.perf_counter(), time.process_time()
                    result = memory.lookup(
                        None, counter, "Check token usage by verdict"
                    )
                    size = len(
                        json.dumps(
                            result, ensure_ascii=False, separators=(",", ":")
                        ).encode()
                    )
                    elapsed.append((time.perf_counter() - started) * 1000)
                    cpu.append((time.process_time() - ticks) * 1000)
                assert len(result["suggestions"]) == len(result["references"]) == 2
                assert {row["name"] for row in result["references"]} == {
                    "example-0",
                    "example-1",
                }
            print(
                json.dumps(
                    {
                        "approved": n,
                        "returned": len(result["suggestions"]),
                        "sql": counter.statements,
                        "bytes": size,
                        "medianMs": round(statistics.median(elapsed[1:]), 2),
                        "medianCpuMs": round(statistics.median(cpu[1:]), 2),
                    }
                ),
                flush=True,
            )


if __name__ == "__main__":
    main()
