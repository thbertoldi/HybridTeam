# Next steps for HybridTeam

The next two trials ask different questions. Can the project delegate one operation and prove what happened? Does a reviewed lesson help the next developer deliver a change? Run them independently. The [capabilities guide](capabilities.md) describes what works today. The [roadmap](roadmap.md) tracks the wider product.

## 1. Delegate a single public build check

> Check the finished openSUSE Factory build of coreutils for the source revision in my brief. Report the observed job and when it finished. If the revision differs, say what is missing.

**Today.** A signed-in person can [preview and confirm a public OBS read](obs-studio.md#try-it-without-a-cluster). The handler runs inside Studio. The managed executor has a [separate CI binding](../charts/hybridteam-catalog/files/run_substrate.py). Selecting the OBS skill gives the agent instructions. It grants no tool access.

**First implementation.** Add an opt-in path for a confirmed task to request only `read_obs_build_result`. Start with the existing [offline fixture](../workspace/lab/obs_fixture.py). Keep the operator's manual path working.

1. Show the owner the proposed executor, skill revision, operation and exact target before confirmation. If a supplied report suffices, offer a plan that makes zero external calls.
2. Bind the operation to this task, execution, project and authorized identity. Recheck the [reviewed tool, gateway and permission](operation-grants.md) immediately before dispatch. Keep session cookies and credentials out of the model context. Stop if the runtime cannot enforce that scope.
3. In [delivery review](delivery-evidence.md), separate the planned capability, the observed call, the result and the owner's verdict. Link the relevant criterion to the source revision, target, time and outcome. An agent's account of a call is insufficient evidence.

| Exercise | Required observation |
| --- | --- |
| Matching authorized job | One observed read. Show the exact revision and completion time. A historical success says nothing about publication. |
| Owner supplied enough evidence | Zero calls. Identify the supplied material as the source. |
| Grant withdrawn after confirmation, identity changed or target replaced | Zero requests to OBS. Explain which approval or binding needs attention. |
| Revision mismatch or unavailable history | Report missing evidence. Discard an earlier success for another revision. |
| Retry after interruption | Preserve the execution ID and any known receipt. Surface an uncertain outcome before repeating an operation. |

**Exit condition.** First pass the controlled cases. Then show a real managed executor requesting the operation, a matching destination receipt and a denied control. Keep simulated results labeled. Internal IBS access, build submission and a remote MCP gateway each require separate validation.

## 2. Use HybridTeam to improve HybridTeam

Choose a reproducible defect in this repository. Start with an authorized issue or, when none is available, a specific public commit and a follow-up brief. Use the [Studio Codex pilot](studio-codex.md). Record which source was actually used.

1. Fix the acceptance check before dispatch. Pin the source and compare the proposed patch against the original with the same independent test. Preserve failures and rework.
2. Let the task owner assess the delivery. With project memory enabled, propose a lesson including its limits and a counterexample. A person with the project permission must approve the exact Case revision before reuse. The owner may do so if authorized.
3. Try a second relevant task with and without that Case, plus one unrelated request. Hold the source, model, harness and checks constant where possible. Record changes to the brief, selected components, test results, review effort, elapsed time and reported usage. A retrieved reference alone does not demonstrate benefit.

Keep [local references and shared Cases](project-memory.md#two-places-to-look) distinct. Record a missing owner verdict as unassessed. Never infer acceptance from a passing test.

## What can proceed in parallel

| Work | Evidence to collect before expanding it |
| --- | --- |
| [Portable skills](packaging-skill-review.md) | Verify the reviewed files inside the executor. Reject a changed script or execute bit. Identify affected consumers and record which helpers actually ran. |
| [Independent installation](standalone-options.md) | Compare identity, revocation and task access with and without Rancher. Test [release isolation and recovery](release-isolation.md) before sharing a target. |
| [Usage and budgets](usage.md) | Reconcile missing measurements, retries and concurrent reservations per project. Measure cost per accepted change only when usage, prices and owner decisions are known. |
| [Runtime recovery](temporary-environments.md) | Test cancellation and restart under load. Verify cleanup by resource identity and check for duplicate dispatch. |

Prioritize controls that work across providers. The SUSE Observability StackPack can follow once the task, execution and tool records can be correlated reliably.
