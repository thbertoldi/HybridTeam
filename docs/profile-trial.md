# Choose a fixed executor before testing specialization

The [rehearsal](../tools/profile_trial.yaml) has synthetic, public data. Dates encode a simulated time split. The two engineering executors currently differ in model protocol and share the local weights. Requiring the same four skills in every request gives a fixed configuration for each executor. Compare a specialized configuration against the strongest eligible fixed option in validation. Selecting the cheapest run after seeing the test answers would favor the selector.

## Freeze the comparison

Run at the repository root with Helm, Python and PyYAML. The command renders the project catalog locally. It makes no model calls and submits no tasks.

```sh
python3 -B tools/profile_trial.py > /tmp/profile-validation.json
PYTHONPATH=tests python3 -B -m unittest test_profile_trial test_delivery_cost
```

For a real study, replace the public YAML with an authorized private file and pass `--study /private/study.yaml` to both commands that use the trial tool. Reserve later work before tuning any rules. Assign every derivative, translation, earlier Case and example a common lineage. Keep lineages used to develop the system outside the test set. The tool rejects shared lineage, duplicate normalized inputs and dates on the wrong side of the cutoff. A person must check semantic duplicates and earlier exposure. Keep answers, check implementation and the review key outside the model workspace.

Save the validation manifest and its trial digest before any evaluation. This binds the full study including the unreleased tasks, currency and rate, verifier labels, rubrics, minimum acceptance rates, repetition policy and profile definitions rendered by Helm. The test prompts and applicability labels are absent from the manifest. Send only the brief and supplied materials to the executor. Pass the named profile as `preferredAgent` with the pinned `requiredSkills`, memory off, through the usual project checks. At collection, compare the actual model, runtime, skills and instructions to the frozen profile. The digest identifies the study design. It cannot authenticate a runner, a verifier binary or a reviewer.

## Record every repetition

The example fixes three repetitions for each of four validation tasks and each profile. Keep one row per slot. Preserve retries in the same [delivery receipt](delivery-cost.md). Record terminal failures and incomplete work too. Compare proposals blind to the agent, using the same family rubric and source material. Record a human verdict separately from the required independent checks. Never infer approval from execution status.

Supply `--results /private/validation.json` with an array of rows containing the following fields.

| Field | Meaning |
| --- | --- |
| `trial`, `profile`, `configuration` | Manifest digest, executor name and its profile digest |
| `task`, `repeat`, `verifier` | Validation task ID, 1-based repetition and the frozen verifier revision |
| `checksPassed`, `critical` | Explicit Boolean observations for required checks and critical harm |
| `receipt` | One receipt with task ID `<task>/<repeat>`, its family, evaluation or null, and all attempts with agent name and globally unique IDs |

Stop at the predeclared count. A missing slot, wrong revision or reused bill line invalidates the comparison. A pending review or incomplete cost prevents selection. A critical failure, acceptance despite failed checks or a family below its quality floor disqualifies the profile. Compare the remaining profiles by total cost per accepted delivery, resolving exact ties by profile ID. Report no winner if none qualifies. The example requires two of three acceptances per family. Its small sample exercises the procedure only. A real study must set its own quality and stopping rules before opening any results.

Save the winner separately and evaluate it unchanged on the sealed test set. Keep the direct agent, family policy and contextual choices with and without reviewed experience as distinct comparisons. These commands stop at validation. The bundled unit tests simulate prices and verdicts in memory.
