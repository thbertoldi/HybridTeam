# Run one HybridTeam task from Studio

This source-checkout pilot lets a local operator turn an imported public GitHub activity into a proposed change to one HybridTeam Python file. Review the plan, send one request to Codex and compare the resulting diff with an independent regression check. The regular Studio service keeps its Rancher identity and execution path.

## What worked

The [example scope](examples/studio-codex.json) follows a [public change to usage reporting](https://github.com/thbertoldi/HybridTeam/commit/50b2bceaed764e6dae42883e308397c7efc50139). During the trial the repository had no issues. Studio imported 50 commits. A browser acting as the local operator entered a follow-up request, answered one fixed question and confirmed the resulting brief. The operator supplies the context, constraints and criterion through the scope and can edit the brief before dispatch.

The executor proposed [token counts by current delivery verdict](usage.md). The [regression](../workspace/tests/test_verdict_tokens.py) failed on the pinned original and passed on the proposed file. The integrated file matched the recorded candidate digest. The [API parity test](../workspace/tests/test_usage.py) also checks that the Prometheus samples agree with the project receipts. The CLI reported 11,285 input tokens, 1,425 output tokens and zero cached input tokens for this turn. The live task had no owner assessment at verification time.

The issue path, competing submissions, interruption recovery, assessments and [Case draft](codex-lesson.md) were exercised with synthetic fixtures. The shared cluster, automatic integration and GitHub writes are outside this trial.

## Start with planning only

Use a trusted full checkout on Linux with Git, Helm, uv, Node 22 and npm. Run from the repository root. The local launcher needs PyYAML to read the two skill templates at the selected revision. It is separate from the packaged Studio server.

```sh
umask 077
work=$(mktemp -d)
uv sync --locked --directory workspace
uv pip install --python workspace/.venv/bin/python --target "$work/extra" PyYAML==6.0.3
npm ci --prefix workspace/ui
export HT_STUDIO_DIST="$work/dist"
npm --prefix workspace/ui run build -- --outDir "$HT_STUDIO_DIST"
cp docs/examples/studio-codex.json "$work/scope.json"
PYTHONPATH="$work/extra" workspace/.venv/bin/python -B workspace/lab/codex_pilot.py \
  --state "$work/state" --scope "$work/scope.json" --lessons
```

Open the printed `127.0.0.6` URL on the same machine. The temporary credentials are in `$work/state/operator.json`. The directory must be private, external to the repository and separate from the web build. Keep the state private. It includes GitHub text, task history, code changes and local assessments. Stopping the service removes the login file. A restart with the same state invalidates prior sessions and generates a new login.

1. Under **Connections → Add connection**, name the connection, choose **HybridTeam on GitHub** under **Local pilot sources**, save and select **Sync now**. This uses public GitHub reads.
2. Select **Open activity → Draft task** on the configured item. For the example, enter “Extend HybridTeam usage metrics to show token consumption by delivery outcome.” Select **Start a task**.
3. Answer the question with “Add a Prometheus gauge for model input and output associated with the current owner verdict, including unassessed work.” Review the proposed context, constraints and acceptance check. Use one line for the criterion. Select **Confirm brief & plan**.
4. Inspect **Codex execution scope** and **Agent configuration**. The operator selects the source revision, file, check, profile, model and two skill revisions. The browser can change the request and brief. Editing the brief requires rebuilding the configuration.
5. Follow **Imported activity** back to the source and **Local task** to return. A local task link records Studio provenance separately from run identifiers in GitHub text.

The connector reads up to 50 recent commits on `main` and 50 recently updated issues or pull requests. Choose an imported commit that is an ancestor of `baseCommit` or an open issue by setting `kind` to `issue` and `key` to its decimal number as a string. Pull requests cannot trigger this pilot. If the example ages out of the import window, review and choose a new activity and an appropriate test. The GitHub activity explains the work. The separate `baseCommit` pins the actual code.

## Curate skills and knowledge locally

With `--lessons`, open **Curation** or select **Review memory suggestions** on a successful delivery. Project memory lives in the private Studio state directory. The pilot has one local operator. A review here applies to that directory only. The two editable examples below the saved items come from the usage change and regression tests at `09dcec7`.

| What you want to preserve | Where to start | Handoff |
| --- | --- | --- |
| A repeatable method | **Skill** or **Adapt a copy** on a profile skill | Describe the trigger, instructions, limits and source. Preview and download `SKILL.md` or an unsigned, disabled `CatalogEntry` for [project review](catalog.md#read-a-skill-and-trace-its-use). |
| A project fact and its limits | **Knowledge** | Record the audience, verified fact, counterexample and source revision. Download the Markdown note. The project must still select an authorized source, publish the reviewed content and configure its access. |
| A specific task and outcome | **Review deliveries** | Assess the exact evidence on the task. With acceptance and opt-in, [prepare a Case draft](codex-lesson.md). Reuse requires approval of the stored revision. |

Expand **Try a request** in **Curation**. Enter an example outcome and choose **Find suggestions** to test retrieval without creating a task or invoking Codex. Unapproved drafts are excluded. See [storage, retrieval and production options](project-memory.md).

### From an execution to a reviewed reference

1. **Inspect the source.** The [receipt check](../workspace/lab/pilot_memory.py) proposes a procedure and a finding after an eligible local run. On startup it also checks earlier successful runs planned with memory enabled in the same state directory. It checks the execution claim, recorded inputs, patch, test and evidence. It skips incomplete records. Reopening the same run keeps previous revisions and decisions.
2. **Read the limits.** A procedure describes how to reproduce the failure and check a candidate. The note identifies the file, baseline and candidate. Only a recognized test checksum adds specific assertions about token counts. The extractor uses deterministic rules. It reads no personal memory files or chat logs and makes no model call. **Provenance & review history** lists the task, owner, execution, component versions and evidence hashes. Manual drafts carry the author's citation without a verified delivery link.
3. **Decide what to keep.** When an eligible item of the same kind cites the same file and test, **Compare an existing item from this check** shows one possible match. Check its scope and exception. If the evidence corrects that item, choose **Open existing item** and **Edit draft**. Keep the original delivery link and cite additional evidence in **Source and revision**. For a distinct procedure or observation, use the proposed item or start a new one. If the evidence only explains this delivery, dismiss the suggestion to keep it in history. Preview and save a private revision. Unsaved edits disappear on reload or sign-out. Keep private details and credentials out of drafts. The input checks cannot detect every secret.
4. **Review the exact revision.** A derived proposal stays blocked until the owner accepts the exact delivery evidence. The same local operator can make both decisions. Acceptance leaves the proposal pending. Inspect **Published locally** and **Latest revision** separately. Saving or dismissing R2 keeps an eligible R1 available. Compare the two before confirming **Approve for local use**. Approval replaces the published revision for this item in this state directory. Manual notes also need explicit approval. A conflicting edit or changed review requires a refresh.
5. **Select on another task.** During clarification the Studio looks for approved references matching the request. When the brief opens it looks again using the outcome. The brief defaults to **No reference**. Use **Refresh references** after editing the outcome or **Browse all references** to inspect the full eligible list. Choose one eligible revision under **Reviewed reference (optional)**, inspect the excerpt and rebuild the plan. A changed plan requires confirmation. If dispatched, the [executor](../tools/codex_exec.py) sends the excerpt and its revision metadata as optional background. This grants no tools, installs no skill and leaves the profile intact. The CLI's personal memory stays disabled.
6. **Verify attribution.** **Delivery → Inputs → Reviewed reference** shows the snapshot, its hash and whether the executor receipt matches the plan. The excerpt excludes the source citation, underlying patch, review history and delivery comment. A run can include the reference without improving its result. Compare against a separate task without the reference before drawing conclusions about quality.

### Withdraw or restore a revision

If the published text could lead to a wrong decision, open **Curation**, select the item and use **Withdraw revision** under **Published locally**. Check the revision number and choose **Confirm withdrawal**. This works immediately even with a newer draft open. The draft stays in place. Earlier approvals remain inactive. Refresh references and rebuild plans that selected the withdrawn revision.

To recover text, open **Provenance & review history**, expand the desired revision and choose **Restore R1 as draft** for R1. A withdrawn or dismissed latest revision also offers this action directly. Restoring copies the exact text and origin into a new revision. All intervening revisions and decisions stay in history. Check the source, compare the result and approve the new revision separately. Restoration alone leaves the published selection unchanged.

The pilot rechecks the stored revision, source import, connection, evidence and local approval before dispatch. Withdrawal cannot retract a request already sent. Plans and receipts retain their snapshots. Opening the state without `--lessons` disables these local endpoints and prevents dispatch of a plan that depends on them. The GitHub checks for the new task still apply. A previously spent scope cannot be reused for a second call.

The [local tests](../workspace/tests/test_studio_dispatch.py) use synthetic tasks and a simulated executor. One test plans a documentation change using a reviewed finding from a code correction. A billing request hits the stated exception and receives no suggestion. The test checks selection and scope at planning time. Separate tests check prompt attribution, restart, replacement, withdrawal during dispatch preparation and restoration. Shared-project identity, distributed enforcement and the effect of reuse on human assessments remain open.

## Authorize a single call

Stop the planning server and review the scope file, the entire selected file at the pinned commit, both skills and the local test. Use only content the operator may send to the model provider. The tested setup uses Codex CLI 0.179.0 with a working host login, Bubblewrap with user namespaces, a merged `/usr` and `/usr/bin/python3`. The [local adapter](codex-work.md#dispatch-deliberately) requests the model recorded in the plan. Provider routing is unverified.

```sh
PYTHONPATH="$work/extra" workspace/.venv/bin/python -B workspace/lab/codex_pilot.py \
  --state "$work/state" --scope "$work/scope.json" --lessons --allow-one-run
```

Sign in again and open the confirmed task. **Run with Codex** spends the operator's allowance. The CLI receives the brief, request, materials, base commit, selected file, skill instructions and any explicitly selected reference. The model returns exact replacements. The operator runs the independent test against the original and candidate in separate Bubblewrap processes. The web service never applies the patch to the checkout.

| Boundary | Behavior |
| --- | --- |
| Before the call | Verify the task owner, revision and confirmed plan. Rebuild the prompt from pinned inputs. Check the CLI and require an assertion failure on the original. Read the exact GitHub object again. A changed or closed issue, ambiguous truncated record, paused source or changed connection revision stops dispatch. |
| Local claim | Recheck the source, session and task in SQLite and claim one execution ID per scope digest in this state directory. Concurrent claims cannot both succeed. A new directory or changed scope can authorize a separate call. This is a local limit with no distributed budget enforcement. |
| Interruption | A previously running task becomes failed on restart with its ID preserved. Inspect the receipt before considering another call. If a hard stop leaves `operator.json` behind, verify the service has stopped and move the stale login aside before relaunching. An in-flight provider call cannot be revoked by pausing the source. |
| Review | **Delivery** shows the diff. **Run checks**, **Inputs** and **Sources** separate the regression evidence from the model's suggested check. **Usage metrics** links to the recorded run. An operator can submit one assessment on a successful delivery with matching evidence. With `--lessons`, an explicit acceptance and opt-in allow an unsigned, disabled Case draft. |

## Verify without model traffic

```sh
(cd workspace && PYTHONPATH=tests .venv/bin/python -B -m unittest \
  test_studio_dispatch test_github_dispatch test_pilot_lesson test_verdict_tokens test_usage)
```

The [browser checks](../workspace/lab/check-codex-pilot.cjs) use synthetic data, the built Studio and the Playwright dependency in `tests/rancher-ui`. Set `CHROMIUM_EXECUTABLE_PATH` to an installed browser and run `node --test workspace/lab/check-codex-pilot.cjs`. Neither suite requires a GitHub account, a live cluster or a Codex turn.
