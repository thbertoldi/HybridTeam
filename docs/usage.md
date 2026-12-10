# Project usage and budget controls

In Task Studio, open **Task studio → Usage metrics**. The browser shows Prometheus text for the signed-in project's retained executor receipts. The backend checks the user's permission to list `EngineeringTask` records and reads them through the same Rancher session. A deployment or target label in the monitoring system should identify the project. Run IDs and user names stay in the task records.

| Metric | What it measures |
| --- | --- |
| `hybridteam_recorded_model_tokens{provider,model,direction}` | Reported executor input and output tokens, including valid zero counts. `provider` is the kagent provider binding. In the lab, both Ollama and the OpenAI-compatible binding reach the same local model. |
| `hybridteam_observed_tool_calls{tool}` | Tool-call events in recorded executor sessions. A tool that was available but never called produces no sample. An event records an invocation. Inspect the receipt for its outcome. |
| `hybridteam_run_receipts{usage}` | How many retained receipts report both token directions (`complete`), one (`partial`) or neither (`unreported`). Runs that consumed tokens and then failed still contribute if a receipt exists. |

These are **gauges over the current records**. Removing a task can reduce a value. Missing usage stays unknown. Charges, retries hidden by a provider, unrecorded runs and elicitation or Liz calls are outside this snapshot. A local provider label such as `OpenAI` identifies the API binding and carries no billing implication.

The Studio serves `GET /api/metrics` to an authenticated task reader. An operator can also render the same snapshot from an authorized downstream Kubernetes context without a Studio browser session. Run from the repository root with Python 3.

```sh
kubectl -n "$PROJECT_NAMESPACE" get engineeringtasks.hybridteam.local -o json \
  | python3 workspace/hybridteam_workspace/metrics.py
```

For a scheduled textfile collection, check the exit status of both commands and write the successful snapshot to a temporary file in the collector directory before renaming it to a `.prom` file. An empty series and a failed collection have different meanings. No scrape job is installed by the Blueprint today. [Prometheus text exposition](https://prometheus.io/docs/instrumenting/exposition_formats/) · [Node exporter textfile collection](https://github.com/prometheus/node_exporter#textfile-collector)

## What HybridTeam helped build

We gave the managed engineering executor the contract for `token_samples(run)`, a function in this exporter. It returned source code in the task and used zero external tools. We tested three deliveries against the same eight examples. The first two passed six, including the ordinary input and output counts, but treated Python booleans as integers. The third passed three and misread the shape of a receipt. We integrated the first implementation with a stricter count check, added the project endpoint and verified all eight examples. The exercise consumed 2,663 reported executor input tokens and 458 output tokens. The integrated regression tests run outside the managed agent. The task status records completion of the runtime session. The independent checks establish whether the code meets the brief. [Exporter](../workspace/hybridteam_workspace/metrics.py) · [Regression tests](../workspace/tests/test_metrics.py)

## Roadmap

| Operator question | Next capability | Acceptance |
| --- | --- | --- |
| Which API and tools are we using, and where do they slow down or fail? | Deploy a project-scoped read-only collector and instrument actual requests at elicitation, planning, model inference and the MCP gateway. Record requests, retries, errors, duration distributions and missing usage by stage, configured service and model. | A task with a real retry and a denied tool call shows each event once. Moving the model route changes its attribution. Missing provider usage remains distinguishable from zero. |
| Can we control spend before work starts? | Keep a durable per-project usage ledger with provider request IDs, pricing version, currency and billed-versus-estimated cost. Reserve a per-run allowance atomically against the project budget before dispatch, set a token/time ceiling, then reconcile actual usage and release the remainder. Include scheduled work in the same policy. | With one run's budget left, two simultaneous submissions cannot both spend it. A retry is accounted for once per actual provider request. The operator can explain an alert, a block and a provider invoice discrepancy. |
| Is a cheaper or faster configuration delivering acceptable work? | Compare executor and skill revisions by task category, duration, owner verdict, rework and tools actually used. Track worker CPU, memory and GPU utilization alongside model demand. Keep acceptable quality and grant requirements visible during routing. | Operators can compare runs of the same task and trace a high-cost outlier back to the receipt and acceptance result, within tenant permissions. |
| Can we follow one execution across the stack? | Correlate the task ID with executor, model gateway, tool calls and infrastructure in restricted logs and traces. Add OpenTelemetry export or a SUSE Observability StackPack after the per-stage signals exist. | From a slow task an authorized operator can identify the waiting worker, model request or tool operation. Raw prompts, user identities and individual task IDs stay out of Prometheus labels. |

Use service-level aggregates for dashboards and a tenant-restricted ledger for individual accounting. Budget enforcement belongs on the dispatch and provider paths where an operation can still be stopped. A retrospective metric alone cannot reserve funds. [Metric and label naming](https://prometheus.io/docs/practices/naming/) · [Architecture and resource measurements](architecture.md)
