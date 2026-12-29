# Clear to Humans product roadmap

**A developer describes the outcome once. The team can reuse what it learned, and the project controls who may act on that knowledge.** The long-term goal is a human-confirmed brief followed by autonomous planning, execution, verification and curation wherever the project allows it. An operator can inspect, stop or revoke that delegation.

HybridTeam can coordinate two local Codex proposals for its own code. The [next implementation guide](next-steps.md) proposes a bounded tool call and a separate test of whether a reviewed lesson helps someone deliver a change to HybridTeam. In parallel, evaluate a deployment that can operate without Rancher. The first participating team can come from any organization. [Current capabilities](capabilities.md) and [architecture](architecture.md) describe what runs today.

The current product question is whether the owner can assess an agent's delivery with [less active supervision at comparable quality](product.md#how-we-assess-a-product-change). The Studio pilot pairs one code change with its regression result and lets a reviewer follow a document criterion to an exact excerpt. These are starting points for that comparison. Start [task governance](task-governance.md) at elicitation. Use confirmed outcomes and reviewed experience to prescribe a sufficient agent, its tools and the checks needed to judge delivery. A managed plan can describe more than one deliverable. Next, identify atomic tasks, dependencies and suitable configurations when role, authority or verification needs differ. Keep one owner request and one final decision.

