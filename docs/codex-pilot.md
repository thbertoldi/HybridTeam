# Design a Studio regression with a candidate Codex harness

**Scope of this exercise.** One local Python test reproduces the stale-draft defect and passes on the corrected snapshot. This historical rehearsal only inspected CLI help. For the subsequent live CLI runs on two different changes to Studio, see [parallel patch proposals](codex-work.md).

The [exercise](examples/codex-pilot/task.md) uses a real [Studio source revision problem](task-inputs-check.md) with synthetic tracker and project data. The [candidate skill](examples/codex-pilot/design-tests/SKILL.md) develops the existing `design-tests` practice for `tests.design`. It lives outside the active catalog. A Studio test maintainer would own the candidate if selected. No maintainer or review is assigned here.

## Replay the reference test

From the repository root, use an existing Python 3.12 environment with the [Studio dependencies](../workspace/pyproject.toml). Set `STUDIO_PYTHON` to its interpreter if the environment is elsewhere. Both full commits must be present in local Git history.

```sh
export KUBECONFIG=/dev/null TMPDIR=/tmp
"${STUDIO_PYTHON:-workspace/.venv/bin/python}" -I -B tools/codex_trial.py
sha256sum docs/examples/codex-pilot/design-tests/SKILL.md docs/examples/codex-pilot/resync_regression.py
```

The [runner](../tools/codex_trial.py) uses local Git archives in separate disposable directories, including the two linked Python modules at each revision. It reads the same `TaskInputs` fixture from `47b5025:workspace/tests/test_task_inputs.py` for both. That fixture models the tracker, project and missing-task response in process, uses temporary SQLite storage and blocks socket connections. No checkout switch, download or live service is needed.

The [reference test](examples/codex-pilot/resync_regression.py) runs once per snapshot in a fresh interpreter. Its SHA-256 is printed once for the exact bytes supplied to both. The runner exits 0 only for the expected failing and passing pair. A missing snapshot, import error, unexpected status or different task count fails the replay.

| Local application snapshot | New key with the stale draft | Stored tasks at that point | Test exit |
| --- | --- | ---: | ---: |
| `645ebef72f6d6c07cc47a33729012ef868a4c7be` | HTTP 201, a second UID stored the old request against the same source | 2 | 1 |
| `47b5025524ba336fcffad4cd72a162c232dc2d44` | HTTP 409, source changed | 1 | 0 |

Both runs first accept an unchanged import and recover the same task on an exact retry after the description changes. The activity ID and timestamp stay fixed. Each client copies `sourceRevision` only if offered when the draft was opened. Sending that field unconditionally would make the older API reject an unknown field with 422 and miss the defect. On the fixed snapshot, explicit confirmation of the new revision allows the unused key and preserves the edited request. The count in the table precedes that confirmation.

This measures the API behavior at task creation. It leaves browser behavior, GitHub integration, remote dispatch, skill effectiveness and delivery quality unmeasured.

## Operator handoff for a future Codex trial

Local inspection used `codex --version`, `codex --help` and `codex exec --help` on `codex-cli 0.178.0`. With a disposable home under `/tmp`, the CLI warned that it could not create helper aliases there. Help still returned. A functioning executor, its sandbox and its access to a model remain unverified.

1. **Permissions.** Supply a scoped task, source and plan revision, explicit model/provider choice, budget, time limit and operator-controlled access. Check current eligibility again immediately before dispatch. A withdrawn skill or denied source should stop the run before inference. Permit reads of the exercise and disposable checkout only. Keep provider access outside the task shell and exclude personal configuration, real data, GitHub writes, cluster access and publication.
2. **Skill and checkout.** Supply the exact reviewed skill bytes and digest with the exercise and a disposable Git checkout of the affected source. Give the executor only the fixture setup and helpers. Keep historical test methods, the reference solution, corrected history and verifier outside that checkout. Explicitly provide the skill text to the executor and record how it was supplied. Discovery from this documentation directory has not been tested.
3. **Harness.** The help describes non-interactive `codex exec`, prompt input on stdin, `--cd`, `--model`, `--sandbox read-only`, `--ephemeral`, `--json` and `--output-last-message`. A first trial could request a test patch as output and let a separate verifier apply it. Use independent isolation and a clean execution identity. The help says `--ignore-user-config` still uses `CODEX_HOME` for authentication. No invocation with a task is part of the replay.
4. **Verification.** Review the returned patch for scope before running it. Apply only the candidate test in fresh copies. Run the same test bytes and fixed fixture on both commits, inspect the stale UID and retry controls, then discard the copies. Keep the reference replay independent. A later comparison without the skill on another task could assess whether the practice transfers.
5. **Receipt.** For a real run, capture the actual execution ID, source and skill revisions, effective permissions, harness version, model and provider, changed paths and patch digest, commands, exit codes, independent observations, failures and missing evidence. Redact sensitive content before retaining events. Record the owner's assessment and any rework separately. A green test never supplies human acceptance.
