# Find related work in Portuguese and English

In **Task studio**, type a request before starting a task. A search sends the text to `POST /api/experience/search` and returns up to five comparisons. It leaves the brief and agent configuration unchanged.

- **Find similar deliveries** in the local pilot searches prior tasks with a receipt, including work awaiting review. The search service receives the first 512 characters of the request as a title and the intended outcome as context. Inspect the verdict on each match. A pending delivery cannot become a reviewed reference through this search.
- **Find reviewed Cases** in managed Studio searches the active project's reviewed catalog entries. The caller must have list and get permissions, and Studio checks the project review policy before and after ranking. It fetches each proposed entry again and drops changed or withdrawn records.

For approved local references, try a request in **Curation**, then inspect each suggestion's scope, exception and citation. For example, “Comparar consumo de tokens por parecer” can find “Token usage by verdict”. An explicit exception for pricing can suppress a similar request about prices. Search leaves the choice empty. A person can select one available reference or proceed without one.

The [memory guide](project-memory.md) describes approval, withdrawal, planning and dispatch. This guide covers the shared search contract and how to operate one internal service per project.

## Ranking and abstention

The [client](../workspace/hybridteam_workspace/retrieval.py) and [service](../workspace/hybridteam_workspace/retrieval_service.py) apply the same policy, `retrieval-v1`.

1. Discard recognized negated requests, insufficient context, conflicting file names and literal exceptions. If a matching file or at least two shared terms identify an excluded subject, withhold suggestions for that request.
2. Prefer an exact file name. Otherwise require two distinct shared terms in the title and applicability text after removing common words. A small bilingual vocabulary helps with terms such as *consumo* and *usage*. The explanation quotes terms from the approved text.
3. With an encoder, break lexical ties by cosine similarity. Require a second suggestion to clear the model cutoff unless it matches the requested file. If no lexical candidates qualify, return at most one semantic suggestion at or above the cutoff. Abstain if two qualifying semantic results differ by at most 0.01 or if the top choices have indistinguishable public scopes.
4. Revalidate every returned digest against the project store. Only that store can return the excerpt, source citation and reviewed revision to an authorized user.

The cosine score measures proximity to the title and applicability text. It cannot establish correctness, permission or applicability. The rules can miss a condition expressed in another language, for example “determinação judicial” in a request when a limit says “legal holds”. Inspect the exception and relevant evidence. A newly approved revision, withdrawal or change to the source can invalidate an earlier choice.

## Run a private service

For Kubernetes, follow the [optional project chart](../deploy/retrieval/README.md). Configure the Studio client separately with the same namespace and a reference to the project credential. The chart also supports a read-only model volume.

Use the workspace environment with Python 3.12 or later. The Studio client uses the standard library. The FastAPI service accepts one project identifier and a distinct bearer credential per deployment. Inject the secret from the operator's secret store. Do not put it in a URL, public browser configuration or request log.

| Environment variable | Process | Purpose |
| --- | --- | --- |
| `HYBRIDTEAM_RETRIEVAL_PROJECT` | Both | Match the trusted project identity exactly. Studio uses the managed namespace or the project in the local scope file. |
| `HYBRIDTEAM_RETRIEVAL_TOKEN` | Both | Same private credential of 32–512 visible ASCII characters. |
| `HYBRIDTEAM_RETRIEVAL_URL` | Client | Origin of the private service, e.g. `http://127.0.0.1:8080`. |
| `HYBRIDTEAM_RETRIEVAL_TIMEOUT` | Client | Socket timeout in seconds, default 5, maximum 120. For long documents on CPU, start with 30 and measure cold requests. |
| `HYBRIDTEAM_RETRIEVAL_MODEL` | Service and optionally client | Use `BAAI/bge-m3` or `intfloat/multilingual-e5-small` locally. For an internal embedding endpoint use the served BGE-M3 name. A configured client checks the model identity. |
| `HYBRIDTEAM_RETRIEVAL_MODEL_REVISION` | Service and optionally client | Required deployment revision with an embedding endpoint. A local revision must match the pinned artifacts. A configured client checks the returned revision. |
| `HYBRIDTEAM_RETRIEVAL_MIN_SCORE` | Both | Cosine cutoff. Initial values are 0.625 for BGE-M3 and 0.84701342 for E5. The client verifies that each score supports the reported method. Measure on independent requests before changing the cutoff on both ends. |

Choose one of these backends.

