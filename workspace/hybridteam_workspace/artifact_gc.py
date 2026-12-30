"""Remove due capture bytes from a Studio project and retain the review receipts."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import HTTPException

from .artifacts import Artifacts
from .evidence import verified_record
from .store import now


def collect(folder: Path, *, apply: bool = False) -> dict[str, int]:
    path = (folder / "workspace.sqlite3").resolve(strict=True)
    counts = {"due": 0, "removed": 0, "failed": 0}
    with closing(sqlite3.connect(path.as_uri() + "?mode=rw", uri=True, timeout=15)) as db:
        db.row_factory = sqlite3.Row
        scope = db.execute("SELECT scope FROM project").fetchone()["scope"]
        objects = Artifacts.configure(scope).objects
        cutoff = now()
        # Read one page at a time, outside a write transaction during object I/O.
        cursor = (-1, "")
        while rows := db.execute(
            """SELECT e.id, e.binding, e.actor, e.summary, c.expires
                 FROM capture_expiry c JOIN evidence e ON e.id=c.id
                WHERE c.expires<=? AND (c.expires,c.id)>(?,?)
                ORDER BY c.expires,c.id LIMIT 100""",
            (cutoff, *cursor),
        ).fetchall():
            for row in rows:
                counts["due"] += 1
                cursor = row["expires"], row["id"]
                record = verified_record(row["binding"], row)
                if (
                    not record
                    or record.get("expiresAt") != row["expires"]
                    or record["content"]["kind"] not in ("lab", "screenshots")
                    or (
                        "objectTarget" in record
                        and (not objects or record["objectTarget"] != objects.target)
                    )
                ):
                    counts["failed"] += 1
                    continue
                if not apply:
                    continue
                if "objectTarget" in record:
                    try:
                        objects.delete_pair(row["id"])
                    except HTTPException:
                        counts["failed"] += 1
                        continue
                # Only acknowledge the pair after both deletes. Retrying a partial
                # deletion uses exactly the same keys in the unversioned bucket.
                with db:
                    removed = db.execute(
                        "DELETE FROM capture_expiry WHERE id=? AND expires=?", (row["id"], row["expires"])
                    ).rowcount
                    if removed:
                        db.execute(
                            "UPDATE evidence SET before_png=NULL,after_png=NULL WHERE id=?", (row["id"],)
                        )
                counts["removed"] += removed
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--data", type=Path, required=True, help="Existing project data directory.")
    parser.add_argument("--apply", action="store_true", help="Remove due pairs. Default is a dry run.")
    args = parser.parse_args()
    result = collect(args.data, apply=args.apply)
    print(json.dumps(result))
    return int(bool(result["failed"]))


if __name__ == "__main__":
    raise SystemExit(main())
