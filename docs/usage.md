# Project usage and budget controls

Task Studio provides a per-task usage snapshot and a Prometheus export for the current project. Both require a signed-in workspace session and permission to list `EngineeringTask` records. Each request lists the tasks through Rancher with the caller's credentials. Catalog access alone is insufficient.

## Follow usage back to a task

Open **Project → Usage metrics** in Task Studio. Select a model or a tool to see the runs behind its total. Open the task name in **Run details** to inspect the result and execution evidence. Filters affect the table. The totals above it always cover all retained project runs.

**Run time** includes every receipt with a valid dispatch and finish time, including failed runs. The median averages the two middle values for an even sample. P95 uses the nearest rank, so with fewer than 20 timed receipts it equals the longest observation. These times include waiting. They do not measure CPU or GPU consumption.

**Owner evaluation** separates a run's technical state from the person's verdict. Select **Accepted**, **Needs work** or **No verdict** to inspect those runs. A missing or stale assessment counts as **No verdict**. Use **Clear filters** to return to all runs.

**Token coverage** counts a run as complete when the executor reports both input and output, including zero. Select **Review incomplete runs** when available to investigate missing counts. API labels identify bindings. They do not establish which company hosted a model or how much it charged. **Raw Prometheus** opens the aggregate export.

![Studio with synthetic data showing token coverage, a tool call and links to the corresponding tasks](images/studio-usage.png)

In the [local pilot](studio-codex.md), **Learning calls** lists additional requests for [learning proposals](codex-learning.md) separately. Open a row to review the source delivery. When learning is enabled, `GET /api/usage` includes a separate `learning` list for verifiable records. It exposes the task identifier, delivery type and time, requested model, state and available token counts. These counts stay outside executor totals and Prometheus metrics. A missing count leaves the cost unknown. Model labels marked `requested` describe the choice sent to the CLI. The actual provider route remains unverified.

## Studio usage API

`GET /api/usage` returns one row per nonempty `status.run` receipt, including failed runs with evidence. Rows are ordered by `status.finishedAt`, newest first. Missing or invalid completion timestamps appear last as `null`. An empty project returns `{"receipts":[]}`. An unauthenticated request returns 401 and a permission denial returns 403.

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

`evaluation` reports `accepted` or `needs-work` from `status.evaluation.verdict` only when `status.observedGeneration` and `metadata.generation` are matching positive integers. A missing, stale or invalid evaluation yields `null`. The execution phase alone cannot establish human acceptance. Reviewer identity and comments remain in the task.

## Prometheus export

`GET /api/metrics` returns Prometheus text. Use a deployment or target label in the monitoring system to identify the project. Individual task IDs and user names stay out of the metric labels.

The export applies the same provider and model checks as `/api/usage`. An endpoint URL or a description becomes `unknown` in that label. Tokens from receipts with the same resulting label pair are added together, including in the separate cached input metric.

| Metric | What it measures |
| --- | --- |
| `hybridteam_recorded_model_tokens{provider,model,direction}` | Reported executor input and output tokens, including valid zero counts. `provider` is the kagent provider binding. In the lab, both Ollama and the OpenAI-compatible binding reach the same local model. |
| `hybridteam_recorded_cached_input_tokens{provider,model}` | Cached tokens already counted as inputs. Only pairs with a valid observation produce a sample. |
| `hybridteam_observed_tool_calls{tool}` | Tool-call events in recorded executor sessions. A tool that was available but never called produces no sample. An event records an invocation. Inspect the receipt for its outcome. |
| `hybridteam_run_receipts{usage}` | How many retained receipts report both token directions (`complete`), one (`partial`) or neither (`unreported`). Runs that consumed tokens and then failed still contribute if a receipt exists. |
| `hybridteam_recorded_run_duration_seconds` | Sum of known `durationMs` values divided by 1,000. Concurrent runs each contribute their own elapsed time. The sample is absent when no duration is known. |
| `hybridteam_run_duration_receipts{duration}` | Receipt counts by `known` or `unknown` duration. A recorded zero counts as known. |
| `hybridteam_delivery_evaluations{verdict}` | Receipt counts by current delivery verdict. `accepted`, `needs-work` and `unreported` cover all retained runs. The last category includes every `null` evaluation. |
| `hybridteam_delivery_tokens{verdict,direction}` | The same reported tokens as `hybridteam_recorded_model_tokens`, grouped by current verdict and input or output. Missing and stale verdicts count as `unreported`. Missing counts produce no sample. |

To inspect usage associated with deliveries that need another pass, select `hybridteam_delivery_tokens{verdict="needs-work"}`. A new evaluation moves that run's tokens between groups. Adding the two token metrics would double count usage. This grouping cannot attribute the cost of a later correction.