- **Local CPU.** Set `HYBRIDTEAM_RETRIEVAL_MODEL_DIR` to a read-only directory. For [BGE-M3](https://huggingface.co/BAAI/bge-m3/tree/5617a9f61b028005a4858fdac845db406aefb181/onnx) set the model name explicitly and provide `model.onnx`, `model.onnx_data` and `tokenizer.json`. For [multilingual E5](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx) provide `model.onnx` and `tokenizer.json`. The [local encoder](../workspace/hybridteam_workspace/retrieval_encoder.py) checks artifact hashes at startup. It uses the exported BGE sentence vector or E5 query and passage prefixes with masked mean pooling. Inputs over 512 tokens are split and recombined by character count so the final part contributes. The local path needs NumPy 2.2.6, ONNX Runtime 1.22.1 and tokenizers 0.22.2 in the service environment.
- **Internal embedding endpoint.** Set `HYBRIDTEAM_RETRIEVAL_EMBEDDINGS_URL` to the full operator-controlled [embeddings endpoint](https://docs.vllm.ai/en/stable/models/pooling_models/embed/) ending in `/v1/embeddings`. Optionally supply its own `HYBRIDTEAM_RETRIEVAL_EMBEDDINGS_TOKEN`. The endpoint receives the query and eligible title plus applicability, and must return one finite 1,024-dimensional BGE vector per input. Verify the deployment revision independently. The protocol confirms the served model name only.

From `workspace/`, start the configured service.

```sh
python -m uvicorn hybridteam_workspace.retrieval_service:app --host 127.0.0.1 --port 8080 --no-access-log
```

Check `GET /healthz` for process readiness. Exercise an authenticated search to check actual model operation. Both internal connections accept loopback hosts and Kubernetes names ending in `.svc` or `.svc.cluster.local`. Protect inter-pod traffic with authenticated encryption and restrict ingress to the project caller. Neither connection follows redirects or discovers proxies from the environment.

## Request and evidence

Studio sends `POST /api/memory/suggest` with `text`, optional `selected` digest and optional `explain: true`. The existing `references` and `suggestions` remain available. With explanations enabled, `retrieval` includes the version, mode, model, revision, degradation and reason. Each offer includes `terms` and a `match` with rank, method, cosine score when available and reviewed citation. A selected revision can remain available separately from the ranking.

The private transport uses `POST /v1/search` with `Authorization: Bearer` and JSON. Submit only records visible to the caller. Include `project`, `query` (1–8,000 characters), `documents` and `limit` (1–20). Only an explicit comparison can also include `"purpose": "explore"`. With the default BGE-M3 configuration this lowers the semantic threshold from 0.625 to 0.525 for discovery. Studio labels weaker semantic matches as possible connections. Reviewed reference suggestions keep their original threshold. Setting `HYBRIDTEAM_RETRIEVAL_MIN_SCORE` on both ends overrides both defaults.

Each document contains exactly its SHA-256 `digest`, `title` (up to 512 characters), `applies` and `exception` (each up to 4,096). The total request is limited to 16 MiB. Exclude note bodies, provenance records, private comments and raw execution evidence. The service returns only ranking metadata and digest matches. Studio resolves the matches in a fresh transaction after the request.

| Condition | Behavior |
| --- | --- |
| No service configured | Local lexical search, `not_configured`. |
| Connection error, timeout, 429 or server error | Local lexical search, `service_unavailable`. |
| Encoder fails or supplies invalid vectors | Service returns lexical results, `model_unavailable`. |
| Project or credential mismatch, unexpected revision or malformed response | No suggestions. Check configuration and restart the affected process. |
| No eligible candidates, scope conflict or ambiguous ranking | No suggestions. Clarify the request or inspect the approved references. |

## Operating limits

The service keeps up to 8,192 passage vectors in process memory per worker. It keys them by revision digest and passage hash. Queries and raw text stay out of the cache. A withdrawn vector can remain until eviction or restart, but only the newly supplied eligible set participates in each exact scan. Restart workers to clear the cache. For larger collections, measure projection size, cold indexing and concurrent latency before adopting a persistent [pgvector index](https://github.com/pgvector/pgvector#filtering). Preserving authorization and withdrawal across a persistent index requires a separate reconciliation strategy.

Run `python -m unittest discover -s tests -p test_project_retrieval.py` from `workspace/` for the [contract and withdrawal tests](../workspace/tests/test_project_retrieval.py). They use deterministic vectors to isolate authorization, ranking and failure behavior. They do not measure real-world relevance.
