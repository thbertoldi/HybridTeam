# Where HybridTeam remembers project work

A completed run can teach the next developer how to reproduce a defect. An owner first checks the delivery. A reviewer then decides which revision of that lesson may be reused. The developer starting the next task can see the reason for a suggestion before deciding whether to include it.

## Two places to look

| Question | Local Codex pilot | Shared Kubernetes project |
| --- | --- | --- |
| What can I reuse? | A reviewed procedure (Skill) or observation (Knowledge) as optional context | An eligible, approved Case can suggest a check or influence component selection |
| Where does it live? | One private Studio state directory, including `workspace.sqlite3` and the run files | Namespaced `CatalogEntry` resources of category `Case` and `EngineeringTask` receipts in the project cluster |
| Who checks eligibility? | The Studio API running with `--lessons` and the local operator identity | The project controller checks the catalog, current review, policy and applicable component revisions |
| Who chooses? | The operator picks one reference or leaves the choice empty | The owner controls the brief. The planner can use compatible Case pins within the enabled catalog and destination grants |
| Where can I inspect it? | **Curation → Try a request**, then **Task brief → Reviewed reference** and **Delivery → Inputs** | **Cases** in Rancher, the confirmed task and its plan |

The two stores have separate approval boundaries. A local review cannot publish a Skill or turn a draft into an approved Kubernetes Case. An accepted local delivery can separately produce an [unsigned Case draft](codex-lesson.md).

## Local data flow

```mermaid
flowchart TD
    A["Delivery and local test evidence"] --> B["Verify receipt and patch"]
    B --> C["Propose procedure and finding"]
    C --> D[("SQLite · pilot_notes")]
    M["Manual draft with citation"] --> D
    E["Owner accepts exact delivery evidence"] -->|required for derived items| F["Review one revision"]
    D --> F
    F --> G[("SQLite · pilot_reviews")]
    D --> H["Check published digest, approval and source"]
    G -->|Approve or withdraw| V[("SQLite · pilot_publications")]
    V --> H
    G --> H
    H --> I["Eligible references"]
    J["Request or desired outcome"] --> K["Find matches"]
    I --> K
    K --> L["Show reason and limits"]
    L --> P{"Developer chooses"}
    P -->|One revision| R["Pin excerpt and verify again"]
    P -->|None| S["Plan without a reference"]
    R --> T["Confirmed plan"]
    S --> T
    T -->|separate run allowance| U["Codex and independent check"]
    U --> A
```

### Storage and trust

The [Studio store](../workspace/hybridteam_workspace/store.py) already opens SQLite through Python's `sqlite3` module in WAL mode. The [local launcher](../workspace/lab/codex_pilot.py) points that store at `--state`. The pilot adds four tables through [pilot_memory.py](../workspace/lab/pilot_memory.py). The memory feature adds no packages, database server, vector index, embedding model or separate service.

| Record | Responsibility |
| --- | --- |
| `pilot_tasks` | Task, owner, brief, selected revision, plan, execution receipt and assessment |
| `pilot_runs` | Claim tying an operator scope to an execution ID |
| `pilot_notes` | Item ID, integer revision, digest, document, origin, author and time. Each edit appends a revision |
| `pilot_reviews` | Approval, dismissal or withdrawal with the actor and time, keyed to the revision digest |
| `pilot_publications` | One locally published digest per item, updated in the same transaction as approval or withdrawal |
| `pilot_restores` | Original revision digest copied into a new draft, linked by the new digest |
| `runs/<task>/change.patch` | Local bytes verified against the execution receipt. A database-only copy cannot restore this evidence |

A revision digest covers the item, revision, document and origin. It detects inconsistent records within the trusted local state. Someone with write access to that directory can alter the records. Protect the whole directory as project data. Note bodies and history are readable in the database. The operator's personal Codex memories and chat logs are outside this process.

### Publication and history

