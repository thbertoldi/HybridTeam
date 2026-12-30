# Review a delivery in Task Studio

Choose **Task history** in managed Studio or **History** in the local pilot to [trace a criterion back to its source](task-history.md) or follow the task from intake through the owner’s decision.

For the [local Codex pilot](studio-codex.md), open **Result**. A code task compares the original and proposed file on the same test. A document task offers its sources, the full text and, where available, a passage for the selected criterion. The task owner can request changes or accept the delivery. Project memory has a separate review in **Curation**.

For a managed run, open a project task. **Evidence to look for** explains how to check the planned work. After a run, **Execution result** shows the delivery alongside the confirmed acceptance criteria. Put one criterion on each line when confirming a task. Studio numbers the nonempty lines in order.

For example, a change to an issue importer can have three criteria. Compare the screens before and after a source change. Check that a stale draft receives HTTP 409. Measure p95 latency under the same load. Each benefits from a different kind of evidence, even within one task.

In the local document reader, a complete `flow` block with a single line of two to ten labels separated by `->` appears as a diagram. The original text is available. The diagram illustrates the proposed flow. A link to a passage, a diagram or a predicted evidence type never counts as an independent execution check. In either Studio, open a criterion and select **Add evidence**. The local pilot accepts manual attachments for successful code and document tasks before owner review. The managed Studio also supports lab imports and automated observations.

## Start with exceptions

Read **Agent claims** and **Runtime** separately. A receipt from the destination only describes that request. The review lists criteria with differing test values or unexpected lab results first, then missing evidence, then other observations. Select a row to inspect its source or add what is missing. A textual difference can mean two equivalent answers. A matching observation can still use the wrong revision. The task owner decides.

Choose **Source comparison or test observation** to record a source comparison or test observation. Explain how you obtained the values. **Owner report** identifies a manual attachment. The summary highlights the text between the common beginning and ending, starting the excerpt near the first difference for long reports. An ellipsis indicates omitted text. The excerpt displays line breaks as ↵ and tabs as ⇥. Open the attachment to read the complete values and conditions.

On a planned task, **Delivery contract** describes the expected artifact and [how it could be checked](task-contract.md). The summary keeps the original criterion numbers when ordering the evidence. An unavailable receipt prevents the summary from asserting that evidence was checked.

## Choose a view

| Work | What Studio shows | What to verify |
| --- | --- | --- |
| Interface | Before and after PNGs with keyboard zoom and actual size | Same initial state, interaction and viewport. Is the next action clear? |
| Code change or review | Supplied material and returned text side by side. A unified diff highlights added and removed lines. | Does the patch address the defect? Can a regression test reproduce it? |
| Documentation | Source, proposed document, headings, lists, code and optional flows | Can a reader follow the procedure with the documented interface? |
| Architecture or infrastructure | Ordered flow and original proposal | Where do trust boundaries, permissions and failure handling apply? |
| Test design | Proposed inputs and expected results | Which cases were actually executed, on which revision? |
| Performance | Values with the same unit, bars and absolute difference | Check workload, environment, sample size and whether a higher value is desirable. |
| CI report | Parsed fields, runtime checks and recorded destination responses | Compare expected and observed values. Inspect the actual operation and response. |

Studio uses the committed plan's capabilities and selected skills. English and Portuguese terms in the confirmed outcome and acceptance criteria add hints for interfaces, infrastructure, design, performance and regression tests. These rules can miss synonyms or match a negated phrase. They affect presentation only. The selected criterion suggests an attachment type, which the owner can change. Other work keeps the general review view.

