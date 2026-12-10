"""Project-bound metadata and encrypted, expiring user credentials."""

from contextlib import contextmanager
import hashlib
import sqlite3
import time
from pathlib import Path

from cryptography.fernet import Fernet


def now():
    return int(time.time())


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Store:
    def __init__(self, folder, key, scope):
        folder = Path(folder)
        folder.mkdir(parents=True, exist_ok=True)
        self.path = folder / "workspace.sqlite3"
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
                CREATE TABLE IF NOT EXISTS activity(id TEXT PRIMARY KEY, connection TEXT NOT NULL REFERENCES connections(id),
                  kind TEXT NOT NULL, source_key TEXT NOT NULL, title TEXT NOT NULL, body TEXT NOT NULL,
                  url TEXT NOT NULL, recorded TEXT NOT NULL, run_ref TEXT NOT NULL, UNIQUE(connection,kind,source_key));
                CREATE INDEX IF NOT EXISTS activity_recorded ON activity(recorded DESC);
                CREATE TABLE IF NOT EXISTS automations(id TEXT PRIMARY KEY, name TEXT NOT NULL, owner TEXT NOT NULL,
                  kind TEXT NOT NULL, target TEXT NOT NULL, minutes INTEGER NOT NULL, snapshot TEXT NOT NULL,
                  enabled INTEGER NOT NULL, next_due INTEGER NOT NULL, key_id TEXT, credential BLOB,
                  expires INTEGER, message TEXT NOT NULL DEFAULT '', revision INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS occurrences(id TEXT PRIMARY KEY, automation TEXT NOT NULL REFERENCES automations(id),
                  due INTEGER NOT NULL, trigger TEXT NOT NULL, state TEXT NOT NULL, task TEXT, message TEXT NOT NULL DEFAULT '',
                  finished INTEGER, UNIQUE(automation,trigger,due));
                CREATE INDEX IF NOT EXISTS ticks_by_rule ON occurrences(automation,due DESC);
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

    def encrypt(self, token):
        return self.cipher.encrypt(token.encode())

    def decrypt(self, token):
        return self.cipher.decrypt(token).decode()
