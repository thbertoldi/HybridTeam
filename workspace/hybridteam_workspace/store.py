"""Project-bound metadata and encrypted, expiring user credentials."""

import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

from cryptography.fernet import Fernet

from .artifacts import Artifacts


def now():
    return int(time.time())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Store:
    def __init__(self, folder, key, scope):
        self.artifacts = Artifacts.configure(scope)
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "workspace.sqlite3"
        self.namespace = scope.rsplit("/", 1)[-1]
        self.cipher = Fernet(key)
        with self.db() as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS project(scope TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, owner TEXT NOT NULL, display TEXT NOT NULL,
                  token BLOB NOT NULL, expires INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS connections(id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                  site TEXT NOT NULL, project TEXT NOT NULL, ref TEXT NOT NULL, owner TEXT NOT NULL,
                  synced INTEGER, message TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1, revision INTEGER NOT NULL DEFAULT 1,
                  UNIQUE(site,project,ref));
                CREATE TABLE IF NOT EXISTS connection_catalog(
                  connection TEXT PRIMARY KEY REFERENCES connections(id), pin TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS activity(id TEXT PRIMARY KEY, connection TEXT NOT NULL REFERENCES connections(id),
                  kind TEXT NOT NULL, source_key TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
                  url TEXT NOT NULL, recorded TEXT NOT NULL, run_ref TEXT NOT NULL, UNIQUE(connection,kind,source_key));
                CREATE INDEX IF NOT EXISTS activity_recorded ON activity(recorded DESC);
                CREATE INDEX IF NOT EXISTS activity_key ON activity(source_key);
                CREATE INDEX IF NOT EXISTS activity_url ON activity(url);
                CREATE TABLE IF NOT EXISTS task_sources(
                  uid TEXT PRIMARY KEY, task TEXT NOT NULL, connection TEXT NOT NULL, site TEXT NOT NULL, provider TEXT NOT NULL,
                  project TEXT NOT NULL, ref TEXT NOT NULL, activity TEXT NOT NULL, revision TEXT NOT NULL,
                  kind TEXT NOT NULL, source_key TEXT NOT NULL, title TEXT NOT NULL, url TEXT NOT NULL, recorded TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS automations(id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL,
                  kind TEXT NOT NULL, target TEXT NOT NULL, minutes INTEGER NOT NULL, snapshot TEXT NOT NULL,
                  enabled INTEGER NOT NULL, next_due INTEGER NOT NULL, key_id TEXT, credential BLOB,
                  expires INTEGER, message TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS occurrences(id TEXT PRIMARY KEY, automation TEXT NOT NULL REFERENCES automations(id),
                  due INTEGER NOT NULL, trigger TEXT NOT NULL, state TEXT NOT NULL, task TEXT, message TEXT NOT NULL DEFAULT '',
                  finished INTEGER, UNIQUE(automation,trigger,due));
                CREATE INDEX IF NOT EXISTS ticks_by_rule ON occurrences(automation,due DESC);
                CREATE TABLE IF NOT EXISTS evidence(
                  id TEXT PRIMARY KEY, binding TEXT NOT NULL, actor TEXT NOT NULL, created INTEGER NOT NULL,
                  summary TEXT NOT NULL, before_png BLOB, after_png BLOB);
                CREATE INDEX IF NOT EXISTS evidence_by_run ON evidence(binding);
                CREATE TABLE IF NOT EXISTS capture_expiry(
                  id TEXT PRIMARY KEY REFERENCES evidence(id), expires INTEGER NOT NULL);
                CREATE INDEX IF NOT EXISTS captures_due ON capture_expiry(expires);
            """)
            saved = db.execute("SELECT scope FROM project").fetchone()
            if saved is None:
                db.execute("INSERT INTO project VALUES (?)", (scope,))
            elif saved["scope"] != scope:
                raise ValueError("This database belongs to a different Rancher project.")
            db.execute("DELETE FROM sessions WHERE expires<=?", (now(),))
        self.path.chmod(0o600)

    @contextmanager
    def db(self, write=False):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            if write:
                db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        finally:
            db.close()

    def rows(self, sql, args=()):
        with self.db() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def one(self, sql, args=()):
        results = self.rows(sql, args)
        return results[0] if results else None

    def connections(self, key=None):
        query = """SELECT c.*, r.pin, (SELECT count(*) FROM activity a WHERE a.connection=c.id) AS activities
                   FROM connections c LEFT JOIN connection_catalog r ON r.connection=c.id"""
        rows = self.rows(query + (" WHERE c.id=?" if key else " ORDER BY c.name"), (key,) if key else ())
        for row in rows:
            pin = row.pop("pin")
            row["catalogRevision"] = json.loads(pin) if pin else None
        return rows

    @staticmethod
    def pin_connection(db, key, revision):
        db.execute(
            """INSERT INTO connection_catalog(connection,pin) VALUES(?,?)
                      ON CONFLICT(connection) DO UPDATE SET pin=excluded.pin""",
            (key, json.dumps(revision, sort_keys=True)),
        )

    def encrypt(self, token):
        return self.cipher.encrypt(token.encode())

    def decrypt(self, token):
        return self.cipher.decrypt(token).decode()
