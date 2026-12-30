# Evaluate Case suggestions offline

Check whether a reviewed Case reaches an applicable brief, when the controller credits a change and whether the plan changes. The [runner](../tools/evaluate_intake.py) uses the rendered controller, synthetic approvals, a simulated project API and scripted model replies. No person, live model or executor participates.

## Reproduce the comparison

Run from the repository root with Python 3.10+, PyYAML and Helm already installed. No cluster, model endpoint, credentials or network access are needed.

```sh
python3 -B tools/evaluate_intake.py --summary
python3 -B tools/evaluate_intake.py --suite extra --summary
python3 -B tools/evaluate_intake.py
python3 -B -m unittest discover -s tests -p 'test_evaluate_intake*.py'
```

Omit `--summary` on either suite for the full JSON report on stdout. Each task includes its request, target Case or abstention, rationale, input and draft digests, available revisions, offer, synthetic choices, confirmation receipts and changes relative to memory off. Use the task IDs in the report to inspect a failure. The report records hashes of the runner, fixtures, [Case proposals](examples/intake-cases.yaml), rendered controller and project inputs. The tests compare output across different Python hash seeds and check that the proposals stay unsigned.

## Interpret the report

The [main requests](../tools/evaluate_intake_tasks.yaml) and [additional contrasts](../tools/evaluate_intake_extra.yaml) have expected matches or an explicit expectation of silence. Each request goes through the same intake prompt and draft in three conditions.

| Condition | What the runner tests |
| --- | --- |
| Off | Memory disabled. The ordinary brief is confirmed without a Case. |
| Consult | The same controller setting with a read-only list of reviewed revisions. Availability cannot demonstrate that anyone read or used a Case. |
| Suggest | Memory enabled. The controller can suggest at most one Case. The runner simulates alternative choices on the same draft. |

Inspect `summary.relevance` for correct matches, missed targets and unwanted offers. A wrong source counts as an unwanted offer and a missed target. Eligibility controls stay separate from these scores. The [baseline fixture](../tools/evaluate_intake_before.json) supports `summary.comparison` only when the suite hash matches. Labels and baseline results remain outside retrieval.

Check `summary.arms.suggest.syntheticChoices` for three distinct observations.

1. **Brief changes.** Copying an offered criterion can change the text without an explicit decision.
2. **Attribution.** `status.caseDecision.used` requires an eligible revision and an explicit qualifying choice. An edit must preserve the reviewed text at the start of its block and the block at the end of the confirmed criterion. A related paraphrase can receive no credit. A retained sentence followed by conflicting instructions can still receive credit.
3. **Plan changes.** The comparison excludes the fingerprint and memory mode. These examples carry no executor pins. Use the [Case reuse check](case-reuse-check.md) for configuration attribution.

## Inspect matching rules

The [two unsigned proposals](examples/intake-cases.yaml) use `intakeActionPhrases` to require a literal phrase in a single outcome or context clause. For example, “command rename” ties the action to the command. Recognized English or Portuguese negation can veto a match, even in supporting material. `intakeOutcomeExclusions` applies only to the outcome. Both lists accept up to 20 comma-separated terms of up to five words each. Invalid settings suppress the offer.

Global `intakeExcludedTerms` apply across the brief and supplied material. Literal matching can miss paraphrases, suppress an unrelated phrase or offer a check for a tentative change. Check the `tentative` fixture and its reason in the full report. Changing a Case requires fresh [approval](catalog.md#approve-a-case-revision).

The [controller](../charts/hybridteam-catalog/files/case_intake.py) rechecks eligibility after an offer. If a review was withdrawn, inspect the confirmed text separately from attribution. These checks leave human consultation, delivery quality, rework and cost unmeasured.
