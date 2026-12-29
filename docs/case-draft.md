# Draft a Case from an accepted engineering run

A task owner evaluates a delivery. A curator can then prepare a draft. A project reviewer decides whether a stored revision can be reused. Accepting a delivery alone never publishes a Case.

## In Task Studio

Open an eligible task and choose **Share a lesson → Prepare a Case draft** below the owner evaluation. Supply a new Case name, a version, the lesson, its scope and a counterexample. Opt in for this draft, select **Preview Case**, inspect the JSON and select **Download draft**. Editing the fields invalidates the preview. Submission and approval are separate operations.

Open **When may this Case influence agent selection?** to supply required phrases and exclusions. A narrative-only draft remains readable once registered. To allow the planner to use the pinned components, add a [scope rule](catalog.md#scope-for-engineering-work) before submitting the revision for review. The offline tool below produces a narrative draft that can be extended with those settings.

The preview requires task list and read access and permission to create catalog entries. The Studio reads the task again through Rancher with the current account. It checks the project, UID and resource version before building the proposal. A stale selection must be reviewed again. The API never writes the proposal to Kubernetes. The account and run must meet the conditions below.

![A synthetic task and the unsigned Case preview](images/studio-case-draft.png)

## From a trusted local export

The [command-line tool](../tools/draft_case.py) uses the same checks on one exported EngineeringTask JSON file. It runs offline with the Python 3 standard library.

Inspect the recorded run and its owner assessment first. Write three short, public sentences in your own words. State the lesson, when it applies and a situation where following it would be wrong. For example, checking integer counts and validating a duration require different boundaries.

```sh
python3 -B tools/draft_case.py task.json --opt-in \
  --name retry-counts --version 1.0.0 \
  --lesson "Check zero separately from Boolean values." \
  --applicability "Python integer counts." \
  --counterexample "A duration can include fractions."
```

Use `-` instead of the file name for standard input. A successful command prints one unsigned CatalogEntry JSON document to standard output. It neither saves nor submits the draft. Choose a fresh Case name in the source namespace. Use a lowercase DNS label and a short version such as `1.0.0`. Each curator sentence must fit on one line within 240 characters. Keep credentials and personal data out of arguments, shell history and the draft. The tool rejects common sensitive patterns. Review all public text yourself.

## What the tool checks

- Each invocation requires `--opt-in`. The exported plan must record organizational memory as enabled.
- The controller must have observed the task's current generation. Only completed, successful, tool-free engineering runs with passing checks qualify. The owner's recorded `accepted` verdict and comment must match the submitted evaluation. Unassessed and `needs-work` runs are excluded from this first increment.
- The tool recomputes the [plan fingerprint](../charts/hybridteam-catalog/files/adaptation.py) and [execution ID](../charts/hybridteam-catalog/files/workflow.py). It checks the selected model, harness, runtime and skill revisions against the [execution receipt](../charts/hybridteam-catalog/files/run_substrate.py). The export is evidence of internal consistency. Offline checks cannot authenticate its origin or verify current access.

## Review before reuse

The draft contains the curator text, task UID, observed task generation, execution ID, accepted verdict and catalog version pins for the selected agent and components. The task generation includes the assessment. The execution ID identifies the run. Prompts, materials, skill instructions, output, assessment comments, identities and destination grants stay out of the draft.

The applicability and counterexample are guidance for a reviewer. They do not configure automatic [intake suggestions](elicitation.md#offer-an-acceptance-check-from-a-reviewed-case). Inspect the source task and pins before proposing the draft through your project's normal catalog process. A project reviewer must [approve the exact stored generation](catalog.md#approve-a-case-revision). A compatible approved Case can guide executor selection. Live component availability, policy and runtime binding checks still apply.
