# Project usage and accounting limits

Managed Task Studio provides a per-task usage snapshot and a Prometheus export for the current project. Both require a signed-in workspace session and permission to list `EngineeringTask` records. Each request lists the tasks through Rancher with the caller's credentials. Catalog access alone is insufficient.

## Follow usage back to a task

Open **Project → Usage metrics** in Task Studio. Select a model or a tool to see the runs behind its total. Open the task name in **Run details** to inspect the result and execution evidence. Filters affect the table. The totals above it always cover all retained project runs.

**Run time** includes every receipt with a valid dispatch and finish time, including failed runs. The median averages the two middle values for an even sample. P95 uses the nearest rank, so with fewer than 20 timed receipts it equals the longest observation. These times include waiting. They do not measure CPU or GPU consumption.

For a [Kubernetes delivery](../deploy/agents/README.md), the row below the task shows recorded Jobs, their cumulative time and confirmed cleanups. A 10-second agent waiting on a 2-second check can account for 12 seconds of Job time. The task still took 10 seconds. Open the task to inspect missing measurements or an unconfirmed removal.

**Owner evaluation** separates a run's technical state from the person's verdict. Select **Accepted**, **Needs work** or **No verdict** to inspect those runs. A missing or stale assessment counts as **No verdict**. Use **Clear filters** to return to all runs.

**Token coverage** counts a run as complete when the executor reports both input and output, including zero. Select **Incomplete** in the coverage filter to investigate missing counts. API labels identify bindings. They do not establish which company hosted a model or how much it charged. **Raw Prometheus** opens the aggregate export.

The [Studio browser checks](../workspace/lab/check-usage.cjs) exercise the filters and links to tasks with synthetic receipts.

In the [local pilot](studio-codex.md), **Learning calls** lists additional requests for [learning proposals](codex-learning.md) separately. Open a row to review the source delivery. When learning is enabled, `GET /api/usage` includes a separate `learning` list for verifiable records. It exposes the task identifier, delivery type and time, requested model, state and available token counts. These counts stay outside executor totals and Prometheus metrics. A missing count leaves the cost unknown. Model labels marked `requested` describe the choice sent to the CLI. The actual provider route remains unverified.

In [project code mode](project-work.md), **Test designer tokens** lists the individual attempts for each task. Failed and interrupted calls can have unknown consumption. The total includes only reported counts, and cache hits are part of the input. A ready proposal says nothing about the outcome of running its assertions.

## Studio usage API

Project code mode adds a separate `designs` array to `GET /api/usage`. Each entry identifies the visible task, attempt number, requested model when recorded, state, failure category and available input, cached input and output counts. This view excludes test source, private task text and model responses. Designer counts stay separate from executor receipts and Prometheus totals.

`GET /api/usage` returns one row per nonempty `status.run` receipt, including failed runs with evidence. Rows are ordered by `status.finishedAt`, newest first. Missing or invalid completion timestamps appear last as `null`. An empty managed project returns `{"receipts":[]}`. An unauthenticated request returns 401 and a permission denial returns 403.

The [usage API](../workspace/hybridteam_workspace/app.py) also includes `elicitation` when clarification turns were recorded, even for tasks without a run. Each row identifies the task, turn number, result and available token counts. The [exporter](../workspace/hybridteam_workspace/metrics.py) keeps these readings and local learning calls outside executor totals.

In this example the executor completed the run in 12.25 seconds. The delivery still needs work according to its current evaluation. The output token count is unknown.

```json
{
  "receipts": [
    {
      "task": "ci-review-42",
      "phase": "Succeeded",
      "agent": "ci-summarizer",
      "provider": "Ollama",
      "model": "qwen2.5-coder:7b",
      "inputTokens": 123,
      "cachedInputTokens": 40,
      "outputTokens": null,
      "tools": [{"name": "read_ci_report", "count": 1}],
      "finishedAt": "2026-12-01T10:00:00Z",
      "durationMs": 12250,
      "evaluation": "needs-work"
    }
  ]
}
```

`task` is the Kubernetes resource name and `agent` is the profile from `status.plan.agent`. Provider and model come from the run. Missing or invalid labels become `unknown`. Tool counts group recorded invocations by name within each receipt. The response omits task text, prompts, artifacts, identities, URLs and tool arguments.

