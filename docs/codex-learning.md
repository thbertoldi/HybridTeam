# Ask Codex what to keep from a delivery

Start the [local Studio pilot](studio-codex.md) with `--lessons` and set `HT_CODEX_LEARNING=1` in the launcher's environment. Keep `--documents` for direct tasks and for scopes containing only the project, model and effort. The switch is off by default. You can reopen the same private state and scope to inspect a completed run without another execution allowance.

```sh
HT_CODEX_LEARNING=1 workspace/.venv/bin/python -B workspace/lab/codex_pilot.py \
  --state "$work/state" --scope "$work/scope.json" --lessons
```

1. In **Curation → Deliveries**, open a successful task originally planned with memory enabled. **Learning proposal** shows the requested model, effort and project data. Opening a task only checks its receipt.
2. Inspect the excerpt. If you can share it, select the checkbox and **Ask Codex for a proposal**. This requests one extra, potentially billable turn through the operator's local Codex account. The requested model comes from the verified plan. The provider's actual routing is unknown.
3. Check the reasoning, evidence, future use and limits. Codex may abstain and explain why. **Learning call** shows reported input and output tokens separately from the delivery. Cached tokens are included in input. Missing readings remain unreported.
4. Choose **Save knowledge draft** or **Save skill draft** to create one private revision. Open the saved draft here or find it in **Drafts**. The draft keeps the task, execution, evidence, requested model and source. Reuse still requires owner acceptance of the exact delivery, separate approval of the revision and explicit selection on another task. No delivery, patch or draft is applied by this feature.

## What leaves Studio

- For a code change, Codex receives the module name, regression test name, original and candidate outcomes, and the operator's scoped acceptance criterion if it exactly matches the executed brief. The criterion states intent. The test result covers only the recorded check.
- For a document, Codex receives its summary, up to 2,000 characters of the artifact, the first three suggested checks and the first three limits. The receipt verifies the delivered text and format. A reviewer must still verify its claims.
- The learning turn excludes the original request, edited brief, materials, source code, diff, attachments, review comments and prior references as separate inputs. A document can quote its inputs. The server rejects oversized or suspicious excerpts and responses. Automated checks can miss private details. Review the displayed data before confirming.
- The adapter runs in a temporary directory with tools disabled and validates a single structured response. The private SQLite table `pilot_learning` retains the execution claim, receipt digest, outcome, validated proposal or abstention, reported usage and any link to the first saved revision. Protect the entire state directory. A proposal can persist even if you never save a draft.

## Confirmation and recovery

The local operator can inspect `GET /api/memory/learning/{task}`. A confirmed `POST` to the same path takes `execution`, `receipt` and `confirm: true`. The separate `POST /api/memory/learning/{task}/draft` takes `execution`, `receipt` and the returned `proposalDigest`. Studio verifies the source receipt again before calling Codex, retaining its response and saving a draft. The project account, prompt and model cannot be supplied by the browser.

A durable claim prevents a second model turn for the same execution, including after a timeout, invalid reply or restart. If the page loses contact, reopen the task or select **Check status**. An interrupted call may still have been billed. Existing rule-based receipt suggestions remain independent.

Run the offline checks from the repository root with a compiled Studio and the local Playwright dependency installed.

```sh
(cd workspace && .venv/bin/python -B -m unittest tests.test_pilot_learning)
node --test workspace/lab/check-learning.cjs
```
