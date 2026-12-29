# Recovering an interrupted managed run

An interrupted task can show **Failed** even when the destination completed some or all of the work. If `status.effectStatus` is `unknown`, inspect the recorded execution before attempting the work again. A missing receipt gives no assurance that a retry is safe.

| Task status | Interpretation |
| --- | --- |
| `Running` with `unknown` | The controller recorded an execution ID. The destination may have received the submission. |
| `Failed` with `unknown` | The controller lost the execution response, received an unusable identity or encountered an interrupted run. `interruptedAt` records the controller's observation. The external finish time is unknown. |
| `Failed` with `receipt-recorded` | Review `status.run`. The executor returned an identified receipt, but completion or one of the checks was insufficient. |
| `Succeeded` with `receipt-recorded` | The managed task completed and every recorded execution check passed. Owner acceptance remains a separate decision. |

Older tasks can lack `effectStatus`. Check their execution ID, references and recorded evidence before drawing a conclusion.

## What to inspect

1. Keep the original task. Record its project namespace, name, UID, generation, plan fingerprint, `executionId`, `startedBy` and `startedAt`. A replacement with the same name has a different UID.
2. Use an authorized view of the destination to locate the session named `HybridTeam <executionId>`. If a receipt exists, compare its execution ID, session and task references, target revision, checks and operations to the destination record. Inspect the actual target for partial effects.
3. If the destination cannot confirm the outcome, leave the execution unresolved. Preserve the original record and the evidence for the responsible operator. Recheck scope, current permissions and any remaining work before authorizing a separate task.

## Controller behavior

The [controller](../charts/hybridteam-catalog/files/workflow.py) rechecks the plan and writes `Running` with the task UID and resource version before calling the adapter. Only an acknowledged write matching the requested revision and status permits dispatch. A lost acknowledgement sends no work on that path. If the write took effect, a later poll sees the persisted claim. If the write never landed, the controller may attempt to claim the still-planned task.

The controller reserves the UID while a worker is active. The deployment uses a single controller with a recreating update strategy. On restart, a matching `Running` record becomes `Failed` with an unknown effect. The controller does not submit it again.

To attach a receipt, the controller requires the same execution ID and nonempty session and task IDs. It retains identified partial results. Success requires a completed state, no missing input and a nonempty set of passing checks.

Only the final status write is retried. After a conflict, timeout, transport failure, HTTP 408, 429 or server error, the controller reads the same namespaced task before another write. It uses the new resource version only when the UID, generation, specification and complete running status still match. Metadata-only edits survive. A changed plan, competing receipt, deletion or replacement stops the retry. A lost response after a successful write therefore leaves that receipt intact.

The controller allows four attempts including the initial finalization. A failed reread consumes an attempt. A persistent outage or process death can still lose a receipt held only in memory. The persisted claim retains its identity and uncertain outcome. A changed generation needs inspection before it can be attributed to the original execution.

## Verification and limits

Run `python3 tests/test_execution_recovery.py` for offline fault injection. The tests exercise the status writer with a simulated versioned store and replace the external adapter. They cover lost responses, restart, conflicting writes, deletion and recreation, alternate projects, stale revisions, incomplete results and receipt identity.

The [adapter](../charts/hybridteam-catalog/files/run_substrate.py) has its own session creation retries with a stable request ID. The controller's dispatch check cannot establish provider deduplication or exactly-once external effects. Recovery does not fetch missing receipts from the provider, enforce spending limits or restore deleted objects. Production validation still needs destination-side reconciliation, revocation and budget tests, and a restore exercise that checks identity, evidence and authorship.

## Rehearse an upgrade and rollback

Use a local Docker daemon with kind, kubectl, Helm, jq, Bash and Python 3. Have `kindest/node:v1.32.0` and `python:3.12-alpine` available locally. Point the test at the directory of rendered kagent CRDs containing `api.kagent.dev_agents.yaml`.

```sh
python3 tests/kind_workflow.py --crds /path/to/kagent/helm/kagent-crds/templates
```

The [test](../tests/kind_workflow.py) creates a kind cluster with its own kubeconfig and deletes it on exit. It installs the archived 0.3.6 chart, seeds synthetic tasks with fixture classifications and an interrupted status, and upgrades to the working chart. It checks ownership, review permissions, dispatch blockers and preservation of the execution ID. After rolling Helm back, it compares the UIDs, specifications and statuses of all three tasks. Use `--previous-chart` to choose another trusted package or directory.

The cluster runs the controller and admission policies. The exercise uses a preloaded Python image and no external executor or model. Retention across a Helm rollback tests objects still present in the API server. Restoring lost data requires a separate exercise.
