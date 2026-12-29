# Cost and supervision per delivery

Use the [offline calculator](../tools/delivery_cost.py) to answer two questions for one batch. How much did all attempts cost per accepted delivery? How many deliveries did people accept per hour of active supervision? The report keeps failures, rework and pending reviews in view. It requires Python and a checkout of HybridTeam. It makes no network calls.

## Start with a retained execution

From the repository root, import the [saved token-reader example](examples/usage-reader-receipt.json) and inspect its report. The excerpt omits the task and execution IDs, so the example supplies local labels for them.

```sh
python3 -B tools/delivery_cost.py --from-task docs/examples/usage-reader-receipt.json \
  --currency USD --family code --task-id reader --attempt-id original \
  | python3 -B tools/delivery_cost.py
```

The receipt reports 512 input tokens, 109 output tokens and zero tool calls. There is no bill, price sheet, supervision log or current acceptance in the excerpt. The cost and hourly rate remain `null`. The task counts as pending.

For an authorized `EngineeringTask` export or [local batch task.json](codex-work.md), run the first command alone with its path, currency and family. Omit the ID options when the record includes them. Save the resulting batch privately, fill the measured fields and pass that file to `python3 -B tools/delivery_cost.py`. Keep the input for later reconciliation. The output includes derived amounts and summaries and has a different shape.

The importer uses [Studio's usage reader](usage.md#studio-usage-api), including its check that the evaluation matches the current generation. It drops prompts, results, credentials and tool arguments. A failed dispatch with an execution ID can survive a controller restart without a worker receipt. Its usage and charges stay unknown. The importer cannot recover earlier attempts from one snapshot.

## Record a task

The [fixed-profile trial](profile-trial.md) expects a task entry under `receipt` for each independent task and repetition. The same entry fits the `tasks` list below. For a retry, append an attempt to the existing entry in chronological order. Keep the final owner verdict on the task. The following illustrative batch contains one accepted review.

```json
{
  "currency": "USD",
  "humanMicrosPerHour": 60000000,
  "tasks": [{
    "task": "api-01",
    "family": "api-review",
    "evaluation": "accepted",
    "attempts": [{
      "id": "run-1",
      "phase": "Succeeded",
      "agent": "api-reviewer",
      "costs": {
        "selection": 0,
        "inference": {"observedMicros": 100000, "source": "invoice-1/line-1"},
        "tools": 0,
        "verification": {"estimatedMicros": 10000, "source": "check-v1"},
        "operations": 0,
        "lab": 0
      },
      "activeSeconds": {
        "specification": 0, "clarification": 0, "intervention": 0,
        "review": 60, "correction": 0, "curation": 0
      },
      "waitSeconds": 30
    }]
  }]
}
```

The result is USD 1.11 per acceptance, including USD 1 of estimated labor. The 30 seconds of waiting stay outside the 60 seconds of review. That yields 60 accepted deliveries per active hour for this one illustrative observation.

- Use one currency and one labor rate per batch. A micro is one millionth of the named currency. Enter nonnegative integers. Use short identifiers for tasks, families, attempts and sources. The calculator rejects repeated task IDs, attempt IDs and observed bill lines anywhere in a batch.
- Use `Succeeded`, `Failed`, `TimedOut`, `Blocked` or `Cancelled`. Only a final `Succeeded` attempt may have an owner verdict of `accepted` or `needs-work`. Use `null` without a verdict. The report separates successful attempts awaiting review (`pending`) from tasks that ended without a delivery (`noDelivery`).
- In `costs`, attribute search and agent choice to `selection`, execution model calls to `inference`, external calls to `tools`, checks to `verification`, runtime overhead to `operations` and the allocated share of offline experiments to `lab`. Include all failed calls. Allocate shared expenses once, documenting the allocation in the source. Each stage accepts one charge or reconciled subtotal. Keep the underlying lines with its source ID.
- Give each charge one basis. Use `observedMicros` with an invoice line ID or `estimatedMicros` with a revision of the estimate. Replace an estimate when its invoice arrives. Use the bare number `0` for a confirmed stage without a charge. A bill of zero still carries its observed source. Omitted or `null` stages remain unknown.
- Enter active person-seconds for each activity. Split shared review time across attempts so the same attention is counted once. Enter zero when no activity occurred. Track waiting independently. Elapsed run time (`durationMs`) can include concurrent work and waiting, so it never supplies either value.

### Estimate inference from token counts

An attempt may include `usage` with `inputTokens`, `cachedInputTokens` and `outputTokens`. For a token-priced model replace its inference line with an explicit, applicable rate sheet. This synthetic example uses micros per million tokens.

```json
{"source": "prices-v1", "perMillionMicros": {
  "inputTokens": 1000000, "cachedInputTokens": 500000, "outputTokens": 3000000
}}
```

With 200,000 inputs including 100,000 cached and 50,000 outputs the estimate is USD 0.30. Cached inputs are charged once at their own rate. An unknown cached count leaves the estimate unknown unless both input rates match. A reported zero cached count needs no cache rate. Missing input or output counts leave this estimate unknown. The calculator rounds each inference or labor estimate to the nearest micro, with ties rounded up.

## Reconcile the batch

Run the [synthetic examples](../tests/test_delivery_cost.py) offline.

```sh
PYTHONPATH=tests python3 -B -c 'import json, test_delivery_cost as sample; print(json.dumps(sample.example()))' \
  | python3 -B tools/delivery_cost.py
PYTHONPATH=tests python3 -B -m unittest -v test_delivery_cost
```

| Attempt | Simulated invoice (USD) | Estimates including labor (USD) | Active seconds | Wait seconds | Outcome |
| --- | ---: | ---: | ---: | ---: | --- |
| API review, first | 0.33 | 0.67 | 60 | 90 | Failed |
| API review, retry | — | 1.50 | 120 | 210 | Accepted |
| Migration guide | 0.50 | 0.60 | 60 | 60 | Pending |
| Batch | 0.83 | 2.77 | 240 | 360 | One accepted |

Inspect `tasks[].attempts` for the underlying lines and `missingCosts`. Task summaries, `byFamily` and the batch `summary` count the same work at different levels. At USD 36 per hour, labor contributes USD 2.40 of the estimates. All three attempts cost USD 3.60 together. One acceptance in four active minutes gives 15 per active hour. These are provisional ratios while the guide awaits review.

| Counterexample | Expected report |
| --- | --- |
| Add a test proposal with 300 reported inputs and no price | Usage remains on that attempt. Known invoice and estimate subtotals survive. `totalMicros` and `costPerAcceptedMicros` are null. |
| The only deliveries failed or await review | Retain spending. Cost per acceptance is undefined. With measured positive supervision time, the observed acceptance rate is zero. |
| An hour has no price | Report active seconds and known money separately. Unpriced active work leaves the total unknown. |
| A correction was not timed | Preserve `knownActiveSeconds`. Full active time and `acceptedPerHumanHour` stay unknown. Zero measured active time also gives no hourly rate. |

Compare batches with the same task mix, difficulty, risk and observation period. Check quality and unresolved reviews before ranking costs. The report depends on supplied records and declared rates. It does not authenticate invoices, enforce a budget or discover unreported provider retries.