Each token direction accepts a nonnegative integer, including zero. A missing or invalid count stays `null`. Count both directions for complete coverage, one for partial coverage and neither for unreported coverage. Never add the provider's total or cached token fields to these values.

`cachedInputTokens` is an optional subset of `inputTokens`. It appears only when both fields are integers and the cached count ranges from zero through the input count. Studio shows how many receipts reported this subset. A missing field leaves the cache contribution unknown. In the [local Codex workflow](codex-work.md), the model label is the CLI selection and the counts come from the completed turn.

`durationMs` measures elapsed time from `status.startedAt` to `status.finishedAt` in whole milliseconds, discarding fractions of a millisecond. Both timestamps must include a time zone. Missing, invalid or reversed timestamps yield `null`. Equal instants yield zero. This interval covers the managed run, including any worker and tool waits. It cannot establish model speed or cost.

The optional `kubernetes` summary includes `jobs` (recorded dispatches, including incomplete attempts), `timedJobs` (valid intervals), `jobMs` (sum of those intervals in whole milliseconds or `null` if none) and `cleanedJobs` (explicitly confirmed removals). Job time can overlap and is subject to timestamp precision. A recorded zero differs from a missing reading. This projection omits all cluster identifiers and has no effect on token totals or the Prometheus export.

`evaluation` reports `accepted` or `needs-work` from `status.evaluation.verdict` only when `status.observedGeneration` and `metadata.generation` are matching positive integers. A missing, stale or invalid evaluation yields `null`. The execution phase alone cannot establish human acceptance. Reviewer identity and comments remain in the task.

If the execution explicitly reports a Boolean `modelAttempted`, the Kubernetes summary retains it. The `usageStatus` field distinguishes an attempt with two, one or zero valid token directions (`complete`, `partial`, `unreported`) from `not-attempted`. A zero is a measurement. A cache count adds no direction. Inconsistent readings with a negative attempt flag keep the flag and the reported tokens but omit the derived status. Legacy receipts without an attempt flag have neither field.

**Check usage** filters completed and failed Kubernetes deliveries with an attempted call and missing measurements. Reconcile these against provider records. An attempted call alone cannot prove a charge. A run in progress can still receive usage.

## Prometheus export

`GET /api/metrics` returns Prometheus text. Use a deployment or target label in the monitoring system to identify the project. Individual task IDs and user names stay out of the metric labels.

The export applies the same provider and model checks as `/api/usage`. An endpoint URL or a description becomes `unknown` in that label. Tokens from receipts with the same resulting label pair are added together, including in the separate cached input metric.

| Metric | What it measures |
| --- | --- |
| `hybridteam_recorded_model_tokens{provider,model,direction}` | Reported executor input and output tokens, including valid zero counts. `provider` is the kagent provider binding. Native Ollama and OpenAI-compatible bindings can reach the same model. |
| `hybridteam_recorded_cached_input_tokens{provider,model}` | Cached tokens already counted as inputs. Only pairs with a valid observation produce a sample. |
| `hybridteam_observed_tool_calls{tool}` | Tool-call events in recorded executor sessions. A tool that was available but never called produces no sample. An event records an invocation. Inspect the receipt for its outcome. |
| `hybridteam_run_receipts{usage}` | How many retained receipts report both token directions (`complete`), one (`partial`) or neither (`unreported`). Runs that consumed tokens and then failed still contribute if a receipt exists. |
| `hybridteam_recorded_run_duration_seconds` | Sum of known `durationMs` values divided by 1,000. Concurrent runs each contribute their own elapsed time. The sample is absent when no duration is known. |
| `hybridteam_run_duration_receipts{duration}` | Receipt counts by `known` or `unknown` duration. A recorded zero counts as known. |
| `hybridteam_delivery_evaluations{verdict}` | Receipt counts by current delivery verdict. `accepted`, `needs-work` and `unreported` cover all retained runs. The last category includes every `null` evaluation. |
| `hybridteam_delivery_tokens{verdict,direction}` | The same reported tokens as `hybridteam_recorded_model_tokens`, grouped by current verdict and input or output. Missing and stale verdicts count as `unreported`. Missing counts produce no sample. |
| `hybridteam_kubernetes_jobs{cleanup}` | Job counts across retained receipts. `confirmed` requires Boolean true. A Job with no cleanup field on a running task is `pending`. Other missing or invalid confirmations count as `unconfirmed`. |
| `hybridteam_kubernetes_jobs_timed` | Number of Jobs with valid, ordered, timezone-aware timestamps, including zero-length intervals. |
| `hybridteam_kubernetes_job_seconds` | Cumulative duration of measured Jobs, even when they overlap. Absent if there are no valid measurements. Intervals are added at microsecond precision across receipts. The Studio truncates the sum for each receipt to whole milliseconds. |

