"""Private, stateless search over an authorized project snapshot."""

import asyncio
import hashlib
import hmac
import json
import math
import os
import re
import threading
from array import array
from collections import OrderedDict
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request

from . import retrieval_encoder
from .retrieval import (
    ENV,
    MAX_BYTES,
    PROJECT,
    candidates,
    cutoff,
    exploration_cutoff,
    rank,
    result,
)


class ProjectIndex:
    """Keep passage vectors, never queries, text or publication state. The caller supplies the allowlist."""

    def __init__(self, encoder, threshold):
        if not 0 < threshold <= 1:
            raise ValueError("Invalid similarity threshold.")
        self.encoder, self.threshold = encoder, threshold
        self.vectors = OrderedDict()
        self.lock = threading.Lock()

    def encode(self, texts, *, query=False):
        try:
            vectors = self.encoder.encode(texts, query=query)
        except Exception as exc:
            # Native and HTTP encoder errors may contain the input. Keep them off the response.
            raise ValueError("Embedding unavailable.") from exc
        if len(vectors) != len(texts):
            raise ValueError("Missing embedding.")
        normalized = []
        for v in vectors:
            if (len(v) != self.encoder.dimensions or any(type(x) not in (int, float) for x in v)):
                raise ValueError("Invalid embedding dimensions or values.")
            norm = math.sqrt(math.sumprod(v, v))
            if not math.isfinite(norm) or norm <= 0:
                raise ValueError("Invalid embedding norm.")
            normalized.append(array("f", (x / norm for x in v)))
        return normalized

    def scores(self, query, eligible):
        # A changed public passage cannot borrow a cached vector, even if its digest was copied.
        passages = {digest: c.passage for digest, c in eligible.items()}
        keys = {digest: (digest, hashlib.sha256(text.encode()).digest()) for digest, text in passages.items()}
        with self.lock:
            target = self.encode([query], query=True)[0]
            scores, missing = {}, []
            for digest, key in keys.items():
                if key in self.vectors:
                    self.vectors.move_to_end(key)
                    scores[digest] = math.sumprod(target, self.vectors[key])
                else:
                    missing.append(digest)
            for start in range(0, len(missing), 16):
                batch = missing[start:start + 16]
                vectors = self.encode([passages[d] for d in batch])
                for digest, vector in zip(batch, vectors, strict=True):
                    self.vectors[keys[digest]] = vector
                    if len(self.vectors) > 8192:
                        self.vectors.popitem(last=False)
                    scores[digest] = math.sumprod(target, vector)
        return {d: max(-1.0, min(1.0, score)) for d, score in scores.items()}

    def search(self, query, documents, limit, explore=False):
        eligible, reason = candidates(query, documents, limit)
        if reason:
            return result(reason)
        try:
            scores = self.scores(query, eligible)
        except (ValueError, TypeError, OverflowError):
            return rank(eligible, limit, fallback="model_unavailable")
        threshold = exploration_cutoff(self.encoder.name, self.threshold) if explore else self.threshold
        return rank(eligible, limit, scores=scores, threshold=threshold,
                    model=self.encoder.name, revision=self.encoder.revision)


def create_app(encoder=None):
    @asynccontextmanager
    async def lifespan(api):
        project = os.getenv(ENV + "PROJECT", "")
        token = os.getenv(ENV + "TOKEN", "")
        if not PROJECT.fullmatch(project) or not re.fullmatch(r"[!-~]{32,512}", token):
            raise ValueError("Configure a project and a private bearer credential.")
        backend = encoder or retrieval_encoder.configured()
        api.state.index = ProjectIndex(backend, cutoff(backend.name))
        api.state.project, api.state.auth = project, ("Bearer " + token).encode()
        yield

    api = FastAPI(lifespan=lifespan, openapi_url=None)

    @api.get("/healthz")
    def health():
        return {"status": "ok"}

    @api.post("/v1/search")
    async def search_project(request: Request):
        credentials = request.headers.getlist("authorization")
        if len(credentials) != 1 or not hmac.compare_digest(credentials[0].encode(), api.state.auth):
            raise HTTPException(401, "Authentication required.")
        if request.headers.get("content-type", "").split(";")[0] != "application/json":
            raise HTTPException(415, "Expected JSON.")
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_BYTES:
                raise HTTPException(413, "Search request too large.")
            raw.extend(chunk)
        try:
            data = json.loads(raw)
            explore = isinstance(data, dict) and data.get("purpose") == "explore"
            if explore:
                del data["purpose"]
            if not isinstance(data, dict) or set(data) != {"project", "query", "documents", "limit"}:
                raise ValueError("Invalid envelope.")
            if data["project"] != api.state.project:
                raise HTTPException(403, "Invalid project.")
            return await asyncio.to_thread(api.state.index.search, data["query"], data["documents"], data["limit"], explore)
        except (ValueError, TypeError, RecursionError) as exc:
            raise HTTPException(422, "Invalid search request.") from exc

    return api


app = create_app()