The editor displays the latest saved revision and the published revision separately. Saving or dismissing a draft leaves the published digest unchanged. Approval of the latest draft replaces the digest. [Withdraw revision](studio-codex.md#withdraw-or-restore-a-revision) removes the published digest immediately, including while a later draft is open. No earlier approval becomes active. Restoring a previous revision appends a draft with its original document and origin and requires a new review. The API checks that the revision belongs to the same item and that a derived source remains eligible.

On upgrade from the original store, the pilot initializes publication records only for approvals on the latest revision of each item. Previously hidden approvals stay inactive. To reuse older text, restore it into a new draft and review it.

### Retrieval and dispatch

1. The [receipt check](../workspace/lab/pilot_lesson.py) validates the run, supplied inputs, patch and regression results. A successful check can create proposals before assessment. Reuse of a derived proposal requires acceptance covering that exact evidence and explicit approval of the published revision. Manual notes have no verified delivery link and still require review.
2. The Studio calls `POST /api/memory/suggest` with the request during clarification and the outcome when the brief opens. **Refresh references** checks an edited outcome. **Try a request** calls the same endpoint without creating a task. The lookup itself writes no history and sends no query to a provider.
3. The server restricts [ranking](../workspace/lab/pilot_recall.py) to locally published revisions with a matching approval and rechecks source eligibility before exposing a match. It looks for a file name in the title or applicability text, or at least two distinct shared terms after removing common words. It suppresses some negated requests and matches on words specific to the limits. It returns up to two eligible suggestions with the matching terms and preserves a separately selected eligible reference. **Browse all references** loads the full eligible list on demand. The body, evidence and private comments do not affect ranking.
4. The optional picker starts empty. The [planner](../workspace/lab/pilot_project.py) resolves the selected digest, pins an excerpt and recomputes the prompt hash. The review, source and plan are checked again before the [worker](../tools/codex_work.py) runs. The reference grants no permissions. Withdrawing it cannot recall an in-flight request.
5. The [input report](../workspace/hybridteam_workspace/delivery_inputs.py) distinguishes a planned excerpt, a matching recorded dispatch and a mismatch. Inclusion alone cannot establish improved quality.

## Where this design stops

The current lookup scans eligible local revisions. Literal terms can miss paraphrases or suggest an irrelevant match. The operator may ignore the suggestions and manually choose another eligible revision. For a multi-user service, the outstanding questions are project-scoped authorization, concurrent review, retention and recovery. Test retrieval against representative engineering tasks before introducing a semantic index. Any future search index should return candidate IDs for an independent authorization and revision check.

The Kubernetes paths are [Case intake](../charts/hybridteam-catalog/files/case_intake.py) and [executor adaptation](../charts/hybridteam-catalog/files/adaptation.py). The [architecture overview](architecture.md#organizational-memory-and-cases) describes the target workflow. The [local pilot guide](studio-codex.md#curate-skills-and-knowledge-locally) explains how to run the current implementation.

## Production options under consideration

**Recommendation for a shared service.** Keep the single-operator pilot small. For multiple Studio replicas, evaluate PostgreSQL for transactional task and review state, with the Kubernetes catalog retaining its existing project authority. Store bulky artifacts under controlled object keys, with checksums and retention metadata in the transaction store. Keep one authoritative approval record per revision. Search results identify candidates only. Enforce project identity, current permission, review and evidence freshness before disclosure and again at dispatch.

| Operation in HybridTeam | Starting point | When to change |
| --- | --- | --- |
| One local operator, infrequent writes | SQLite on storage with local filesystem semantics. [WAL](https://www.sqlite.org/wal.html) allows concurrent reads and one writer per database. | Multiple writers or independently scheduled writers on different nodes favor a [client/server database](https://www.sqlite.org/whentouse.html). A PVC alone does not supply coordination or failover. [ReadWriteOnce](https://kubernetes.io/docs/concepts/storage/persistent-volumes/#access-modes) restricts a volume to one node. Multiple pods on that node can still mount it. |
| Claim a run exactly once per allowance, revise a grant, approve or withdraw a specific revision | PostgreSQL transactions, unique constraints and conditional updates with [concurrency control](https://www.postgresql.org/docs/current/mvcc-intro.html). | Test concurrent claims, stale approvals, tenant isolation, backup restoration and failover. A database commit cannot guarantee exactly one external call after an interrupted acknowledgement. |
| Find a regression by symbol, test name or error text | Exact indexed fields for identifiers and [full-text search with GIN](https://www.postgresql.org/docs/current/textsearch-indexes.html) for prose. | Add a semantic candidate source if relevant paraphrases or translations are missed. |
| Find a similar Case described in different words | Pilot [pgvector with lexical search](https://github.com/pgvector/pgvector#hybrid-search) in the same database. Embed reviewed, scoped text with a recorded embedding model revision. | Consider a dedicated vector service only if filtered recall, indexing throughput or search latency justify an extra service, synchronization and deletion path. |
| Identify the PRs linked to a withdrawn skill revision | Store explicit task, run, component, decision and PR edges. Use joins and [recursive queries](https://www.postgresql.org/docs/current/queries-with.html) for dependency paths. | Evaluate a graph projection if [variable-depth traversal](https://neo4j.com/docs/cypher-manual/current/patterns/variable-length-paths/) dominates the workload and measured queries miss the target. A planned skill and a delivered skill need different edges. |

A production migration would also have to address the local launcher's exclusive state lock, session reset on startup, single-process dispatch and local patch storage. Sharing the SQLite file among replicas would leave those assumptions intact. The project has adopted no new storage dependency.

### What to measure

Run `(cd workspace && .venv/bin/python -B -m lab.benchmark_memory)` in a prepared checkout. The [probe](../workspace/lab/benchmark_memory.py) creates a disposable WAL database, checks a second writer with a deliberately short timeout and loads 100, 1,000 and 5,000 synthetic approved manual notes. Two notes match. It reports the median of 11 measured lookups after one warm-up, application SQL calls, and compact JSON bytes. The timing includes candidate matching and serialization. It excludes HTTP, model calls, derived delivery verification and production storage. One query scans published revisions and their matching approvals. Each candidate that reaches the eligibility check needs a separate lookup. The text scan is still linear. More blocked candidates or evidence-backed records can require additional checks.

The [retrieval trial](retrieval-trial.md) compared the current lookup with PostgreSQL text, pgvector and hybrid search on 26 synthetic references. The multilingual encoder helped Portuguese requests. The next experiment should try a semantic fallback when the existing search returns nothing, with new tasks and an independent assessment. Concurrent writes, transaction recovery and multi-hop impact queries need separate tests.

The probe also tries five phrasings against a single synthetic English note about reporting token usage by verdict. The initial implementation found the literal request, missed an English paraphrase and a Portuguese equivalent, rejected “pricing” as out of scope and incorrectly suggested the note for “prices”. The trial keeps these regression cases separate from the relevance scores.