These are **gauges over the current records**. Removing a task can reduce a value. Missing usage stays unknown. Charges, retries hidden by a provider, unrecorded runs and elicitation or Liz calls are outside this snapshot. A local provider label such as `OpenAI` identifies the API binding and carries no billing implication.

An operator can also render the same snapshot from an authorized downstream Kubernetes context without a Studio browser session. Run from the repository root with Python 3.

```sh
kubectl -n "$PROJECT_NAMESPACE" get engineeringtasks.hybridteam.local -o json \
  | python3 workspace/hybridteam_workspace/metrics.py
```

For a scheduled textfile collection, check the exit status of both commands and write the successful snapshot to a temporary file in the collector directory before renaming it to a `.prom` file. An empty series and a failed collection have different meanings. No scrape job is installed by the Blueprint today. [Prometheus text exposition](https://prometheus.io/docs/instrumenting/exposition_formats/) · [Node exporter textfile collection](https://github.com/prometheus/node_exporter#textfile-collector)

## What HybridTeam helped build

We asked the managed executor to implement `token_samples(run)` for HybridTeam's own usage exporter. The function reads input and output token counts from a receipt. It must preserve a reported zero and ignore missing or invalid counts. The original brief, the component revisions and the exact Python returned in `status.run.result` are available in this repository. The excerpt includes the runtime's 512 input tokens, 109 output tokens and empty tool-call list. [Read the first delivery](examples/usage-reader-receipt.json)

The executor for this lab experiment used Qwen2.5-Coder-7B-Instruct. The local Ollama receipt identifies the manifest, and the distributor licenses those model weights under Apache 2.0. A SUSE pilot needs internal clearance for the endpoint, project data and intended code use. SUSE removed the AI-assistant section of its public open source policy in October 2025. That public change leaves the internal authorization question open. [Model license at the inspected revision](https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct/blob/c03e6d358207e414f1eca0bb1891e29f1db0e242/LICENSE) · [SUSE policy change](https://github.com/SUSE/open-source-policy/pull/79)

| Delivery | Acceptance examples passed | What the checks found |
| --- | ---: | --- |
| First delivery, native model API | 6 of 8 | Correct ordinary and zero counts. Python's `isinstance(True, int)` also admitted a Boolean. |
| Revision attempt, same profile | 6 of 8 | The Boolean defect persisted. |
| Alternate, OpenAI-compatible API | 3 of 8 | The implementation expected an extra level of nesting in the receipt. |
| Integrated helper | 8 of 8 | We kept the first delivery's approach and required the count's exact type to be `int`. |

All three sessions completed on Substrate and returned their artifacts in the task. Together they reported 2,663 executor input tokens and 458 output tokens. Repository integration and acceptance testing happened in the checkout. Try the distinguishing example from the repository root with Python 3.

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

## Roadmap

| Operator question | Next capability | Acceptance |
| --- | --- | --- |
| Which API and tools are we using, and where do they slow down or fail? | Deploy a project-scoped read-only collector and instrument actual requests at elicitation, planning, model inference and the MCP gateway. Record requests, retries, errors, duration distributions and missing usage by stage, configured service and model. | A task with a real retry and a denied tool call shows each event once. Moving the model route changes its attribution. Missing provider usage remains distinguishable from zero. |
| Can we control spend before work starts? | Keep a durable per-project usage ledger with provider request IDs, pricing version, currency and billed-versus-estimated cost. Reserve a per-run allowance atomically against the project budget before dispatch, set a token/time ceiling, then reconcile actual usage and release the remainder. Include scheduled work in the same policy. | With one run's budget left, two simultaneous submissions cannot both spend it. A retry is accounted for once per actual provider request. The operator can explain an alert, a block and a provider invoice discrepancy. |
| Is a cheaper or faster configuration delivering acceptable work? | Compare executor and skill revisions by task category, duration, owner verdict, rework and tools actually used. Track worker CPU, memory and GPU utilization alongside model demand. Keep acceptable quality and grant requirements visible during routing. | Operators can compare runs of the same task and trace a high-cost outlier back to the receipt and acceptance result, within tenant permissions. |
| Can we follow one execution across the stack? | Correlate the task ID with executor, model gateway, tool calls and infrastructure in restricted logs and traces. Add OpenTelemetry export or a SUSE Observability StackPack after the per-stage signals exist. | From a slow task an authorized operator can identify the waiting worker, model request or tool operation. Raw prompts, user identities and individual task IDs stay out of Prometheus labels. |

Use service-level aggregates for dashboards and a tenant-restricted ledger for individual accounting. Budget enforcement belongs on the dispatch and provider paths where an operation can still be stopped. A retrospective metric alone cannot reserve funds. [Metric and label naming](https://prometheus.io/docs/practices/naming/) · [Architecture and resource measurements](architecture.md)
