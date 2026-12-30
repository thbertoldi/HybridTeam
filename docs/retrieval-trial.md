# Compare retrieval and delivery separately

Use the [project search guide](project-retrieval.md) to configure Studio. The optional comparison here uses a temporary PostgreSQL projection, synthetic approvals and an E5 encoder. It measures retrieval, prompt changes and withdrawal behavior independently of the optional coding experiment.

## Read the comparison

The [library](../workspace/lab/retrieval/library.tsv) and [requests](../workspace/lab/retrieval/queries.tsv) separate calibration, evaluation and regression targets. The [runner](../workspace/lab/retrieval/run.py) calibrates text and vector cutoffs on separate topics. The [search methods](../workspace/lab/retrieval/search.py) compare local lookup, PostgreSQL full-text search, exact cosine similarity with pgvector and reciprocal rank fusion. They return up to two candidates after checking eligibility. The comparison cannot isolate the effect of the database engine.

Read the [score definitions](../workspace/lab/retrieval/scoring.py) before interpreting a difference. Precision counts correct offers among all offers. Recall counts the expected request–revision pairs recovered. A correct answer alongside an irrelevant second result counts toward `queriesWithWrongOffer`. Only requests whose expected answer is silence can count toward `unwantedOnNegative`.

The [concurrency check](../workspace/lab/retrieval/load.py) adds [distinct revisions](../workspace/lab/retrieval/additions.tsv) and [English and Portuguese requests](../workspace/lab/retrieval/challenge.tsv). It also compares vector fallback on empty local results and reranking. Check explicit exceptions separately from unrelated requests. A withdrawal in SQLite must invalidate a previously ranked digest even while the SQL projection is stale. These tests use synthetic labels and local storage. They cannot establish the impact on delivery quality, deployment capacity or human review time.

## Reproduce locally

Use a full Git checkout including the base commit in [the task scope](examples/studio-codex.json), Linux with rootless Podman, Helm, Git, curl, uv and Python 3.12. Run from the repository root. Downloads are public. The [launcher](../workspace/lab/retrieval/run.sh) uses the pinned local image, a private socket, no container networking and a disposable database. The [encoder](../workspace/lab/retrieval/encoder.py) checks both artifact digests before loading. The current Studio environment and cluster are unnecessary.

```bash
set -eu
umask 077
trial=$(mktemp -d)
uv venv --python 3.12 "$trial/env"
uv export --locked --no-dev --no-emit-project --directory workspace --format requirements.txt > "$trial/studio.txt"
uv pip install --require-hashes --only-binary :all: --python "$trial/env/bin/python" -r "$trial/studio.txt" -r workspace/lab/retrieval/requirements.txt
podman pull docker.io/pgvector/pgvector@sha256:1d533553fefe4f12e5d80c7b80622ba0c382abb5758856f52983d8789179f0fb
mkdir "$trial/model"
base=https://huggingface.co/intfloat/multilingual-e5-small/resolve/614241f622f53c4eeff9890bdc4f31cfecc418b3/onnx
for file in tokenizer.json model.onnx
do
    curl --fail --location --retry 2 --output "$trial/model/$file" "$base/$file"
done
STUDIO_PYTHON="$trial/env/bin/python" bash workspace/lab/retrieval/run.sh "$trial/model" --scale 5000 > "$trial/results.json"
echo "$trial/results.json"
```

Omit `--scale 5000` to skip the optional load probe. Inspect `results` for each returned reference, `evaluation` and `groups` for [scoring](../workspace/lab/retrieval/scoring.py), `controls` for revocation, `plans` for paired prompts, and `latency` and `scale` for timings. The JSON includes input digests and the encoder revision.

Run the bilingual comparison separately with 2 to 8 readers. This mode also measures one reader and checks withdrawal after all timed lookups.

```bash
STUDIO_PYTHON="$trial/env/bin/python" bash workspace/lab/retrieval/run.sh "$trial/model" --concurrent 4 > "$trial/concurrent.json"
```

Inspect `groups` by language, family and request kind, `latency` by reader count and method, and `controls.withdrawal` per reader. For the optional patch comparison, keep the environment and model until that check is complete.

## Optional patch comparison

The [task file](../workspace/lab/retrieval/delivery.json) fixes the source revision, three briefs, profile, vector cutoff and order. The [runner](../workspace/lab/retrieval/delivery.py) compares no reference, local lookup and vector lookup for each task. It selects the first match for this experiment. In Studio the operator controls selection. The reference adds context and grants no additional authority.

Check [elapsed seconds](../workspace/lab/retrieval/checks/duration.py), [cached inputs](../workspace/lab/retrieval/checks/cache.py) and [read attribution](../workspace/lab/retrieval/checks/read.py) against the original and candidate. [Sample results](examples/delivery-trial.tsv) include the prompt and patch digests. Passing the checks in isolation leaves the integration of overlapping patches and human acceptance unresolved.

Use the setup above through the two public model downloads. The default command prepares a plan without invoking Codex.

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

The [replay](../workspace/lab/retrieval/verify_delivery.py) includes [metric compatibility checks](../workspace/lab/retrieval/checks/metrics_sweep.py), [read controls](../workspace/lab/retrieval/checks/read_sweep.py) and a separate integration check for the two proposals targeting the same function. Remove the temporary environment and model after retaining the results.
