# Finding useful project memory before a run

**Recommendation for the next pilot.** Keep the local Studio lookup. Test a multilingual fallback for optional references when it returns nothing. The [bilingual challenge](#bilingual-concurrency-challenge) found four additional relevant references this way, but every method returned suggestions for some explicitly excluded work. Check applicability with the project owner before use. Decide how to store shared transactions separately from how to find related work.

In the December 24, 2026 local experiment, a multilingual encoder recovered eight Portuguese requests that the existing search missed. Both methods found all 15 literal targets and only one of 13 English paraphrases each. Combining the full-text and vector lists found the most relevant items but also offered an unrelated item on 15 of 63 requests. The current Studio behavior and its dependencies are unchanged.

## What was compared

The [26 synthetic English instructions and observations](../workspace/lab/retrieval/library.tsv) are manual Skill and Knowledge revisions. They have synthetic review records in a fresh [Studio store](project-memory.md). None represents an actual person's approval. The [92 requests](../workspace/lab/retrieval/queries.tsv) were labeled before measuring scores. The target references of the three splits are disjoint. All 26 documents remain searchable in every split.

- **24 calibration requests** select one cutoff per PostgreSQL method by maximum F1, then precision, then the stricter cutoff. This run used 0.16666667 for text and about 0.84701342 cosine similarity for vectors.
- **63 evaluation requests** include 43 with one target, four with two and 16 where the correct response is silence. This is a small, constructed set. Its labels have no independent human validation.
- **Five regression requests** revisit token reporting. They are excluded from calibration and the quality table.

| Method | How it finds candidates |
| --- | --- |
| Current | Calls [Studio lookup](../workspace/lab/pilot_memory.py) and its [file and shared-term matcher](../workspace/lab/pilot_recall.py) over SQLite. |
| Text | PostgreSQL [full-text search](https://www.postgresql.org/docs/16/textsearch-controls.html) with English stemming, an OR query over distinct terms, a GIN index and `ts_rank_cd` with normalization 32. PostgreSQL chooses the query plan. |
| Vector | Local CPU [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx), 384 dimensions, query and passage prefixes, attention-mask mean pooling and L2 normalization. [pgvector](https://github.com/pgvector/pgvector#querying) performs exact cosine search without an approximate index. |
| Hybrid | Reciprocal rank fusion of the two independently filtered PostgreSQL lists. Each rank starts at 1 and contributes `1 / (60 + rank)`. A digest breaks ties. |

All methods search title and applicability only. The PostgreSQL variants use temporary copies restricted to current, approved rows in the synthetic project. They take up to 20 candidates per method, apply the same literal exception and English negation rules as Studio, and recheck the revision against the Studio store before returning up to two matches. Ranking has no access to relevance labels, note bodies, raw evidence or a user's private memory. These are end-to-end lookup strategies with different ranking rules. The database engine alone cannot explain the differences.

## Relevance on the 63 evaluation requests

Each correct request–revision pair counts once. Precision divides correct offers by all offers. Recall divides them by 51 expected pairs. First counts requests where the top result was relevant. An unwanted offer means at least one suggestion on a request that should receive none.

| Method | Correct / offered | Precision | Recall | F1 | First / 47 | Unwanted / 16 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 21 / 23 | 91.3% | 41.2% | 56.8% | 19 | 1 |
| Text | 25 / 36 | 69.4% | 49.0% | 57.5% | 21 | 2 |
| Vector | 29 / 33 | 87.9% | 56.9% | 69.0% | 27 | 1 |
| Hybrid | 32 / 47 | 68.1% | 62.7% | 65.3% | 27 | 3 |

| Requested work | Expected pairs | Current hits | Text hits | Vector hits | Hybrid hits |
| --- | ---: | ---: | ---: | ---: | ---: |
| Literal English, including a file name | 15 | 15 | 14 | 15 | 15 |
| English paraphrase | 13 | 1 | 2 | 1 | 3 |
| Portuguese | 15 | 0 | 3 | 8 | 8 |
| Two useful references | 8 | 5 | 6 | 5 | 6 |

For “Comparar capturas de tela da interface antes e depois da alteração”, vector and hybrid offered the screenshot comparison Skill. For “Fix headers.py.”, vector found the right Skill and added an irrelevant Helm rollback. “Replace our sprint retrospective template.” incorrectly retrieved advice on preserving edits after an issue changes. The common English negation filter can also reject valid work such as preventing a job from being started twice.

**Exploratory follow-up.** After inspecting the results, we replayed `row["current"] or row["vector"]` on the saved rankings. Current returned nothing 42 times. The fallback added nine correct offers and one wrong one, for 30/33 precision (90.9%) and 30/51 recall (58.8%). This hypothesis came from the same sample. The December 28 challenge below tests it on fresh requests. Paying for a linear scan first retains its cost at scale.

## Effect on the executor

All four approaches recovered the token-reporting example in the literal request. Text, vector and hybrid also found the Portuguese equivalent. All missed “Break down model consumption by the owner's acceptance decision.” All suppressed “pricing” and all incorrectly offered the reference for “prices”.

For each of the three relevant requests, the harness called [Studio composition](../workspace/lab/pilot_project.py) twice with the [same scoped task](examples/studio-codex.json). One plan had no reference. The other explicitly selected the correct digest, even when the search had missed it. In all three pairs, the reference added 540 UTF-8 bytes and changed only `memoryReference`, `promptSha256` and `fingerprint`. The `codex-patch-author` profile and its five components stayed fixed. There was no change to grants or executable skills.

With the index intentionally left stale, withdrawing the revision removed it from every suggestion list. A new attempt to compose the plan with that digest raised HTTP 409. Matching copies from another project, an unapproved revision and a superseded revision did not escape the SQL filters. This tests a local authorization check in one transaction. The bilingual challenge below adds independent readers and a separate writer.

No coding agent ran. No delivery was evaluated. These checks establish that the excerpt reaches the prepared prompt and that the fixed execution scope holds. They cannot establish an improvement in agent selection, patch quality, productivity or operating cost.

## Time and resources

One local run used an Intel Core Ultra 7 165H, Python 3.12.8, PostgreSQL 16.14 and pgvector 0.8.5 over a private Unix socket. The ONNX CPU session used three intra-op threads, one inter-op thread and [disabled thread spinning](https://onnxruntime.ai/docs/performance/tune-performance/threading.html). The final replay kept the same 92 rankings as the initial run. Timing is machine-specific.

| Method | 26 records, 63 evaluation requests × 3, median / p95 | Same four probes × 5, 26 records, median | Same probes, 5,000 records, median / p95 | Mean client CPU per lookup, 5,000 |
| --- | ---: | ---: | ---: | ---: |
| Current | 0.55 / 0.81 ms | 0.56 ms | 86.54 / 94.58 ms | 88.35 ms |
| Text | 0.32 / 0.59 ms | 0.31 ms | 2.59 / 3.06 ms | 0.29 ms |
| Vector | 9.96 / 15.37 ms | 8.97 ms | 11.85 / 14.31 ms | 16.98 ms |
| Hybrid | 10.07 / 16.68 ms | 9.32 ms | 13.60 / 16.68 ms | 16.06 ms |

The paired probes cover token reporting, modal focus, database restore and pagination. The 4,974 added records are highly similar release policies. Their purpose is to exercise lookup work. They cannot represent the relevance distribution of a real organization. Each trial interleaves warm, sequential requests in a seeded order and rejects inconsistent repeat rankings. The times include local encoding when needed and the authoritative recheck. They exclude HTTP, response serialization, remote network latency and concurrent writers. Client CPU includes inference threads and excludes the PostgreSQL server. These are not transaction throughput or failover measurements.

The two model artifacts occupy about 465 MiB. Verification and loading took 2.43 s. Encoding the added records took 28.96 s wall time and 80.26 s of process CPU. Loading them into SQL and analyzing the table took 1.03 s. The final PostgreSQL projection occupied 12,181,504 bytes including indexes, with 7,720,000 bytes of vector values and a 1,220,608-byte GIN index. At 5,000 records, generating one query vector averaged 6.93 ms of the vector path's 11.81 ms mean elapsed time. There was no hosted inference or API bill. Total server CPU, peak memory, network and production cost remain unmeasured.

## Bilingual concurrency challenge

On December 28, 2026, the [concurrent trial](../workspace/lab/retrieval/load.py) calibrated on the original 26 documents and 24 calibration requests. Both cutoffs matched the original run. It then added [eight new English revisions](../workspace/lab/retrieval/additions.tsv) and evaluated only [40 new requests](../workspace/lab/retrieval/challenge.tsv). Each of four task families has five requests in each language covering direct wording, a paraphrase, two valid references, an explicit exception and an unrelated request. These paired, synthetic labels have no independent review.

**Fallback** calls vector search only after the current lookup returns nothing. **Rerank** reorders the gated hybrid union using cosine scores from the same top 20 vector candidates after exclusions. Ties retain fusion order, with missing scores last. This tests a second ordering rule without another encoder or service.

| Method | Correct / offered | Precision | Recall / 32 | Hits PT / 16 | Hits EN / 16 | First / 24 | Unwanted / 16 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Current | 16 / 23 | 69.6% | 50.0% | 4 | 12 | 12 | 4 |
| Text | 23 / 41 | 56.1% | 71.9% | 10 | 13 | 16 | 7 |
| Vector | 22 / 30 | 73.3% | 68.8% | 10 | 12 | 16 | 4 |
| Hybrid | 25 / 44 | 56.8% | 78.1% | 12 | 13 | 17 | 7 |
| Fallback | 20 / 27 | 74.1% | 62.5% | 7 | 13 | 16 | 4 |
| Rerank | 25 / 44 | 56.8% | 78.1% | 12 | 13 | 17 | 7 |

All methods stayed silent on the eight unrelated requests. They failed on four or seven of the eight exceptions. For example, all six offered polling guidance when asked about mobile devices in Portuguese, despite an English exception for mobile devices. Fallback called vector search on 24 of 40 requests, gaining three Portuguese hits and one English hit without adding a wrong offer. Reranking changed two lists and left aggregate quality unchanged. No method recovered more than one of eight paraphrases.

The table reports a local replay on 34 approved revisions. Each method ran in a separate batch of 120 warm lookups in a seeded order, with 60 in each language. One and four readers used separate connections to SQLite and PostgreSQL, sharing a single local encoder and an unlogged projection in the disposable database. Every repeat had to match the untimed rankings. p95 uses the nearest rank. Client CPU divides total process CPU time over the batch by the lookup count and excludes PostgreSQL, connection setup and model loading.

| Method | p95 in ms, 1 reader | p95 in ms, 4 readers | PT / EN p95 in ms, 4 readers | Mean client CPU ms per lookup, 4 readers |
| --- | ---: | ---: | ---: | ---: |
| Current | 0.89 | 4.57 | 4.04 / 4.75 | 1.29 |
| Text | 0.50 | 1.62 | 1.70 / 1.55 | 0.29 |
| Vector | 12.60 | 21.53 | 22.94 / 20.69 | 24.06 |
| Hybrid | 15.40 | 23.09 | 23.66 / 21.21 | 24.49 |
| Fallback | 12.06 | 21.05 | 22.13 / 20.30 | 14.67 |
| Rerank | 12.40 | 23.53 | 24.38 / 21.72 | 24.52 |

Two runs agreed on all rankings and controls. Four-reader vector p95 varied from 21.53 to 27.32 ms. These small batches measure local lookup cost. They cannot predict production capacity or cost per accepted delivery. No hosted inference ran.

**Withdrawal under load.** After timing, all four readers found the token-reporting reference by every method and paused with previously ranked vector digests. A separate SQLite writer committed a withdrawal while the shared SQL projection still marked the revision approved and current. Each reader rejected the held digest on recheck, omitted it on six fresh lookups and received HTTP 409 from the reference check. This tests reads after a committed withdrawal. Reads that keep an older snapshot, distributed caches, tenant authentication and races between final checks and dispatch remain untested.

## Reproduce locally

Use a full Git checkout including the base commit in [the task scope](examples/studio-codex.json), Linux with rootless Podman, Helm, Git, curl, uv and Python 3.12. Run from the repository root. Downloads are public. The [launcher](../workspace/lab/retrieval/run.sh) uses the pinned local image, a private socket, no container networking and a disposable database. The [encoder](../workspace/lab/retrieval/encoder.py) checks both artifact digests before loading. The current Studio environment and cluster are unnecessary.

```bash
set -eu
umask 077
trial=$(mktemp -d)
uv venv --python 3.12 "$trial/env"
uv export --locked --no-dev --no-emit-project --directory workspace --format requirements.txt > "$trial/studio.txt"
uv pip install --python "$trial/env/bin/python" -r "$trial/studio.txt" -r workspace/lab/retrieval/requirements.txt
podman pull docker.io/pgvector/pgvector@sha256:1d533553fefe4f12e5d80c7b80622ba0c382abb5758856f52983d8789179f0fb
mkdir "$trial/model"
base=https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx
for file in tokenizer.json model.onnx
do
    curl --fail --location --retry 2 --output "$trial/model/$file" "$base/$file"
done
STUDIO_PYTHON="$trial/env/bin/python" bash workspace/lab/retrieval/run.sh "$trial/model" --scale 5000 > "$trial/results.json"
echo "$trial/results.json"
```

Omit `--scale 5000` to skip the optional load probe. Inspect `results` for each returned reference, `evaluation` and `groups` for [scoring](../workspace/lab/retrieval/scoring.py), `controls` for revocation, `plans` for paired prompts, and `latency` and `scale` for timings. The JSON includes input digests and the encoder revision.

Run the bilingual comparison separately with 2 to 8 readers. This mode also measures one reader and checks withdrawal after all timed lookups.

```bash
STUDIO_PYTHON="$trial/env/bin/python" bash workspace/lab/retrieval/run.sh "$trial/model" --concurrent 4 > "$trial/concurrent.json"
```

Inspect `groups` by language, family and request kind, `latency` by reader count and method, and `controls.withdrawal` per reader. Remove the temporary environment and model after retaining the results.

## Next decision

The [follow-up delivery trial](delivery-trial.md) tested the first returned reference with the local coding executor. It recorded nine real proposals across three new tasks, including technical checks and a separate integration exercise.

Collect new, independently labeled tasks in both languages. Compare the existing search with a fallback on empty results. Include explicit refusals, changed permissions, multiple valid references and requests that mention a file. Preserve the owner's right to decline. Measure acceptance without rework, harmful suggestions, time and tokens per accepted delivery, alongside retrieval quality. Any disclosure after a withdrawal or across projects should stop that trial. Test a shared transactional store separately with competing writers and a restore exercise.
