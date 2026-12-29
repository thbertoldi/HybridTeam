# Does a reviewed Case reach the right brief?

On the original 17 synthetic requests, the revised matcher and Case settings reduced unwanted offers from **4 to 0** and increased correct offers from **4 to 6**. On 14 additional contrasts, unwanted offers fell from **8 to 1**. A command rename still under discussion attracted a suggestion. Keep the developer's choice explicit. The effect on delivery quality remains unknown.

## Reproduce the comparison

Run from the repository root with Python 3.10+, PyYAML and Helm already installed. No cluster, model endpoint, credentials or network access are needed.

```sh
python3 -B tools/evaluate_intake.py --summary
python3 -B tools/evaluate_intake.py --suite extra --summary
python3 -B tools/evaluate_intake.py
python3 -B -m unittest discover -s tests -p 'test_evaluate_intake*.py'
```

Omit `--summary` on either suite for the full JSON report on stdout. Each task includes its request, target Case or abstention, rationale, input and draft digests, available revisions, offer, synthetic choices, confirmation receipts and changes relative to memory off. Use the task IDs below to inspect a failure. The report records hashes of the runner, fixtures, [Case proposals](examples/intake-cases.yaml), rendered controller and project inputs. The tests compare output across different Python hash seeds and check that the proposals stay unsigned.

The baseline at `dfa437f` reproduced the original `2af5e2b` results on chart **0.3.5**. Both comparisons used Python 3.13.14, PyYAML 6.0.3 and Helm 4.2.4. The [runner](../tools/evaluate_intake.py) renders the local chart for Kubernetes 1.32 and checks the controller files against its ConfigMap. It runs the shipped [reconciler](../charts/hybridteam-catalog/files/workflow.py), catalog filtering, review checks, elicitation, classification and planner. An in-memory API supplies the rendered components, admission policy, binding and synthetic review states. It receives task status writes only. All review states are synthetic and discarded in memory.

Each [fixture](../tools/evaluate_intake_tasks.yaml) has three owner passages. Scripted model responses cite the outcome, context and constraints in order, supply an ordinary acceptance proposal and select a fixed capability. Model verification and runtime binding are simulated. There is no dispatch. The runner checks that the intake prompt, schema and passages match across all three arms. No clarification replies were needed with these scripted inputs.

## Three arms for each request

| Arm | What the trial provides | Observation across 17 requests |
| --- | --- | --- |
| Off | Automatic memory disabled, ordinary draft only | 0 offers |
| Consult | Same controller setting plus an unranked, read-only list of current reviewed project revisions | Both Cases available in 17 trials, 0 automatic offers |
| Suggest | Organizational memory enabled, controller selects at most one Case | 6 offers, 0 automatic draft changes |

Consultation is an opportunity constructed by the runner. The controller has one memory switch. No person was shown the list, and actual reading, choice and subsequent changes remain unobserved. The baseline planning branch in every arm confirms the ordinary draft mechanically to isolate the effect of the switch.

## Relevance against synthetic expectations

The [original requests and labels](../tools/evaluate_intake_tasks.yaml) are unchanged. The [additional contrasts](../tools/evaluate_intake_extra.yaml) were labeled and replayed against the old matcher before revising the rules. Both sets are visible development examples. Neither has independent human judgments.

The [archived offers](../tools/evaluate_intake_before.json) list only tasks that received an offer, the source commit and content hashes. After each fresh run the runner checks the suite hash and rescores those offers against the same targets. Inspect `summary.comparison.before`, `summary.comparison.changes` and `summary.relevance`. A changed suite disables the historical comparison. Neither the archive nor the target labels enter retrieval. A wrong source counts as both an unwanted offer and a missed target. The nine repeated eligibility controls stay outside these rates.

| Requests | Rules | Hits | Unwanted offers | Misses | Correct abstentions | Precision | Recall |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original 17 | Before | 4 | 4 | 4 | 5 | 4/8 | 4/8 |
| Original 17 | Revised | 6 | 0 | 2 | 9 | 6/6 | 6/8 |
| Original 15 excluding documented examples | Before | 2 | 4 | 4 | 5 | 2/6 | 2/6 |
| Original 15 excluding documented examples | Revised | 4 | 0 | 2 | 9 | 4/4 | 4/6 |
| Additional 14 | Before | 2 | 8 | 4 | 0 | 2/10 | 2/6 |
| Additional 14 | Revised | 4 | 1 | 2 | 7 | 4/5 | 4/6 |