| Order | Outcome | Evidence that unlocks the next step |
| --- | --- | --- |
| First · [Use HybridTeam on itself](#use-hybridteam-on-itself) | Start from a GitHub issue and return a tested change for this repository. | A developer can inspect the source revision, instructions used, patch, test evidence and owner assessment. |
| Now · [M1](#m1-use-one-delivery-to-improve-the-next-brief) | A previous delivery improves a second task during elicitation. | A relevant Case changes a check or plan. An irrelevant Case stays out. A person can see and reverse the change. |
| Now · [P1](#p1-give-a-second-team-an-installable-release) | An independent team can install the build. Evaluate a Kubernetes path without Rancher alongside the current integration. | A clean install, upgrade and rollback preserve task history and approval boundaries. |
| Next · [M2](#m2-make-experience-portable-across-agents-and-projects) | A team can reuse a procedure with a different approved executor. | A new project resolves its own capabilities, sources and grants. Revoking one stops the affected action. |
| Next · [G1](#g1-govern-models-tools-and-spend) and [P2](#p2-qualify-the-runtime-under-load) | A project can bound spend and shared execution. | Concurrent requests respect limits. A restart or retry produces no duplicate side effect or charge. |
| Next · [P3](#p3-run-an-integration-test-in-a-temporary-environment) | An agent can test a change in an isolated environment and return the evidence. | Success, cancellation and failure all clean up the resources owned by the run. |
| Then · [A1 and A2](#a1-and-a2-delegate-one-decision-at-a-time) | A project can delegate individual decisions, including Case approval. | A shadow comparison precedes a limited live trial. Revocation restores human control. |
| Throughout · [X1 and X2](#x1-and-x2-one-task-across-web-and-desktop) | Developers can finish work from their preferred client. | The same task, authority and evidence follow them across Studio, Rancher and a desktop client. |

## Use HybridTeam on itself

**First exercise.** Choose a small, reproducible HybridTeam defect from an authorized GitHub repository. A candidate is a source change between task confirmation and dispatch. The existing [GitHub reader](../workspace/hybridteam_workspace/sources.py) can import issues, commits and pull request descriptions. The [offline GitHub trial](github-intake-trial.md) shows which fields and identities survive import and replay. [Studio](task-inputs-check.md) records the chosen import at task creation. Repository checkout, code execution and publication need separate permissions.

1. Confirm the issue, owner, acceptance check and a specific Git commit. Recheck source eligibility and grants at dispatch. Exercise a denied source before permitting a billable call.
2. Evaluate Codex as a candidate executor under the same plan, permissions and receipt contract as the existing runtime. Give it a disposable checkout and a reviewed skill. Record the actual harness, model, skill revisions, file changes, commands and test results. Keep GitHub writes outside the initial exercise.
3. Ask for a regression test that fails on the original revision and passes after the patch. Run it independently. Let the owner assess the result and record any rework. A successful process exit alone cannot establish acceptance.
4. Relate a proposed Case to the task, source revision, responsible person, configured agent, actual executor and delivery evidence. Record the reviewer of the exact revision separately. After authorized human review, try the lesson on a second task and compare against a run without the lesson.

**Local implementation.** The [Codex batch](codex-work.md) delivered code for cache accounting and file provenance. The [Studio pilot](studio-codex.md) used a public GitHub commit, a confirmed brief and one local allowance to deliver token reporting by current verdict. It rechecked the source and bound the patch and tests to the execution. Its [lesson export](codex-lesson.md) requires an explicit local assessment and opt-in. The [stale draft rehearsal](codex-pilot.md) remains a separate test for a future comparison of skill effectiveness.

**Next validation.** Start from a real open issue. Verify project identity and destination permissions at dispatch, collect the responsible person's assessment and test a reviewed Case on another task. Keep local and shared-project decisions distinct.

**Build skills from practice.** Start with the existing `design-tests`, `review-change` and `write-documentation` entries. Turn a recurring development practice into a candidate revision with a maintainer, applicability, counterexample, required permissions and executable checks. For example, ask the executor to reproduce a defect before changing code and verify both the failing example and an unaffected path. Use sanitized examples selected for the project. Keep private conversation history, personal memory stores and credentials outside the catalog. Test withdrawal and require human review before sharing a revision.

## M1. Use one delivery to improve the next brief

**Retrieval results.** The [offline comparison](intake-evaluation.md) covers 17 original requests and 14 additional ones. Reviewed action phrases and exclusions reduced unwanted suggestions from four to zero on the original set. One unwanted suggestion remained in the additional set. Edited checks have their own field. Only a retained, eligible check can earn credit. Next, test tentative instructions and paraphrases on held-out requests and have reviewers score actual deliveries.

The first increment provides [an optional check from a reviewed Case](elicitation.md#offer-an-acceptance-check-from-a-reviewed-case). The author can accept, edit, dismiss or ignore it. Later, the engineering planner can use a compatible [approved Case with component pins](catalog.md#compose-an-executor-from-a-prior-case). These are separate contributions. A curator can [prepare an unsigned draft](case-draft.md) from an accepted, tool-free engineering delivery in Studio or offline. Automatic drafting and a human assessment of reuse quality remain open. The specialized CI planner is a separate path.

**Private Studio pilot.** The [local curation flow](studio-codex.md#from-an-execution-to-a-reviewed-reference) extracts a skill and a knowledge note from a verified Codex delivery. The owner assesses the delivery and reviews each exact revision separately. The [intake lookup](project-memory.md#retrieval-and-dispatch) suggests up to two approved references. The owner may select one for a later task. The synthetic trial checks the sent input and withdrawal. The next measurement is a paired comparison against the same task with no reference and an independent delivery assessment. Project-wide publication and Case approval remain separate.

The [offline reuse check](case-reuse-check.md) distinguishes a change in the confirmed brief from a match on a previously selected skill. A dismissed suggestion can still coincide with a skill match.

Start with [the token-count reader](usage.md#what-hybridteam-helped-build). Its first implementation accepted a Boolean as a Python integer. The integrated fix passed eight checks. Turn that correction into an example of what the next developer should learn.

1. **Capture the lesson.** With organizational memory enabled, propose a draft from the brief, actual component revisions, operations, failing example, correction, tests and owner's assessment. Record when the procedure applies and one counterexample. Remove sensitive material. A project-authorized human reviews the exact revision before reuse. Use a synthetic record for automated tests.
2. **Ask a better question.** For “Validate a Python retry count”, offer “Should zero be valid and should `True` be rejected?” Show the source revision and the reason. Let the developer accept, edit or dismiss it. Keep the original request and the confirmed acceptance check side by side.
3. **Adapt the agent.** Recompute a sufficient model, harness, runtime, skills, knowledge, tools and grants. Show what was kept, changed or dropped and why. Recheck current permissions and bindings before dispatch. A previous grant never confers authority.
4. **Close the loop.** Run against the confirmed check, record the outcome and collect the owner's assessment. Link any proposed successor to its evidence. Keep the previous revision and decision inspectable.

**Acceptance.** Compare memory off, the same Case shown to a person, and an automatic suggestion on the same inputs. A timeout that allows fractions must not inherit an integer-only rule. A UI review must not pick up pagination instructions simply because both are code reviews. Test disabled memory, missing pins, a superseded approval and an inaccessible project. Distinguish “available to read”, “suggested” and “used” in the receipt.

**Measure benefit.** Track accepted deliveries without rework, harmful suggestions, missed relevant Cases, clarification turns, time and cost per accepted delivery. Count a reused lesson only when it changes a check, configuration or action. Keep a held-out set and a reviewer assessment independent of retrieval. Record the model and test revisions for each comparison.

**Reference retrieval.** The [local comparison](retrieval-trial.md) found a multilingual gain on synthetic Portuguese requests and little improvement on English paraphrases. Test optional vector fallback on new bilingual requests. Check whether the owner chooses a useful reference and whether the resulting delivery improves. Keep Case and permission checks independent of search.

**Parallel work.** In the [delivery trial](delivery-trial.md), nine patches passed individually while two changes targeting the same function conflicted under all three retrieval policies. Test grouping such changes or refreshing the second plan against the reviewed first patch. Compare integration effort and owner assessment separately from isolated test success.

## P1. Give a second team an installable release

**Explore an optional Rancher integration.** The [offline comparison](standalone-options.md) exercises both project access paths with pre-issued test credentials. Independent sign-in, scheduled credentials and human review still need qualification. The current Studio has a separate web interface and uses Rancher for sign-in, delegated schedules and access to project resources. Preserve the existing [Factory Blueprint](../deploy/ai-factory/README.md) as a working reference. Evaluate a second route from the same project API to Kubernetes with independent authentication. Keep the runtime fixed initially so the test isolates the access path.

Run the same task on each path. Compare the effective identity, project membership, catalog visibility, task ownership, allowed and denied operations, revocation, receipts and Case review. Include scheduled work after the user's permission changes. A no-Rancher trial must be able to start and enforce access without a Rancher session, proxy or token. Identity provider and persistence choices remain open.

Package the Studio UI and API, catalog and controller together with optional integrations. Publish a compatibility manifest tying a product version to the source commit, chart versions, image digests, CRD migrations and supported dependencies. Keep provider credentials and organizational data outside the artifacts.

- Run controller, Studio, browser and Blueprint tests in CI. Build once, verify checksums, dependency licenses, SBOM, provenance and signatures, then promote those exact artifacts to an internal registry.
- Give another team a clean-project guide, sample data, role assignments, health checks, upgrade and recovery instructions. Exercise backup and restore of task history, reviews, Studio connections and schedules. Test permission denial after rollback.
- Qualify one independent team with an approved model endpoint and a low-risk engineering task. Capture onboarding time, support effort and the owner's verdict. Require a reviewed release record and rollback rehearsal before expanding distribution.

**Shared-cluster check.** Two projects would claim 17 common objects in catalog 0.3.7. [Reproduce the overlap and review the recovery criteria](release-isolation.md) before qualifying a second installation.

### Build a local package preview

From a checkout with Bash, Git, tar, Helm and `sha256sum` or `shasum`, choose a **new** directory under an existing parent.

```sh
./tools/package-preview.sh ../hybridteam-preview
(cd ../hybridteam-preview && sha256sum -c SHA256SUMS)
```

On macOS use `shasum -a 256 -c SHA256SUMS`. The helper uses committed `HEAD`, lints and packages the three charts and includes the source archive, license, revision and checksums. Each chart keeps its own version.

Add [`--with-studio`](studio-package.md) before the output directory to include the compiled client, API, locked dependencies and a compatibility manifest. The build runs an isolated smoke check after extraction. The executable package needs a matching CPython 3.12 platform. Container images, signatures and recovery qualification remain open. [Studio setup](../workspace/README.md)

## M2. Make experience portable across agents and projects

The first [engineering templates](engineering-skills.md) cover dashboard design, Collector reviews and separate OBS and IBS plans. Reviewers can [compare packaging distributions](packaging-skill-review.md), inspect references in exported catalogs and check a staged copy offline. The optional [Studio pilot](obs-studio.md) checks one public build result under a scoped project grant. An operator confirms the read. The handler runs inside Studio.

Next, verify the reviewed bytes again in an isolated executor. Mount the reviewed materials read-only. Authorize each executable operation separately and record what actually ran. Test delivery of the reviewed operation through the agent runtime, including a withdrawal between planning and dispatch. Keep a remote MCP gateway and internal IBS access as separate integration trials.

- **Catalog.** Show a skill's instructions, maintainer, revision diff, test examples, capabilities, approvals, consumers and retirement status. Apply the same lifecycle to agent profiles. Require review before sharing. A revoked revision must disappear from new plans, with a reason visible to existing consumers.
- **Knowledge.** Connect one approved project source with audience, freshness and retention rules. Check source permissions at retrieval and before use. Keep references to the passages actually supplied. Test withdrawal, deletion and two projects with different access.
- **Execution.** Compare two authorized model and harness pairs on the same task and checks. Start with supplied code, then a scoped repository change in an isolated workspace. Verify the artifact, actual operations, missing input and denied writes. Evaluate alternative harnesses or OpenShell against the [same contract](product.md#product-direction).
- **Integrations.** Qualify one provisioned GitHub, GitLab or Jira source at a time. Link the issue, commit or pull request to the task and receipt. Deduplicate webhook and timer deliveries. Pause a trigger and prove it cannot start a new run.

Transfer a reviewed procedure to a second project under an explicit sharing policy. Bind it to local resources or explain the missing capability. Include a task outside code review, such as a migration guide, in the acceptance set.

## G1. Govern models, tools and spend

Start with one read-only [MCP tool](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) for a public build result. Bind the project, destination, tool name, reviewed schema and permitted arguments in the plan. Recheck them at dispatch and show that a changed schema or revoked grant stops the call. Keep read, build and submit as distinct grants. For an HTTP integration, test [resource-bound authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization) with a dedicated audience and short-lived credentials. Keep the Studio session out of downstream requests. Preserve a receipt with the operation and target revision, and exclude credential material and raw logs.

**Available today.** [Usage metrics](usage.md) connects reported executor tokens, elapsed time, owner evaluation and observed tool calls to individual project tasks. The Prometheus export covers the same retained runs.

**Next measurements.** Meter intake, planning, execution, verification and curation separately. Apply project policy to each model endpoint and MCP operation. Track allowed, called, completed and denied operations separately. Test a revoked credential and a tool allowed by the gateway but denied at its destination.

Reserve a bounded amount before a billable action. Reconcile actual usage, price revision, retries and cancellations against a durable ledger. Keep missing usage explicit. Under a hard cap, pause work with unknown exposure until a safe bound is available. Race two requests for the last allocation and replay a receipt. Only one request can reserve the funds and each charge counts once.

The [offline budget trial](usage.md#offline-budget-trial) exercises competition for the last allowance, receipt replay, cancellation and provider overrun with synthetic credits.

Display remaining allowance, unusual spending and cost per accepted delivery. Keep aggregate Prometheus labels low in cardinality as new measurements arrive. Keep run-level audit details in authorized records. Prioritize portable usage metrics, budgets and execution evidence. Defer SUSE Observability integration and its StackPack until after the independent pilot.

## P2. Qualify the runtime under load

Keep Python and Vue for the initial trials. The [controller](../charts/hybridteam-catalog/files/workflow.py) polls tasks and limits local concurrency. [Case adaptation](../charts/hybridteam-catalog/files/adaptation.py) examines candidates per profile. The [scheduler](../workspace/hybridteam_workspace/automation.py) and [Studio store](../workspace/hybridteam_workspace/store.py) need explicit ownership and recovery tests before adding replicas.

Run `python3 tests/benchmark_planner.py` with Helm and PyYAML for a [repeatable planning baseline](../tests/benchmark_planner.py). The same code review runs with zero Cases, then with catalogs where none or all contribute compatible skills. The report covers 21 timed iterations after warmup and a separate allocation sample. It excludes retrieval over the network, physical binding checks, model calls and execution.

Run `python3 -B tests/test_controller_pool.py` for an [offline burst and restart check](../tests/test_controller_pool.py). It separates queue time, replanning and a simulated executor wait at three concurrency limits. The controller wakes on completion and still polls while idle. The single-process simulation does not measure cluster capacity.

1. Sweep 1, 10 and 50 concurrent requests and 100, 1,000 and 5,000 Cases. Include both sparse and dense matches. Separate queue time, planning, Kubernetes calls, worker startup and inference. Record median and p95 latency, throughput, CPU, memory, failure rate, fairness and cost.
2. Test indexed retrieval against the full candidate set for missed Cases. Compare polling with event-driven reconciliation. Exercise durable claims, per-project quotas, worker pool sizing, cancellation, retries, replica loss and storage contention.
3. Agree on service objectives using the pilot workload. If profiling still identifies controller CPU or memory as the constraint, compare a small Go controller on the identical trace. Require equivalent decisions, permissions and evidence. Assess UI responsiveness separately with long catalogs and task histories.

## P3. Run an integration test in a temporary environment

**Studio evidence lab.** The [Evidence Runner](evidence-runner.md) binds a Studio commit, rebuilt files and the Job image to two fixed scenarios. The revised protocol still needs a full cluster trial. Owners can import results from a [bounded local browser session](evidence-lab.md) or link GitHub and GitLab activity. Next, delegate collection to a project-scoped identity and record external changes from authenticated connector receipts.

**Local pilot.** [Preview a restricted Job](temporary-environments.md) without a cluster, or opt in on the dedicated kind lab. The pilot checks a non-root identity, a read-only filesystem root and the absence of a mounted service account token. It records the task, namespace identity and cleanup result. Project test suites, network isolation and cleanup after process loss remain open.

Start with an approved Kubernetes test target. Give a developer one action to run the project's integration checks against a selected revision. Record the source, image digests, environment template, expected checks, quota and expiry before provisioning. The executor requests a scoped environment through the platform. A separate controller provisions it and enforces cleanup.

1. Allocate a namespace with restricted credentials and a short lease. Deploy a fixture and run the tests. Record the actual target, test results, resource consumption and teardown receipt against the task.
2. Interrupt setup, fail a test, cancel the task, retry the same request and restart the controller. Verify cleanup even when the agent never returns. A second project and pre-existing resources must remain untouched. Surface incomplete cleanup for an operator.
3. Compare namespace isolation with a disposable cluster for cluster-wide changes. A future cloud adapter must also enforce an approved account, region, lifetime and budget, then reconcile charges after deletion. Validate locally before provisioning any paid infrastructure.

**Shared core.** Keep identity, task state, evidence, approvals, resource leases and spending policy independent of a particular engineering tool. Git imports, repository changes, cluster setup and test reports can use adapters. Test this boundary later with one non-engineering workflow using the same API, decision records and project isolation.

## A1 and A2. Delegate one decision at a time

**Current policy.** The task owner evaluates the delivery. One authorized person can approve the exact Case revision. That person may also own the task. The following modes are proposed per project, action and risk class. Memory remains opt-in.

| Mode | Decision authority |
| --- | --- |
| Human | A person decides. |
| Suggest | An agent recommends with evidence. A person decides. |
| Shadow | An agent independently records what it would decide. Its output has no effect on the live decision. |
| Delegated | A named service identity acts within a revocable mandate. Out-of-scope actions stop for review. |

**A1 · Evaluate without granting authority.** Separate selection, adaptation, dispatch, verification, delivery acceptance, Case drafting, Case approval and publication. Record the acting identity, policy revision, scope, evidence, reasons, result and overrides for each. Compare a candidate verifier or curator with independent judgments on held-out tasks. Measure false acceptance, missed defects, disagreement, cost and latency. Define tolerances per action before a live trial.

**A2 · Delegate within limits.** Start with low-risk selection and checks. Expand to bounded dispatch after human confirmation of the brief. Allow an independently authorized curator agent to approve a specific revision only under a new, explicit policy. Keep creation, verification and publication independently permissioned. A machine decision must be attributable to its own identity. A proposer cannot approve its own proposal. The current human-only admission rule continues until the new policy and enforcement are tested.

Demonstrate a full run from a human-confirmed brief through autonomous retention. Then expire the mandate, revoke a tool, exceed budget and introduce conflicting checks in separate runs. Each affected step must stop safely, preserve evidence and offer human takeover. Revoking delegation must also cover queued work.

## X1 and X2. One task across web and desktop

**X1 · Make the web journey legible from M1 onward.** Give the developer one primary action per step, a readable comparison of proposed changes, linked source evidence, a cost estimate when available and a next action on failure. Keep advanced controls inspectable. Share terminology, design tokens and accessible keyboard navigation across the Studio and Rancher surfaces. Test with a developer who has never operated the cluster.

Before the trial, repeat the [keyboard walkthrough](../workspace/lab/keyboard-walkthrough.md) and the [tracker change and pause checks](task-inputs-check.md). Studio now records the chosen import revision and preserves edits during source review. Next, check eligibility again at dispatch and test changes that have not yet reached the local import.

Use the task list and setup flow in the next team trial.

- **Available in Studio.** My actions groups tasks by what the signed-in owner can do. Each item links to a question, brief, blocked task, ready plan or result to evaluate. A successful runtime result still needs the owner's evaluation.
- **Review by criterion.** [Delivery evidence](delivery-evidence.md) combines typed executor proposals, runtime checks and owner attachments. Next, have an authorized runner capture matching base and candidate views and test results. Compare the time and accuracy of human assessments, including when evidence is missing. Preserve the same revision and access checks for Rancher readers.
- **Ask for access when a task needs it.** Let people explore the catalog and draft tasks with their existing permissions. Explain the exact missing operation when the user selects a source or an executor. Link to the relevant project setting or the person who can review it. Recheck at dispatch.

**X2 · Extend the same workflow to Linux and macOS.** Expose task, decision, event and cancellation contracts through the authenticated project API. Start with a Herdr integration and deep links. Prototype native notifications, keyboard commands, local diffs and secure session storage. Require the same permissions, task ID, receipt and revocation behavior in every client. Exercise disconnection and reconnect without duplicate dispatch. Consider a native client or Herdr fork only if measured gaps justify the maintenance cost.
