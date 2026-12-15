# Does a reviewed Case reach the right brief?

The shipped matcher offered a relevant check on **4 of 8 target requests** and an unwanted check on **4 of 9 other requests** in this synthetic set. Both documented examples worked. A positive-only retry count still attracted a check that accepts zero. Keep the developer's choice explicit. These trials measure retrieval and attribution. The effect on delivery quality remains unknown.

## Reproduce the comparison

Run from the repository root with Python 3.10+, PyYAML and Helm already installed. No cluster, model endpoint, credentials or network access are needed.

```sh
python3 -B tools/evaluate_intake.py --summary
python3 -B tools/evaluate_intake.py
python3 -B -m unittest discover -s tests -p 'test_evaluate_intake*.py'
```

The second command emits the full JSON report on stdout. Each task includes its request, target Case or abstention, rationale, input and draft digests, available revisions, offer, synthetic choices, confirmation receipts and changes relative to memory off. Use the task IDs below to inspect a failure. The report records hashes of the runner, fixtures, [Case proposals](examples/intake-cases.yaml), rendered controller and project inputs. The tests compare output across different Python hash seeds and check that the proposals stay unsigned.

These results used catalog chart **0.3.5** at `2af5e2b`, Python 3.13.14, PyYAML 6.0.3 and Helm 4.2.4. The [runner](../tools/evaluate_intake.py) renders the local chart for Kubernetes 1.32 and checks the controller files against its ConfigMap. It runs the shipped [reconciler](../charts/hybridteam-catalog/files/workflow.py), catalog filtering, review checks, elicitation, classification and planner. An in-memory API supplies the rendered components, admission policy, binding and synthetic review states. It receives task status writes only. No Case decision is submitted.

Each [fixture](../tools/evaluate_intake_tasks.yaml) has three owner passages. Scripted model responses cite the outcome, context and constraints in order, supply an ordinary acceptance proposal and select a fixed capability. Model verification and runtime binding are simulated. There is no dispatch. The runner checks that the intake prompt, schema and passages match across all three arms. No clarification replies were needed with these scripted inputs.

## Three arms for each request

| Arm | What the trial provides | Observation across 17 requests |
| --- | --- | --- |
| Off | Automatic memory disabled, ordinary draft only | 0 offers |
| Consult | Same controller setting plus an unranked, read-only list of current reviewed project revisions | Both Cases available in 17 trials, 0 automatic offers |
| Suggest | Organizational memory enabled, controller selects at most one Case | 8 offers, 0 automatic draft changes |

Consultation is an opportunity constructed by the runner. The controller has one memory switch. No person was shown the list, and actual reading, choice and subsequent changes remain unobserved. The baseline planning branch in every arm confirms the ordinary draft mechanically to isolate the effect of the switch.

## Relevance against synthetic expectations

The targets and reasons are written in the task fixture. They never enter the model input or selection rule. An offer must name the target Case to count as a hit. A wrong source would count as both an unwanted offer and a missed target. Nine repeated eligibility controls are excluded from these rates.

| Requests | Tasks | Hits | Unwanted offers | Misses | Correct abstentions | Precision | Recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Retry counts and related tasks | 9 | 2 | 2 | 2 | 3 | 2/4 | 2/4 |
| Command migration and related tasks | 8 | 2 | 2 | 2 | 2 | 2/4 | 2/4 |
| Combined | 17 | 4 | 4 | 4 | 5 | 4/8 | 4/8 |
| Excluding the two documented examples | 15 | 2 | 4 | 4 | 5 | 2/6 | 2/6 |

The fractional timeout, explicit rejection of zero, unrelated UI review, flag-only rename and configuration reference correctly received no offer. The remaining errors suggest three changes to test.

| Failure | Fixture IDs | Candidate change |
| --- | --- | --- |
| Accepting zero or rejecting a permitted Boolean contradicts the request | `count-positive-only`, `count-boolean-alias` | Veto incompatible boundary requirements before presenting a check. Test positive-only values and explicit aliases. |
| The command stays unchanged or a directory is renamed | `guide-no-rename`, `guide-directory` | Require evidence that the command itself is being renamed. Abstain on a negated or ambiguous relationship. |
| Equivalent wording misses a required term, or a separate timeout or unchanged flag triggers a veto | `count-paraphrase`, `guide-paraphrase`, `count-near-timeout`, `guide-near-flag` | Try reviewed phrase alternatives and apply exclusions to the relevant clause. Retain the fractional timeout and flag-only controls. |

## Attribution, text and configuration

Each offer starts independent planning branches from the same draft. **Attribution is the controller's `status.caseDecision.used` flag.** The rows below are alternative scripted choices on the same eight offers. They cannot be added together as deliveries or interpreted as an acceptance rate.

| Synthetic action | Changed acceptance | Attributed use |
| --- | ---: | ---: |
| Ignore or dismiss | 0/8 each | 0/8 each |
| Copy the check without a decision | 8/8 | 0/8 |
| Explicitly accept the check | 8/8 | 8/8 |
| Edit the check to request an example | 8/8 | 8/8 |
| Declare an edit but add only “Keep the response concise.” | 8/8 | 8/8 |

The last branch shows why a receipt alone cannot establish meaningful reuse. The [decision check](../charts/hybridteam-catalog/files/case_intake.py) can confirm a changed criterion, a declared edit and a current source without establishing that the lesson survived. A practical next test would retain the edited Case line separately from independent changes to the ordinary criterion and compare it with an independent reviewer's judgment.

**Eligibility controls.** Unsigned, superseded, rejected, foreign-project, ambiguous and guard-unavailable inputs all suppressed offers. In the ambiguous trial four revisions remained consultable. In three more trials the initial offer was valid, then the review was revoked, a new generation was reviewed, or only foreign records remained. The scripted acceptance text survived all three transitions and none received use credit.

**Plan comparison.** The 17 tasks and 9 controls produced 78 intake runs and 133 plans including alternative choices. No effective plan field changed relative to memory off. The comparison excludes the fingerprint and the recorded memory mode. The fingerprint incorporates the brief and changes even for an ignored offer when the memory switch changes. Both examples lack executor pins, capability classification is fixed and the physical binding is simulated.

## What remains open

The examples and challenge requests are developer-authored diagnostics. A fresh held-out set and independent relevance judgments are still needed before estimating project performance. Measure actual consultation, harmful suggestions, delivery acceptance, rework, time and cost per accepted delivery in a separately authorized trial. The report leaves these observations unset. It makes no claim about live admission enforcement, model behavior, execution or human approval.
