"""A local experiment with synthetic credits. No production ledger or provider calls."""

import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from pathlib import Path


class Trial:
    """Two synthetic projects share one provider account and a single local database."""

    def __init__(self, path):
        self.path = path
        with self.transaction() as db:
            db.execute("CREATE TABLE projects (name TEXT PRIMARY KEY, cap INTEGER NOT NULL)")
            db.executemany("INSERT INTO projects VALUES (?, ?)", [("a", 10), ("b", 10)])
            db.execute("""
                CREATE TABLE attempts (
                    project TEXT NOT NULL, attempt TEXT NOT NULL, held INTEGER NOT NULL,
                    state TEXT NOT NULL, receipt TEXT UNIQUE, billed INTEGER,
                    PRIMARY KEY(project, attempt)
                )
            """)

    @contextmanager
    def transaction(self):
        # Every action, including a replay, uses an independent connection.
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def balance(db, project):
        cap = db.execute("SELECT cap FROM projects WHERE name=?", (project,)).fetchone()
        if not cap:
            raise ValueError("Unknown project")
        spent = db.execute("""
            SELECT COALESCE(SUM(COALESCE(billed, held)), 0) FROM attempts
            WHERE project=? AND state != 'cancelled'
        """, (project,)).fetchone()[0]
        return cap[0] - spent

    def remaining(self, project):
        with self.transaction() as db:
            return self.balance(db, project)

    def reserve(self, project, attempt, units):
        if type(units) is not int or units <= 0 or not attempt:
            raise ValueError("An attempt and a positive allowance are required")
        with self.transaction() as db:
            previous = db.execute("SELECT held FROM attempts WHERE project=? AND attempt=?",
                                  (project, attempt)).fetchone()
            if previous and previous != (units,):
                raise ValueError("Reservation changed on replay")
            if previous or self.balance(db, project) < units:
                return False
            db.execute("INSERT INTO attempts VALUES (?, ?, ?, 'reserved', NULL, NULL)",
                       (project, attempt, units))
            return True

    def claim(self, project, attempt, *, cancel=False):
        """Only an unclaimed reservation can be dispatched or cancelled."""
        with self.transaction() as db:
            return db.execute("""
                UPDATE attempts SET state=?
                WHERE project=? AND attempt=? AND state='reserved'
            """, ("cancelled" if cancel else "sent", project, attempt)).rowcount == 1

    def reconcile(self, project, attempt, receipt, units):
        if not receipt or type(units) is not int or units < 0:
            raise ValueError("A provider receipt and a known charge are required")
        with self.transaction() as db:
            previous = db.execute("SELECT project, attempt, billed FROM attempts WHERE receipt=?",
                                  (receipt,)).fetchone()
            if previous:
                if previous != (project, attempt, units):
                    raise ValueError("Conflicting provider receipt")
                return False
            changed = db.execute("""
                UPDATE attempts SET state='settled', receipt=?, billed=?
                WHERE project=? AND attempt=? AND state='sent'
            """, (receipt, units, project, attempt)).rowcount
            if not changed:
                raise ValueError("No outstanding provider call")
            return True


class BudgetTrialTest(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.trial = Trial(Path(folder) / "synthetic.sqlite")

    def test_interactive_and_timer_compete_for_the_last_allowance(self):
        start = threading.Barrier(2, timeout=5)

        def compete(attempt):
            start.wait()
            return self.trial.reserve("a", attempt, 10)

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(pool.map(compete, ("interactive", "timer")), [True, False])
        self.assertEqual(self.trial.remaining("a"), 0)
        self.assertTrue(self.trial.reserve("b", "interactive", 10))

    def test_retry_needs_a_fresh_allowance_and_one_bill_per_request(self):
        trial = self.trial
        self.assertTrue(trial.reserve("a", "run-1", 7))
        self.assertFalse(trial.reserve("a", "run-1", 7))
        with self.assertRaises(ValueError):
            trial.reserve("a", "run-1", 6)
        self.assertTrue(trial.claim("a", "run-1"))
        self.assertFalse(trial.claim("a", "run-1"))
        self.assertFalse(trial.reserve("a", "run-2", 6))
        self.assertTrue(trial.reconcile("a", "run-1", "bill-1", 4))
        self.assertFalse(trial.reconcile("a", "run-1", "bill-1", 4))
        self.assertTrue(trial.reserve("a", "run-2", 6))
        self.assertTrue(trial.claim("a", "run-2"))
        with self.assertRaises(ValueError):
            trial.reconcile("a", "run-2", "bill-1", 4)
        with self.assertRaises(ValueError):
            trial.reconcile("a", "run-1", "bill-1", 3)
        self.assertTrue(trial.reconcile("a", "run-2", "bill-2", 2))
        self.assertEqual(trial.remaining("a"), 4)

    def test_cancel_before_dispatch_and_hold_unknown_charges_afterward(self):
        trial = self.trial
        self.assertTrue(trial.reserve("a", "draft", 10))
        self.assertTrue(trial.claim("a", "draft", cancel=True))
        self.assertFalse(trial.claim("a", "draft"))
        self.assertTrue(trial.reserve("a", "sent", 10))
        self.assertTrue(trial.claim("a", "sent"))
        self.assertFalse(trial.claim("a", "sent", cancel=True))
        for units in (None, True, -1, 0.5):
            with self.assertRaises(ValueError):
                trial.reconcile("a", "sent", "receipt", units)
        self.assertEqual(trial.remaining("a"), 0)
        self.assertFalse(trial.reserve("a", "retry", 1))
        self.assertTrue(trial.reconcile("a", "sent", "receipt", 0))
        self.assertEqual(trial.remaining("a"), 10)

    def test_invalid_reservations_and_conflicting_receipts_do_not_change_balances(self):
        trial = self.trial
        for units in (None, True, -1, 0, 0.5):
            with self.assertRaises(ValueError):
                trial.reserve("a", "run", units)
        with self.assertRaises(ValueError):
            trial.reserve("unknown", "run", 1)
        for project in ("a", "b"):
            self.assertTrue(trial.reserve(project, "run", 10))
            with self.assertRaises(ValueError):
                trial.reconcile(project, "run", "early", 1)
            self.assertTrue(trial.claim(project, "run"))
        self.assertTrue(trial.reconcile("a", "run", "receipt", 3))
        with self.assertRaises(ValueError):
            trial.reconcile("b", "run", "receipt", 3)
        self.assertEqual((trial.remaining("a"), trial.remaining("b")), (7, 0))

    def test_overrun_is_visible_and_blocks_new_work(self):
        trial = self.trial
        self.assertTrue(trial.reserve("a", "run", 10))
        self.assertTrue(trial.claim("a", "run"))
        self.assertTrue(trial.reconcile("a", "run", "invoice", 12))
        self.assertEqual(trial.remaining("a"), -2)
        self.assertFalse(trial.reserve("a", "retry", 1))