### How the revised rules work

The [two proposals](examples/intake-cases.yaml) retain their required terms and add two optional reviewed settings. `intakeActionPhrases` requires one literal multiword phrase within a single clause of the outcome or context. For example, “command rename” ties the change to the command. A directory rename and an unrelated mention of a command no longer suffice. As of 0.3.7 a matching phrase in a clause with a recognized English or Portuguese negation vetoes the offer, even in supporting materials. `intakeOutcomeExclusions` restricts competing subjects to the requested outcome, so a separate timeout or an unchanged flag in the context can coexist with a valid request. Both lists use the same comma-separated terms as the existing rules, up to 20 entries and five words per entry. Invalid settings suppress the offer.

Global `intakeExcludedTerms` still apply across the brief and supplied material. The revised examples include incompatible boundaries such as a positive-only count and a Boolean alias. Existing records without the new settings retain their matching behavior. Use the revised controller before considering the changed settings for a project. A changed Case requires a fresh human review of its exact generation.

**Remaining errors.** The original suite missed `count-paraphrase` and `guide-paraphrase`. The additional suite missed `retries-budget` and `command-passive`. The sole remaining unwanted offer, `tentative`, described a possible future rename alongside a request about a released format. A useful next experiment would test whether the change is in scope and confirmed before adding more synonyms. Literal negation can also veto an unrelated phrase in the same sentence.

## Attribution, text and configuration

Each offer starts independent planning branches from the same draft. **Attribution is the controller's `status.caseDecision.used` flag.** The rows below are alternative scripted choices on the same six offers from the revised original suite. They cannot be added together as deliveries or interpreted as an acceptance rate.

| Synthetic action | Changed acceptance | Attributed use |
| --- | ---: | ---: |
| Ignore or dismiss | 0/6 each | 0/6 each |
| Copy the check without a decision | 6/6 | 0/6 |
| Explicitly accept the check | 6/6 | 6/6 |
| Edit the check to request an example | 6/6 | 6/6 |
| Declare an edit but add only “Keep the response concise.” | 6/6 | 0/6 |

Version 0.3.5 credited all eight unrelated edits in the original suite. With 0.3.6, unrelated edits changed the brief but received zero credit across the six original and five additional offers. The [controller](../charts/hybridteam-catalog/files/case_intake.py) checks that the edited block is present at the end of the confirmed criterion and retains the reviewed text at its start. Adding a short example passed on all eleven offers. This is a conservative text check. It can miss a faithful paraphrase or accept a later sentence that subtly reverses the meaning. A reviewer must still assess the effect on delivery quality.

**Eligibility controls.** Unsigned, superseded, rejected, foreign-project, ambiguous and guard-unavailable inputs all suppressed offers. In the ambiguous trial four revisions remained consultable. In three more trials the initial offer was valid, then the review was revoked, a new generation was reviewed, or only foreign records remained. The scripted acceptance text survived all three transitions and none received use credit.

**Plan comparison.** The original 17 tasks and 9 controls produced 78 intake runs and 123 plans, compared with 133 plans before the change. Each offer adds five alternative choices. The additional suite produced 42 intake runs and 67 plans. No effective plan field changed relative to memory off. The comparison excludes the fingerprint and the recorded memory mode. The fingerprint incorporates the brief and changes even for an ignored offer when the memory switch changes. Both examples lack executor pins, capability classification is fixed and the physical binding is simulated.

## What remains open

The examples and challenge requests are developer-authored diagnostics. A fresh held-out set and independent relevance judgments are still needed before estimating project performance. Measure actual consultation, harmful suggestions, delivery acceptance, rework, time and cost per accepted delivery in a separately authorized trial. The report leaves these observations unset. It makes no claim about live admission enforcement, model behavior, execution or human approval.