1. **Result** presents the whole executor response. The [Substrate adapter](../charts/hybridteam-catalog/files/run_substrate.py) suggests formats when compatible with the request. A proposed test or diagram remains a claim.
2. **Criterion attachments** filters runner observations and owner attachments by criterion. **Add evidence** accepts two screenshots, a flow, a before/after measurement with a unit, an expected/observed test report, a [GitHub or GitLab link](#link-an-external-result) or a [local lab result](evidence-lab.md). Record the source, revisions and conditions. Remove sensitive content and embedded metadata before sharing. Every authorized task reader can inspect the attachments.
3. **Inputs** connects the task to the current import and catalog entries. Expand snapshots to read the request, confirmed brief, materials and recorded skill instructions. Compare the recorded versions with the current records before drawing conclusions.
4. **Run checks** lists observations from the runtime for the whole task. A successful dispatch or a returned artifact alone cannot establish that a criterion was met.
5. **Sources** retains the original result and receipt, execution ID, plan fingerprint, source revision when present, attachment references and review digests. A missing comparison is visible. Studio never fills it with an inferred observation.
6. **Owner evaluation** starts with no verdict. Choose **Accepted** or **Needs work** and write an assessment of the whole delivery. Studio records the decision against the evidence revision. Reuse of a [Case](case-draft.md) requires separate human approval of the specific Case revision.

## Inspect a comparison

The count above the criterion shows how many criteria have supporting material. A link or a capture counts as material even if the observation is unexpected. The count says nothing about acceptance. Open **Review guide** for task-specific advice.

Open a screenshot and use **Before** or **After** to switch within a pair. **Previous image**, **Next image**, the arrow keys and a horizontal swipe in fit mode move through all pairs in the delivery. The viewer identifies the criterion and current position, including when crossing to another criterion. Home and End select the first and last image. Escape returns focus to the original capture.

The [Evidence Runner](evidence-runner.md) can attach observations automatically after a successful managed engineering run. The runner label identifies the local collector. Open **Lab environment and inputs** to see **Tested Studio commit** when the runner recorded it. Owner-imported lab results carry a separate label. Neither changes a runtime check or submits an assessment.

## Link an external result

Choose the criterion, open **Criterion attachments → Add evidence** and select a type under **External links**. Paste the page URL and enter a title. In **Source and conditions**, explain what to inspect and which revision it concerns. For example, link a pull request and the Actions run for its head commit separately so reviewers can compare the revisions.

| Evidence type | API `content.kind` | Example `content.url` |
| --- | --- | --- |
| GitHub pull request | `pull-request` | `https://github.com/owner/repo/pull/42` |
| GitHub Actions run | `github-actions-run` | `https://github.com/owner/repo/actions/runs/42` |
| GitHub issue | `github-issue` | `https://github.com/owner/repo/issues/42` |
| GitHub commit | `github-commit` | `https://github.com/owner/repo/commit/0123456789abcdef0123456789abcdef01234567` |
| GitLab issue | `gitlab-issue` | `https://gitlab.com/group/project/-/issues/42` |
| GitLab commit | `gitlab-commit` | `https://gitlab.com/group/project/-/commit/0123456789abcdef0123456789abcdef01234567` |
| GitLab merge request | `gitlab-merge-request` | `https://gitlab.com/group/subgroup/project/-/merge_requests/42` |
| GitLab pipeline | `gitlab-pipeline` | `https://gitlab.com/group/project/-/pipelines/42` |

Studio accepts these HTTPS page formats on github.com and gitlab.com, including GitLab subgroups. Use at most 300 characters. A commit needs its full lowercase hexadecimal ID (40 or 64 digits). Other pages need a positive numeric ID (up to 13 digits). Omit credentials, ports, query parameters, fragments and trailing slashes. For an Actions job, use the parent run page.

Every project reader sees the URL and **Owner link · unverified**. Studio checks the format only. It never fetches the destination or turns model text into links. Opening the link in a new tab requires the reader’s own access at the provider. The evidence digest covers the recorded URL and note. The destination may change, and the link establishes no check outcome or proof that the agent made a change.

## What an input label proves

| Label | Basis |
| --- | --- |
| Imported for intake | Origin recorded at task creation. The link opens the current import, which can have changed. |
| Check adopted or Plan adapted | A matched Case decision credited the check or a Case contributed component pins. Each link identifies the Case and the historical revision is shown separately. |
| Recorded on task or Selected in plan | The task contains the input or the plan includes a skill. A matching dispatch receipt is absent. |
| Sent to executor | The digest matches a field sent in the execution request, or the skill name, version, instructions and digest match the execution receipt. This says nothing about the model's reliance on that input. |
| Digest mismatch | The current snapshot differs from the recorded dispatch. Inspect the source and receipt. |
| Read at destination | A completed project report call matches the record, resource, execution and successful destination receipt. Denied operations appear under Run checks. |

Older receipts can establish fewer facts. [Input attribution](../workspace/hybridteam_workspace/delivery_inputs.py) keeps missing evidence explicit. The task holder's imported lab report carries its own input revisions under **Lab environment and inputs**.

## Formats for agents

The review accepts ordinary text. These optional fenced blocks give an agent a way to illustrate its explanation in place. The renderer supports up to four recognized blocks in the first 48,000 characters, 2–10 ordered steps in a flow, and 1–24 rows per test table. The three cells of a test row are the case name, input and expected result. Omit the header.

```flow
Read draft -> Compare issue revision -> Request confirmation
```

```test-cases
Stale draft | Same issue ID and changed body | HTTP 409, no new task
Retry | Same key and same request | Existing task returned
```

Use a `diff` fence for a requested patch. Documents support simple Markdown headings, bullet lists and fenced code. Studio interpolates text into its own templates. It never executes agent markup, visits embedded URLs or applies patches. The [evidence skill](evidence-lab.md) adds proposed checks for each criterion. The local lab can produce screenshots and API observations. An owner can import them, or the local [Evidence Runner](evidence-runner.md) can collect them in Kubernetes. Independent runner authentication and export to a pull request remain future work.

## Run an isolated example

Use the existing [Studio environment](../workspace/README.md) and installed UI dependencies. From the repository root on Linux, run the following in a terminal.

```sh
export KUBECONFIG=/dev/null
export HT_STUDIO_DIST="$(mktemp -d)/dist"
npm --offline --prefix workspace/ui run build -- --outDir "$HT_STUDIO_DIST"
workspace/.venv/bin/python -B workspace/lab/review_fixture.py --isolated-origin
```

Open the printed loopback address and sign in with `fixture` in both fields. The dedicated loopback address keeps existing Studio cookies on 127.0.0.1 separate. The fixture uses the built Studio and its real local API and SQLite store. The downstream project, identities, permissions, receipts and evaluation responses are simulated. It makes no outgoing connections. Stop it with Ctrl+C to discard the project.

Append a route to the printed address to go directly to an example.

| Route | Try this |
| --- | --- |
| `/#/task/migration` | Check a migration guide against a command that returns an unknown option. |
| `/#/task/regression` | Inspect a test observation that contradicts the delivery and another criterion with no observation. |
| `/#/task/draft` | Attach a screenshot pair under the first criterion. Switch to the second for a test observation and the third for latency. |
| `/#/task/design` | Compare proposed tests to the runtime checks. |
| `/#/task/guide` | Inspect a document and flow as a reader of another person's task. |
| `/#/task/change` | Compare supplied code to a proposed patch. |
| `/#/task/speed` | Attach two measurements and check that zero is preserved. |
| `/#/task/ci` | Inspect a failed check and the denied destination operation. |
| `/#/task/plan` | Inspect guidance before any execution. |

For the automated walkthrough, use the same build and the Playwright dependencies in `tests/rancher-ui`. Set `CHROMIUM_EXECUTABLE_PATH` if needed. The test starts its own disposable server, generates synthetic screenshots and submits a synthetic request for rework. Set `HT_REVIEW_INPUT` to a directory with `before.png` and `after.png` to substitute sanitized captures, or `HT_REVIEW_SHOTS` to save screenshots of the review. Use `STUDIO_PYTHON` for a Python environment outside `workspace/.venv`.

```sh
node --test workspace/lab/check-evidence.cjs workspace/lab/check-criterion-evidence.cjs workspace/lab/check-activity-history.cjs
(cd workspace && .venv/bin/python -B -m unittest discover -s tests -p 'test_evidence.py')
PYTHONPATH=tests python3 -B -m unittest test_engineering
```

## Storage and access

The [Studio API](../workspace/hybridteam_workspace/evidence.py) derives `deliveryReview` on a fresh planned task or terminal task with a receipt. The same project identity must be able to read the task on every request, including each image. Adding material requires the owner, downstream patch permission, the current UID and resource version, a matching execution and an open assessment. A receipt without a matching execution ID cannot receive attachments.

- `POST /api/tasks/{name}/evidence` accepts a criterion, title, source note and typed content with the current UID, revision and evidence digest. The limits are 12 attachments per delivery, 3 MiB per request and 1 MiB per PNG, up to 4096 pixels per side and 8 megapixels. Studio checks PNG framing and checksums. It does not decode or redact the image.
- SQLite stores the metadata and references. For PNGs the operator can choose an [S3-compatible object store and retention period](artifact-storage.md). An object write and the reference transaction have separate failure modes. For managed projects a conditional Kubernetes patch records the ordered IDs in `hybridteam.local/review-items`. Each ID includes the task and source identity, confirmed inputs, plan, execution, receipt, submitter and content hashes. A hash detects changes but cannot attest to the origin of an owner's observation.
- `GET /api/tasks/{name}/evidence/{id}/{before|after}` serves a referenced image after checking the current execution, stored record and image digest. The task JSON contains descriptors only.
- When evidence is attached, Studio requires `evidenceDigest` on evaluation. It validates the references and image bytes and saves `hybridteam.local/reviewed-evidence` with the verdict in one conditional patch. A conflict requires reinspection. Older clients can still evaluate a delivery without attachments. The Rancher extension and direct Kubernetes clients do not enforce this Studio-specific review contract.

Keep one persistent Studio database per project and protect its files and backups. A failed Kubernetes patch can leave an unreferenced row, invisible in Studio. Stored rows are capped at 24 per delivery including such rows. Removing a task does not erase its images. Set a retention window and schedule the cleanup command. Expired captures remain visible as metadata and cannot support a new decision.