The Kubernetes gauges appear only for receipts with a nonempty list of Job records. A malformed list contributes nothing. For example, `hybridteam_kubernetes_jobs{cleanup="unconfirmed"} > 0` identifies projects with missing cleanup confirmation in the retained history. Review the tasks and current cluster state before acting. Historical gaps can outlive the Jobs. The export omits project-specific resource identifiers.

To inspect usage associated with deliveries that need another pass, select `hybridteam_delivery_tokens{verdict="needs-work"}`. A new evaluation moves that run's tokens between groups. Adding the two token metrics would double count usage. This grouping cannot attribute the cost of a later correction.

These are **gauges over the current records**. Removing a task can reduce a value. Missing usage stays unknown. Charges, retries hidden by a provider, unrecorded runs and elicitation or Liz calls are outside this snapshot. A local provider label such as `OpenAI` identifies the API binding and carries no billing implication.

An operator can also render the same snapshot from an authorized downstream Kubernetes context without a Studio browser session. Run from the repository root with Python 3.

```sh
kubectl -n "$PROJECT_NAMESPACE" get engineeringtasks.hybridteam.local -o json \
  | python3 workspace/hybridteam_workspace/metrics.py
```

For a scheduled textfile collection, check the exit status of both commands and write the successful snapshot to a temporary file in the collector directory before renaming it to a `.prom` file. An empty series and a failed collection have different meanings. The Blueprint installs no scrape job. [Prometheus text exposition](https://prometheus.io/docs/instrumenting/exposition_formats/) · [Node exporter textfile collection](https://github.com/prometheus/node_exporter#textfile-collector)

## Check a delivery against its brief

The [example receipt](examples/usage-reader-receipt.json) contains the confirmed brief, selected components and actual reply for a token reader. The execution succeeded with zero tool calls. The artifact uses `isinstance(count, int)`, which accepts `True` as an integer. The brief requires an exact integer type and permits zero. Run this example against the integrated helper from the repository root.

```sh
python3 -c 'from workspace.hybridteam_workspace.metrics import token_samples; print(token_samples({"usage": {"inputTokens": True, "outputTokens": 0}}))'
```

The integrated helper returns `[('output', 0)]`. The first delivery also returned `('input', True)`. You can inspect the exporter and its regression tests directly. [Integrated function](../workspace/hybridteam_workspace/metrics.py) · [Regression tests](../workspace/tests/test_metrics.py)

## Offline budget trial

Run the [five synthetic accounting checks](../tests/test_budget_trial.py) from the repository root. They use a temporary SQLite database and independent connections. Each project starts with ten test credits. This experiment is isolated from Studio, the scheduler and model providers.

```sh
PYTHONPATH=tests python3 -B -m unittest -v test_budget_trial
```

| Event | Expected result |
| --- | --- |
| Interactive and scheduled submissions both ask for the last ten credits | One reservation succeeds. The other project keeps its own allowance. |
| A request reserves seven, settles for four, then retries with six and settles for two | Four credits remain. Replaying either a reservation or its receipt cannot authorize another call or charge. Conflicting receipts fail. |
| The owner cancels before dispatch | The reservation is released. The same attempt cannot dispatch. |
| A dispatched request has no trustworthy receipt | Keep its allowance reserved across connections. A later bill of zero releases it. |
| A provider bills twelve on a reservation of ten | Record a balance of minus two and deny further reservations. |

The last case shows why atomic reservation alone cannot guarantee a spending ceiling. A production trial needs enforceable request bounds, versioned prices and currency, authenticated provider request IDs, recovery for missing acknowledgements and coverage on every billable path. The fixture assumes one provider account with unique receipt IDs. It does not measure costs or establish behavior across hosts.
