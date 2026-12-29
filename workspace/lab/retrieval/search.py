"""Read-only alternatives inside an ephemeral SQL projection of a synthetic Studio store."""

import json
import math
import statistics
import time
from dataclasses import dataclass

from fastapi import HTTPException
from hybridteam_workspace.evidence import fingerprint
from lab.pilot_recall import NEGATED, terms

from lab import pilot_memory as memory

from .encoder import literal
from .scoring import accepted, fuse, rerank

DEPTH = 20
PROJECT = "synthetic"

# Both engines see the same title + applicability. Term frequencies and stemming are PostgreSQL's.
FILTER = "project=%s AND approved AND is_current"
TEXT_SQL = (
    """
    WITH q AS (
      SELECT string_agg(quote_literal(term), ' | ')::tsquery AS terms
      FROM unnest(tsvector_to_array(to_tsvector('english', %s))) AS tokens(term)
    )
    SELECT digest, ts_rank_cd(search, q.terms, 32) AS score
    FROM ht_search, q WHERE """
    + FILTER
    + """
    AND search @@ q.terms ORDER BY score DESC, digest LIMIT %s
"""
)
VECTOR_SQL = (
    """
    SELECT digest, 1 - (embedding <=> %s::vector) AS score
    FROM ht_search WHERE """
    + FILTER
    + """
    ORDER BY score DESC, digest LIMIT %s
"""
)


@dataclass(frozen=True)
class Record:
    key: str
    digest: str
    doc: dict

    @property
    def text(self):
        return self.doc["title"] + " " + self.doc["applies"]


def seed(db, project, items):
    records = []
    for fields in items:
        doc = memory.Document(
            **fields,
            version="1.0.0",
            source="Synthetic retrieval trial",
            capability="tests.design" if fields["kind"] == "Skill" else "",
        ).model_dump()
        memory.validate_document(doc, project)
        key = doc["name"]
        digest = fingerprint([key, 1, doc, None])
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
        records.append(Record(key, digest, doc))
    return records


def project_index(pg, records, model):
    start = time.perf_counter()
    cpu = time.process_time()
    embeddings = model.encode([r.text for r in records], query=False)
    build = {
        "passageWallMs": (time.perf_counter() - start) * 1000,
        "passageCpuMs": (time.process_time() - cpu) * 1000,
    }
    start = time.perf_counter()
    with pg.cursor() as cur:
        cur.executemany(
            """INSERT INTO ht_search(project,digest,approved,is_current,search,embedding)
                           VALUES(%s,%s,true,true,to_tsvector('english',%s),%s::vector)""",
            (
                (PROJECT, r.digest, r.text, literal(v))
                for r, v in zip(records, embeddings, strict=True)
            ),
        )
    pg.execute("ANALYZE ht_search")
    build["loadMs"] = (time.perf_counter() - start) * 1000
    build["totalBytes"], build["ginBytes"], build["vectorBytes"] = (
        pg.execute("""SELECT pg_total_relation_size('ht_search'),
                        pg_relation_size('ht_terms'),sum(pg_column_size(embedding)) FROM ht_search""").fetchone()
    )
    return build


def setup(pg, *, shared=False):
    pg.execute("CREATE EXTENSION IF NOT EXISTS vector")
    # Only the multi-session trial shares the projection in the throwaway database.
    create = "CREATE UNLOGGED TABLE" if shared else "CREATE TEMP TABLE"
    pg.execute(
        create
        + """ ht_search(
            project text, digest text, approved boolean NOT NULL, is_current boolean NOT NULL,
            search tsvector NOT NULL, embedding vector(384) NOT NULL, PRIMARY KEY(project,digest))"""
    )
    pg.execute("CREATE INDEX ht_terms ON ht_search USING gin(search)")


def eligible(project, db, digest):
    try:
        return memory.reference(project, db, digest)
    except HTTPException as e:
        if e.status_code != 409:
            raise
        return None


class Trial:
    def __init__(self, project, db, pg, model, records):
        self.project, self.db, self.pg, self.model = project, db, pg, model
        self.docs = {r.digest: r for r in records}
        self.gates = {}
        self.encode_ms = 0.0

    def candidates(self, arm, text):
        if NEGATED.search(text.casefold()):
            return []
        words = set(terms(text))
        if arm == "text":
            sql, param = TEXT_SQL, text
        elif arm == "vector":
            start = time.perf_counter()
            embedding = self.model.encode([text], query=True)[0]
            self.encode_ms += (time.perf_counter() - start) * 1000
            sql, param = VECTOR_SQL, literal(embedding)
        else:
            raise ValueError(arm)
        rows = self.pg.execute(sql, (param, PROJECT, DEPTH)).fetchall()
        result = []
        for digest, score in rows:
            record = self.docs.get(digest)
            if record is None:
                raise ValueError("An out-of-scope revision escaped the SQL filter")
            exclusions = set(terms(record.doc["exception"])).difference(
                terms(record.text)
            )
            if not words.intersection(exclusions):
                result.append((digest, score))
        return result

    def retrieve(self, arm, text):
        if arm == "fallback":
            return self.retrieve("current", text) or self.retrieve("vector", text)
        if arm == "current":
            response = memory.lookup(self.project, self.db, text)
            return [self.docs[offer["digest"]].key for offer in response["suggestions"]]
        if arm in ("hybrid", "rerank"):
            lexical = accepted(self.candidates("text", text), self.gates["text"])
            semantic = self.candidates("vector", text)
            ranked = fuse(lexical, accepted(semantic, self.gates["vector"]))
            if arm == "rerank":
                ranked = rerank(ranked, semantic)
        else:
            ranked = accepted(self.candidates(arm, text), self.gates[arm])
        return self.resolve(ranked)

    def resolve(self, ranked):
        """Check current authority again even if these digests came from a stale ranking."""
        selected = []
        for digest in ranked:
            if eligible(self.project, self.db, digest) is None:
                continue
            selected.append(self.docs[digest].key)
            if len(selected) == 2:
                break
        return selected


def timing(samples):
    return {
        "n": len(samples),
        "medianMs": statistics.median(samples),
        "p95Ms": sorted(samples)[math.ceil(0.95 * len(samples)) - 1],
    }
