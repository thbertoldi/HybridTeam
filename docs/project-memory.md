# Curate and reuse project experience

A completed run can teach the next developer how to reproduce a defect. An owner can inspect a proposal before assessing the delivery. Reuse of a derived reference requires both acceptance of the delivery and approval of that revision. The developer starting the next task can see the reason for a suggestion before deciding whether to include it.

## Two places to look

| Question | Local Codex pilot | Shared Kubernetes project |
| --- | --- | --- |
| What can I reuse? | A reviewed procedure (Skill) or observation (Knowledge) as optional context | An eligible, approved Case can suggest a check or influence component selection |
| Where does it live? | One private Studio state directory, including `workspace.sqlite3` and the run files | Namespaced `CatalogEntry` resources of category `Case` and `EngineeringTask` receipts in the project cluster |
| Who checks eligibility? | The Studio API running with `--lessons` and the local operator identity | The project controller checks the catalog, current review, policy and applicable component revisions |
| Who chooses? | The operator picks one reference or leaves the choice empty | The owner controls the brief. The planner can use compatible Case pins within the enabled catalog and destination grants |
| Where can I inspect it? | **Curation → Try a request**, then **Task brief → Reviewed reference** and **Delivery → Inputs** | **Cases** in Rancher, the confirmed task and its plan |

The two stores have separate approval boundaries. A local review cannot publish a Skill in the shared catalog or turn a draft into an approved Kubernetes Case. An accepted local code delivery can separately produce an [unsigned Case draft](codex-lesson.md).

## Local data flow

```mermaid
flowchart TD
  accTitle: Local review and reuse
  accDescr: A verified delivery may produce a draft before the owner decides. Reuse of a derived draft requires the owner's acceptance of that evidence and approval of the revision. The operator chooses whether to include an eligible reference.
  Delivery["Verified delivery"] --> Draft["Propose a skill or finding"]
  Delivery --> Accepted["Owner accepts the evidence"]
  Draft --> Review["Decide on local reuse"]
  Accepted -->|required for derived items| Review
  Manual["Manual draft with a citation"] --> Review
  Review -->|approve| Published["Publish one local revision"]
  Published --> Eligible["Check revision, approval and source"]
  Published -->|withdraw| Unavailable["Remove from eligible references"]
  Request["New request"] --> Search["Find applicable references"]
  Eligible --> Search
  Search --> Choose{"Operator's choice"}
  Choose -->|one| Pin["Pin the excerpt and recheck it"]
  Choose -->|none| Plan["Review the task plan"]
  Pin --> Plan
```

### Storage and trust

The [Studio store](../workspace/hybridteam_workspace/store.py) opens SQLite through Python's `sqlite3` module in WAL mode. The [local launcher](../workspace/lab/codex_pilot.py) points that store at `--state`. The [pilot memory module](../workspace/lab/pilot_memory.py) manages revisions and reviews. Lexical search runs in process. The optional [bilingual search service](project-retrieval.md) keeps a bounded cache of passage vectors. Publication and withdrawal remain in the project store.

| Record | Responsibility |
| --- | --- |
| `pilot_tasks` | Task, owner, brief, selected revision, plan, execution receipt and assessment |
| `pilot_runs` | Claim tying an operator scope to an execution ID |
| `pilot_intake` and `pilot_learning` | Claims for optional [elicitation](elicitation.md) and [learning](codex-learning.md) calls, kept separate from execution |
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

1. Studio [separates the execution from review attachments](../workspace/lab/pilot_evidence.py) and [checks its origin](../workspace/lab/pilot_memory.py). A code proposal binds the patch and regression results. A document binds the delivered text. The assessment covers the complete evidence revision. A successful check can create proposals before assessment. Reuse of a derived proposal requires acceptance covering that exact evidence and explicit approval of the published revision. Manual notes have no verified delivery link and still require review.
2. The Studio calls `POST /api/memory/suggest` with the request during clarification and the outcome when the brief opens. **Refresh references** checks an edited outcome. **Try a request** calls the same endpoint without creating a task. The lookup writes no history. With semantic search enabled, the project service receives the query and the eligible titles, applicability text, exceptions and revision digests.
3. Before [ranking](../workspace/hybridteam_workspace/retrieval.py), the server checks the publication, approval, revision digest and source. After ranking it repeats these checks in a fresh transaction, so a withdrawal during the lookup can remove a suggestion. Up to two references appear. With `explain: true` the response includes the retrieval mode, matched terms, any cosine score and the reviewed source citation. The body, evidence and private comments stay out of the search request. **Browse all references** loads eligible revisions on demand. An eligible manual choice remains separate from the suggestions.
4. The optional picker starts empty. The [planner](../workspace/lab/pilot_project.py) resolves the selected digest, pins an excerpt and recomputes the prompt hash. The review, source and plan are checked again before dispatch. The reference grants no permissions. Withdrawing it cannot recall an in-flight request.
5. The [input report](../workspace/hybridteam_workspace/delivery_inputs.py) distinguishes a planned excerpt, a matching recorded dispatch and a mismatch. Inclusion alone cannot establish improved quality.

## Where this design stops

Search still scans eligible revisions. Synonyms, conflicting conditions and exceptions in a different language can be missed. Inspect **Limits** and the source before choosing any suggestion. The operator may ignore the suggestions and manually choose another eligible revision. Use one local operator and one state directory per private project. Protect both the directory and any [external capture storage](artifact-storage.md). Expired captures can prevent verification of a source delivery.

The Kubernetes paths are [Case intake](../charts/hybridteam-catalog/files/case_intake.py) and [executor adaptation](../charts/hybridteam-catalog/files/adaptation.py). The [architecture overview](architecture.md#organizational-memory-and-cases) describes the managed workflow. The [local pilot guide](studio-codex.md#curate-skills-and-knowledge-locally) explains how to run the current implementation.

## Check lookup behavior

Run `(cd workspace && .venv/bin/python -B -m lab.benchmark_memory)` in a prepared checkout. The [probe](../workspace/lab/benchmark_memory.py) creates a disposable WAL database, checks a second writer with a deliberately short timeout and loads 100, 1,000 and 5,000 synthetic approved manual notes. Two notes match. It reports the median of 11 measured lookups after one warm-up, application SQL calls, and compact JSON bytes. The timing includes candidate matching and serialization. It excludes HTTP, model calls, derived delivery verification and production storage. One query scans published revisions and their matching approvals. Each candidate that reaches the eligibility check needs a separate lookup. The text scan is still linear. More blocked candidates or evidence-backed records can require additional checks.

Compare [search and delivery checks](retrieval-trial.md) on synthetic inputs. The lookup probe and ranking tests cannot establish a reduction in review time, correctness on new requests or safe multi-user operation.
