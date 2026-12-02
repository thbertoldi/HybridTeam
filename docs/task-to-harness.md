# From a work item to an executor configuration

**Working design, 2 December 2026.** A developer receives an issue with a CI failure and asks for help. A powerful planning model can afford to ask one consequential question. Does the developer want an explanation of the failure, or a change to the repository? The answer changes the deliverable, the agent configuration and the required access. This CI example illustrates one possible adaptation. The product starts from a software engineering task and its organizational context.

## Who decides

| Decision | Owner | Output kept with the task |
| --- | --- | --- |
| What counts as done? | The assignee answers in Herdr. The planner can fill known fields from authorized sources and flags conflicting ones. | Enriched brief with original issue revision, acceptance check, missing information, answers and provenance. |
| What worked before, and what changes here? | The planner retrieves cases visible to the receiving project. It proposes a change for each material difference. The developer can correct or decline the proposal. | Source case and outcome, preserved components, substitutions, removals, reasons, remaining uncertainty and expected evidence. With no suitable case, start a fresh plan and label its origin. |
| What may actually run? | The platform resolves the request against current project grants, asset status, budgets and executor capabilities. A project approver handles exceptions through the existing policy process. | Versioned effective plan or a specific reason to stop. It binds the model and harness, skills, knowledge revisions, tool operations, Git revision, workspace, network destinations, resource limits and human checkpoints. |
| Was the result useful enough to share? | A verifier checks the agreed deliverable. The developer reviews the result. A curator decides what evidence and configuration another team may see. | Run ID, actual resource use, derived artifact, measured cost and human corrections. A failed or rejected run can become a negative case with its context and access scope. |

The planner receives a minimal harness with explicit read operations for the task, permitted catalog entries and shared cases, plus an operation for asking the assignee. The executor receives its own target-specific harness. A suggestion from either model can never expand a project's grant. Recheck grants at dispatch and at the operation boundary so a withdrawn connector or changed issue can invalidate a waiting plan. An exception or a materially changed goal returns to elicitation with the original evidence.

Freehand gives a model a Bash interface inside an environment selected by the experimenter. The model decides what commands to run and what output to inspect, can edit its session history, and receives cost and budget feedback. This motivates exploring which decisions to delegate to a capable planner. In Delegent, a lead model remains in charge during execution and gives bounded subtasks to cheaper helpers. Here the deliberate handoff, with a way to escalate back, is a design choice whose cost and quality need measurement. [Freehand, §3 and appendix B](https://arxiv.org/html/2612.02442v1#S3) · [Delegent](https://arxiv.org/abs/2611.33098v1)

## Start with one CI report

Run the following from the repository root with the Python dependencies used by the catalog.

```sh
python3 tools/preview_ci_case.py
python3 tools/preview_ci_case.py --answer diagnosis
python3 tools/preview_ci_case.py --answer patch
```

1. The synthetic ticket includes a failed docs check and its report. The first invocation returns the question about the deliverable.
2. A diagnosis can reuse the CI-summary package, its skill and its empty tool list from the recorded kagent run. The preview binds the portable model slot to the receiving project's example budget-model reference and renders the settings for its namespace. It supplies the new report and acceptance check. The source run actually used a local Ollama model. The target binding is illustrative. [Recorded case](../lab/evidence/kagent.json) · [Example task and target](../lab/fixtures/ci-handoff.yaml)
3. A patch changes the required capability. The current package reads a report supplied as input. The preview returns the task for review before a repository tool could be requested. An unshared source case or changed digest also stops reuse. The checked-in package is a draft. All three paths are offline and keep dispatch disabled. The question and transformation here are deterministic fixtures. [Runnable preview](../tools/preview_ci_case.py) · [Catalog and promotion boundary](catalog.md)

## From this preview to a remote run

| Increment | Working interface | Acceptance check |
| --- | --- | --- |
| Intake and elicitation | Start with one read-only tracker adapter and a manual fixture on the same API. Poll by cursor with overlap and deduplicate by source, tenant, issue and revision. Assign to the developer in Herdr. A webhook or a second adapter for Bugzilla can submit the same event. | Deliver the same revision twice, restart while the question is open, and answer from Herdr. Recover one task, the recorded answer and one enriched brief. A superseding revision reopens affected decisions. |
| Curate and adapt | Keep versioned records for model/provider bindings, harnesses, agents, skills, MCP operations, knowledge sources and cases. Record owners, digests or immutable revisions, approved uses, visibility and revocation. Rank only eligible cases by task, required evidence and relevant context. Record why a candidate fits, explicit differences and a fallback if no case fits. | The same source case yields different plans under two project policies. A revoked tool or unshared case is excluded before exposing its contents to the planner. Both plans specify the acceptance check. |
| Execute and review | An API-backed queue takes one approved plan. Launch it in a fresh project workspace on Kubernetes with scoped workload identity, enforced network policy and tool authorization. The Git connector pins the base commit. Read, write to scratch, publish a branch, open a PR and merge are separate operations. | A real allowed fixture read returns its marker and one disallowed write leaves the fixture unchanged. Record both at the enforcing service, plus the runtime image, model, usage and verdict. Reconnecting or retrying the same dispatch must preserve the run or reconcile its result. Advance to an inspectable docs diff after this works. |
| Complete the CBR cycle | Compare the artifact with the agreed check. Attach the human verdict and any correction. Retain a shareable revision with the originating conditions, outcome, limits and redacted evidence under its own scope. | A second synthetic project can retrieve the reviewed case, identify a required substitution and reproduce the rationale without seeing the first project's private report or credentials. |

The issue tracker owns its issue. The core owns elicitation, plan versions, dispatch and review. Herdr shows the task, the current human question and a link to the run under the same identity. Tracker write-back is a separate integration. A waiting task can survive a disconnected desktop. Start with a small API client inside Herdr and measure what a richer interface needs before building one. For a bounded implementation ticket, OpenCode with DeepSeek Flash is an economical option where the project permits that provider and data. The model used to build HybridTeam is independent of the backend selected for a product run.

For the first API, a tracker adapter submits an external revision, Herdr reads the assigned task and answers a specific question, and the planner proposes a plan revision. Dispatch references that immutable revision and an idempotency key. The client can later read the run events, retrieve the artifact and record a verdict. Keep these operations behind the same project authorization whether a request comes from Herdr, Rancher or a CLI. Schedule ready work under project concurrency and token limits. A task awaiting a person persists without occupying a worker pod.

## Factory and distribution

Users select HybridTeam in SUSE AI Factory to install their own software factory. The product Blueprint uses pinned upstream charts while public OBS builds the first open-source dependency. The catalog, Rancher client and Herdr connection have distinct verification steps. [Product Blueprint](../deploy/ai-factory/README.md) · [How the product is used](product-interfaces.md) · [Public dependency project](https://build.opensuse.org/project/show/home:thbertoldi:HybridTeam)
