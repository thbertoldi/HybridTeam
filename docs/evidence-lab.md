# From a verification plan to observed evidence

Start with a behavior a reviewer can recognize. For a draft based on a synchronized issue, change the issue while the author is editing. Check that the API refuses the stale submission, the text survives and no new task appears. The screenshot lets a person judge whether the warning is usable.

For automatic collection after a managed task, see the [Evidence Runner](evidence-runner.md). For a manual import, the executor **proposes** checks. The local lab **runs** a fixed scenario. The task owner **inspects and imports** the report, then assesses the delivery. Each step has its own record.

## Configure the skill

The [generate-evidence skill](../charts/hybridteam-catalog/skills/generate-evidence/SKILL.md) is versioned as `1.0.0` in the [optional catalog proposals](../charts/hybridteam-catalog/templates/evidence-proposals.yaml). Preview the two records locally from the repository root.

```sh
helm template review charts/hybridteam-catalog --kube-version 1.30.0 \
  --set workflow.enabled=true,workflow.evidenceProposals=true \
  --show-only templates/evidence-proposals.yaml
```

The option defaults to off. It adds two review-required entries to an enabled project. The existing profiles keep their versions and components. A project reviewer must approve each current generation before the profile can deliver with the skill. Previewing the chart makes no changes.

- To select it once, choose **Require specific skills → Generate delivery evidence** when confirming an engineering task with a compatible profile.
- To include it on every engineering delivery from a profile, choose **Engineering executor with evidence planning** or set **Evidence skill name** when registering a profile in Studio. Pin a skill with the `evidence.prepare` capability. Missing, disabled, unapproved or incompatible pins block that profile. Other eligible profiles can still serve tasks that do not require this skill.
- The skill grants no tools, browser, tenant access or right to assess the work. The existing engineering executor can return a proposed verification plan. A strict output request can preclude extra blocks.

The adapter supplies the numbered criteria. Studio renders a proposed plan only when it can match the selected skill and instruction digest with the dispatch receipt. Each row must reference a confirmed criterion and use `screenshots`, `test`, `measurement` or `flow`. For example, an executor might include the following lines.

```evidence-plan
C1 | screenshots | Change the issue and compare the edited text before and after the warning.
C2 | test | Pause the connection before submission. Expect HTTP 409 and zero new tasks.
```

The owner can choose a different type. Rows outside the contract remain ordinary text. The original result is always available under **Sources**. A proposal never starts a job or adds an observed check.

## Collect a report

Use an existing local Studio environment with the UI dependencies, Python environment and Playwright installation described in [the walkthrough](delivery-evidence.md#run-an-isolated-example). Build the UI you want to exercise. Only use a trusted local checkout. The process runs local project code with the operator's permissions.

```sh
export HT_STUDIO_DIST="$(mktemp -d)/dist"
npm --offline --prefix workspace/ui run build -- --outDir "$HT_STUDIO_DIST"
```

Open the completed task in **Task Studio → Supporting evidence → Add evidence → Import local lab result**. Choose a Studio scenario and expand **Collect this evidence locally**. Run the displayed command from the repository root. The target is a digest of the task and delivery binding. It contains no task text or credential and grants no access.

| Scope | What stays alive | When it ends |
| --- | --- | --- |
| `feature` | A dedicated Chromium process for one scenario | After the trial or an ordinary error |
| `persistent` | The Chromium process, environment ID and pinned build across multiple trials | At the trial or time limit, on input closure, on a detected build change or on error |

Both modes start each trial with a fresh browser context, session, local Studio API, temporary SQLite database and synthetic ENG-7 tracker. The persistent process does not retain project data for subsequent trials. The fixed scenarios compare two states of **the same build**. They do not compare versions of a codebase.

- `source-changed` changes the issue body with the same ID and timestamp, resynchronizes, and submits the old draft.
- `source-paused` pauses the connection while the author edits, then attempts submission against the same revision.

For repeated checks, start a persistent session and paste one line at a time from the attachment form. By default, the lab accepts up to 12 trials over 900 seconds (15 minutes).

```sh
node workspace/lab/evidence-lab.cjs persistent
```

The operator can set either limit at launch. For example, allow up to four trials over five minutes.

```sh
node workspace/lab/evidence-lab.cjs persistent --max-trials 4 --lifetime-seconds 300
```

`--max-trials` accepts whole numbers from 1 to 50. `--lifetime-seconds` accepts whole numbers from 1 to 3600. The lab prints the active limits when ready. The clock starts then and includes time spent waiting for input. Blank lines do not count. A new request cannot extend the session.

Press Ctrl+D on an empty line to close input early. The idle browser closes on EOF or expiry, even if no trial ran. Once either limit is reached, the lab discards queued requests and lets an active trial finish and clean up before closing Chromium. Start a new session to run additional checks. Completed reports remain available for review.

Each completed trial prints an output file path, environment ID, trial ID, HTTP status, submission count and draft observation. The JSON file includes the screenshots and their digests. The [runner](../workspace/lab/evidence-lab.cjs) fingerprints the compiled UI, API modules and exercise files before and after capture. A build change invalidates the trial. The exercise accepts no agent-provided shell command, URL, script or credential.

Run `node --test workspace/lab/check-lab-limits.cjs` for the [offline lifecycle checks](../workspace/lab/check-lab-limits.cjs). These use a disposable browser fixture to exercise the command line, limits, report fields and cleanup.

## Review and retain

Inspect the report and both captures before sharing. Choose **Lab result JSON**, provide a title and source note, then attach it to the same criterion. The server checks the delivery target, criterion, input revision relationship, times, file limits and capture digests. The report can show unexpected observations. An incomplete run or harness failure can end without a bundle. Check the operator output before interpreting missing results.

Studio identifies this as an **owner import**. The hashes help detect a changed file. The report does not authenticate the lab, prove that the tested code came from the requested Git commit or elevate the observations to runtime checks. Use **Inputs** to inspect the task's recorded inputs and **Lab environment and inputs** to inspect the separate build and tracker revisions. The human assessment binds the saved evidence revision. [Storage and retention](delivery-evidence.md#storage-and-access) apply after import. The operator controls the original file under the local temporary directory.

The [Evidence Runner](evidence-runner.md) can collect the same two scenarios automatically in Kubernetes after a managed agent delivers. The operator authorizes the exact task, plan, scenarios, build and image. A persistent Kubernetes tenant, arbitrary checkouts and model-triggered provisioning remain outside this pilot.
