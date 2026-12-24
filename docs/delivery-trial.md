# Does a retrieved project reference help the coding executor?

This local engineering trial compares actual Codex proposals for three changes to HybridTeam. The [earlier search trial](retrieval-trial.md) measured whether lookup found candidate references. This one follows the selected excerpt through prompt construction, generation, patch validation and testing.

## Result on December 24, 2026

**All nine proposals passed the primary checks on the first attempt.** All nine also passed the additional compatibility tests when replayed individually. The supplied reference changed the prompt on five calls. The experiment detected no improvement in test outcomes. It provides no basis for choosing a retrieval technology by code quality or cost.

| Lookup | References supplied | First pass | Input tokens | Output tokens | Worker time, three tasks |
| --- | ---: | ---: | ---: | ---: | ---: |
| Off | 0 | 3/3 | 33,835 | 8,210 | 175.906 s |
| Current | 2 | 3/3 | 34,138 | 6,715 | 146.260 s |
| Vector | 3 | 3/3 | 34,293 | 6,645 | 145.850 s |

Across the nine completed calls the CLI reported 102,266 input tokens, zero cached input tokens and 21,570 output tokens. [Individual results](examples/delivery-trial.tsv) include the prompt and patch digests. The plan digest was `cfe73873768a5256f1c587ebcde3e198b563759453540e5c21cf730e07a92441`.

- **Duration.** Both search methods selected the same unit-conversion note. All three patches were byte-identical, including the one produced without memory.
- **Cache.** Only vector search retrieved the note about token accounting for the Portuguese request. The other methods produced identical patches. The vector proposal moved a counter declaration. All satisfied the same criteria.
- **Read.** Both search methods selected the same trace-correlation note. The current lookup also offered a grant note in second place, which was excluded from the prompt. Identical prompts led to different patches. This task alone accounted for more than the total observed time difference between the off and vector conditions. A single completion per cell cannot establish a speedup.

The nine calls yielded six distinct prompts and six distinct patches. One synthetic note on traces provides general context about execution IDs but does not prescribe a fix. The existing instructions, code and fully specified briefs already convey much of the required information. Correctly retrieving a note, sending it and benefiting from it are separate observations.

**Integration finding.** The two metrics proposals in each condition touched the same function. Direct application of the second patch failed in all six orders. Standard three-way Git merges also conflicted. In a separate disposable exercise, inspection showed only concurrent insertions at the same locations. Keeping both additions resolved one conflicting region each for off and current, and two for vector. All three combined candidates then passed both primary tests and the compatibility checks adjusted to allow the two new series. No proposal was integrated into HybridTeam. This is a measure of overlapping work, not elapsed human rework.

**Next step.** Group changes to the same function before dispatch or plan the second task against the reviewed result of the first. For a stronger memory test, use additional tasks that require a prior project convention, repeat equivalent prompts and have a reviewer assess the distinct patches with the retrieval condition hidden. No owner has assessed these proposals. Time to acceptance and actual rework are unknown.

## Protocol fixed before generation

The [task file](../workspace/lab/retrieval/delivery.json) fixes commit `400639e31d2b96ddea28aaeed0d11abd569ec8c7`, the briefs, task order, local profile, review scopes and the original vector cutoff. The three new requests target two modules in that checkout.

| Task | Acceptance check | File |
| --- | --- | --- |
| Duration | [Reconcile elapsed seconds per delivery evaluation](../workspace/lab/retrieval/checks/duration.py), including a measured zero, a stale evaluation and incomplete timestamps | `metrics.py` |
| Cache | [Reconcile cached input per evaluation](../workspace/lab/retrieval/checks/cache.py), including a reported zero, missing data and invalid counts. The request is in Portuguese | `metrics.py` |
| Read | [Correlate a completed read with the right execution and tool call](../workspace/lab/retrieval/checks/read.py). Reject duplicate and missing IDs while retaining unrelated valid evidence | `delivery_inputs.py` |

