# Use HybridTeam to propose changes to HybridTeam

One operator can run up to two independent tasks against a pinned revision of this repository. Each task has one brief, one Python file, one acceptance criterion and a separate local regression test. The [batch manager](../tools/codex_work.py) creates a task record, dispatches the requests concurrently and saves a patch and receipt per task. **The operator decides what to integrate.** The review service has no write path to the checkout, Kubernetes or GitHub.

## What the first batch delivered

The [example batch](examples/codex-work.json) ran against `cde027b86008c2cc8096b2c647e6a741840f6862`. Both original modules failed their respective assertions. Both exact candidates passed. An integration check then matched the files in the working tree to the saved diffs and repeated the assertions.

| Task | Observable change | Independent check |
| --- | --- | --- |
| [Cache accounting](../workspace/hybridteam_workspace/metrics.py) | Studio and Prometheus distinguish zero cached tokens from a missing reading. Cache reuse stays inside reported input. | [Three inputs of ten, twelve cached, thirty counted](../workspace/tests/test_cached_inputs.py) |
| [File provenance](../workspace/hybridteam_workspace/delivery_inputs.py) | Inputs identifies the file and base commit. A matching dispatch receipt is required to show **Sent to executor**. | [Missing digest, altered digest, different commit and legacy tasks](../workspace/tests/test_file_provenance.py) |

The CLI reported 21,499 input tokens and 6,671 output tokens across the two completed turns. Both turns reported zero cached input. The runs overlapped for about 57 seconds. These figures describe this pair of requests only. They do not estimate prices, total development cost, review quality or throughput under load.

## Inspect the plan offline

Use a trusted checkout with full local Git history, Linux, Python 3.12 or newer, PyYAML and Helm. The regression sandbox uses Bubblewrap with unprivileged user namespaces, a merged `/usr` and `/usr/bin/python3`. Run from the repository root. The example deliberately selects the earlier commit so the checks can still reproduce the defects.

```sh
umask 077
work=$(mktemp -d)
base=cde027b86008c2cc8096b2c647e6a741840f6862
batch=docs/examples/codex-work.json
python3 -B tools/codex_work.py "$batch" --base "$base" > "$work/plan.json"
cat "$work/plan.json"
```

Review each task and the complete source at the selected commit with `git show "$base:workspace/hybridteam_workspace/metrics.py"` and `git show "$base:workspace/hybridteam_workspace/delivery_inputs.py"`. Check that the files and brief may be sent to the selected provider. The operator supplies the regression modules from the local workspace. Their SHA-256 values enter the plan. The adapter does not include their source in the prompt.

The profile `codex-patch-author` requests `gpt-6.3-astra` at `max` reasoning effort. Set the model and effort explicitly in your own batch if your account differs. The adapter records the requested model, without independent confirmation of provider routing. HybridTeam renders `revise-code` and `generate-evidence` version 1.0.0 from the pinned chart. This is a local selection of the packaged instructions. It grants no project approval or cluster permission.

## Dispatch deliberately

This command consumes the operator's Codex allowance. It uses the existing host login and the tested CLI 0.179.0. See [Codex non-interactive mode](https://developers.openai.com/codex/noninteractive/) and the [CLI adapter](../tools/codex_exec.py). Copy the digest of the plan you reviewed.

```sh
python3 -B tools/codex_work.py "$batch" --base "$base" \
  --run "$plan_sha256" --out "$work/receipts"
```

The manager refuses conflicting file scopes, a stale digest, an existing output directory or a baseline that already passes. A new directory permits a new billable batch. There is no distributed deduplication, cost reservation or automatically retried model call.

Each invocation starts in a fresh directory with a schema, in read-only mode with shell, apps, plugins, memories, web search and subagents disabled. It gets the task text, instructions, base and the single supplied file over stdin. Only one completed answer with exact, non-overlapping text replacements is actionable. A tool event, malformed answer or timeout fails that task. A sibling can still complete. The manager records selected fields from the CLI stream and discards raw events and diagnostics. A missing usage receipt means unknown use.

The [check runner](../tools/codex_check.py) puts only the selected module and trusted test under `/work` in a fresh network namespace. It mounts system software read-only and supplies no home directory, project tree or credentials. It limits test CPU, memory and elapsed time. This pilot targets small standard-library changes. The test and candidate share an interpreter, so these checks require code review and cannot establish safety against malicious code.

## Inspect, integrate and verify

Inspect `TASK/task.json` and `TASK/change.patch` in the batch output. A failed task can retain a rejected candidate. Check its recorded state before considering any change. On a separate integration checkout at the matching base, inspect each diff, then use `git apply --check` and `git apply` only for selected changes. This repository already includes the first two changes. Fresh generations can differ.

With both original receipts and their matching files in the checkout, check integration without a model call.

```sh
python3 -B tools/codex_work.py "$batch" --base "$base" --verify "$work/receipts"
```

Verification compares the plan, file and patch hashes, reconstructs the exact diff from the current file, then runs the independent test on both snapshots. It verifies consistency with operator-held records. It cannot authenticate the origin of records supplied by someone else.

### Review in Studio

Use the existing [Studio environment](../workspace/README.md) and installed UI dependencies.

```sh
export HT_STUDIO_DIST="$work/dist"
npm --offline --prefix workspace/ui run build -- --outDir "$HT_STUDIO_DIST"
workspace/.venv/bin/python -B workspace/lab/codex_review.py \
  --batch "$work/receipts" --credentials "$work/login.json"
```

Open the printed loopback URL and use the temporary account from the private file. Stop the server to remove the login. The file must be new and outside both the batch and UI build. Keep the results private because they include code and task text.

1. **Task studio** lists the parallel work. Open either task and compare the original lines with the proposed changes.
2. **Run checks** shows the original failure and candidate result. **Inputs** shows the file, commit and supplied skills. **Sources** shows the execution, plan and patch identifiers.
3. **Agent catalog** shows component snapshots. **Usage metrics** shows reported tokens and elapsed times. Owner evaluation remains unset.

For the two sample deliveries, [the browser walkthrough](../workspace/lab/rehearse-codex.cjs) takes the printed origin and login filename, optionally followed by a private screenshot directory. It needs the existing Rancher UI test dependencies and `CHROMIUM_EXECUTABLE_PATH`.

## Boundary with the shared project

The operator starts these local tasks from a file. They use Studio-compatible records on disk. They never enter the Substrate queue or change live CatalogEntries. The local actor `operator` is independent of any project user. The next step is to claim a confirmed Studio task, recheck project grants and the GitHub source at dispatch, and return evidence for the authenticated owner. Human assessment and Case promotion remain separate decisions. See the [roadmap](roadmap.md#use-hybridteam-on-itself).