Each task ran once under each policy. The order rotates policies across three blocks. The [runner](../workspace/lab/retrieval/delivery.py) executes serially. Every call uses the same starting commit, file and confirmed brief for that task, two rendered skills (`revise-code` and `generate-evidence`), and the same CLI profile. The requested model was `gpt-6.3-astra` at `max` effort through Codex CLI 0.179.0. The local receipts cannot independently attest to provider routing. There is no model seed or latency guarantee.

1. **Off** skips search and sends the brief without project memory.
2. **Current** calls the Studio lookup over the 26 synthetic revisions.
3. **Vector** queries the same revisions with the pinned multilingual encoder, exact cosine distance and the cutoff from the previous experiment.

The request alone drives search. The experiment selects the first available match without inspecting its expected usefulness. This simulates the choice for testing. The Studio operator still controls real use. If nothing qualifies, the prompt is identical to the off condition. Choosing a reference includes its excerpt as background. It never enables a new skill, tool, grant or model. The experiment uses synthetic review fixtures, private execution receipts and real source code. It writes no approvals.

Every legacy test passed on the pinned file. Every new primary test failed by assertion before dispatch. The agent received neither test source nor the expected patch. The [local worker](../tools/codex_work.py) asked for exact replacements, with no repository access or tool calls. It checked each proposed change separately in [Bubblewrap](../tools/codex_check.py). Each trial was allowed one attempt. A failed attempt remains in the sample.

## What the experiment can show

**Primary outcome.** Does the first delivered patch satisfy both the existing regression and the prewritten test? A test pass is technical evidence. Human assessment, integration time, time to acceptance and the impact on later tasks remain separate.

**Secondary analysis.** While generation was in progress we added a [compatibility sweep](../workspace/lab/retrieval/checks/metrics_sweep.py) covering 384 combinations of evaluation, generation, elapsed time and cache observation. It compares the complete JSON response and all previously emitted Prometheus lines against the original file. A [second evidence test](../workspace/lab/retrieval/checks/read_sweep.py) combines a valid qualified tool call with unrelated malformed or duplicate calls. The [replay](../workspace/lab/retrieval/verify_delivery.py) also tries applying both metrics patches in both orders on a disposable tree and running a standard three-way merge for each policy. These additional checks were outside the primary protocol.

The recorded duration runs from the worker start to the verified proposal or failure, including the model request and candidate test. It excludes planning, the initial baseline check, retrieval, secondary analysis and human review. Cached input is already included in input tokens. Token counts are CLI reports, with no monetary conversion.

## Reproduce

Follow [retrieval setup](retrieval-trial.md#reproduce-locally) through the two public model downloads. Use the same repository checkout and an isolated Python environment. The default command prepares a plan without invoking Codex.

```bash
export STUDIO_PYTHON="$trial/env/bin/python"
bash workspace/lab/retrieval/run.sh "$trial/model" --delivery > "$trial/plan.json"
```

Inspect every entry in `plan.trials`, the inputs at the pinned commit, allowed disclosures to the provider, requested effort and the nine-call allowance. The [standard pilot boundaries](codex-work.md) apply. The following command is optional and consumes the local operator's allowance. Use a new absolute directory and the exact `planSha256` from the reviewed plan. A new directory permits a new paid batch. The launcher refuses to reuse an existing directory or a stale digest.

```bash
bash workspace/lab/retrieval/run.sh "$trial/model" --delivery \
  --execute "$reviewed_digest" --out "$trial/batch" > "$trial/dispatch.json"
```

For a completed batch the following replay uses only the Studio Python dependencies, PyYAML, Git, Helm and Bubblewrap. It needs no database server, embedding model or Codex invocation.

```bash
(cd workspace && "$STUDIO_PYTHON" -B -m lab.retrieval.verify_delivery \
  "$trial/batch" "$reviewed_digest") > "$trial/verified.json"
```

Keep original receipts, diffs and hashes together in private storage. Use the digest recorded before dispatch. The verifier checks the selected plan, executor inputs, presence or absence of the supplied reference, execution identifiers and reconstructed diff. It repeats the tests on the original and on each candidate. Digest checks establish internal consistency within trusted local evidence. They cannot authenticate a third party's copy.
