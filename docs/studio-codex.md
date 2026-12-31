# Run a task from Studio with Codex

Clear to Humans Studio keeps delivery review and the decision to reuse an experience separate. Set `HT_STUDIO_LOCALE=pt-BR` to offer Brazilian Portuguese on first use. The language switch saves that browser's preference. The language of a request controls the wording of the local pilot's question, regardless of the interface setting. Language detection uses a small Portuguese and English vocabulary. The executor is instructed to follow the request language. The original receipt and technical identifiers stay unchanged.

Start with the outcome you need. The local pilot can produce a document from a brief or propose a scoped change to Python code in this repository. [Use a project policy](project-work.md) for internal code requests, eligible issues and commits with task-specific tests. Use the fixed GitHub profile below for a prepared regression suite. Review the scope, confirm a model call and inspect the result before deciding whether it meets the brief. The regular Studio service keeps its Rancher identity and execution path.

For a Kubernetes delivery, [configure the agent destination](../deploy/agents/README.md) and set `HT_CODEX_AGENT_KUBERNETES` **before planning**. The catalog and confirmation show the agent runtime and any check tool. Review what goes to the cluster and what goes to the model. The signed-in CLI stays on the Studio host. The execution view tracks the agent Job and, for Python tasks, separate checks of the original and proposed versions. Missing or changed cluster authorization stops the run.

Set `HT_CODEX_CONVERSATION=1` to let the owner [discuss a verified delivery](delivery-conversation.md) in **Result**. Opening the conversation is free of model calls. Each submitted question authorizes one additional call. Also set `HT_CODEX_FOLLOWUP=1` to [design and run an additional test](delivery-conversation.md#request-an-additional-test) before the decision. To run these additional tests in a project namespace, follow the [Kubernetes setup](../deploy/followup/README.md) and set `HT_CODEX_FOLLOWUP_KUBERNETES` to the absolute path of the private destination file. This setting applies only to additional tests.

## Start a document task without a repository

Use the Studio sources on Linux, uv, Node 22, npm and a signed-in Codex CLI 0.180.0. No Git checkout of a target project, Helm, source connection or cluster is required. Run from the source root. This example uses the pilot's fixed local project identity. Choose a model and effort available to the operator.

```sh
umask 077
work=$(mktemp -d)
uv sync --locked --directory workspace
npm ci --prefix workspace/ui
export HT_STUDIO_DIST="$work/dist"
npm --prefix workspace/ui run build -- --outDir "$HT_STUDIO_DIST"
printf '%s\n' '{"project":"thbertoldi/HybridTeam","model":"gpt-6.3-astra","effort":"max"}' > "$work/scope.json"
workspace/.venv/bin/python -B workspace/lab/codex_pilot.py \
  --state "$work/state" --scope "$work/scope.json" --documents --lessons
```

Sign in at the printed loopback URL using the credentials in `$work/state/operator.json`. Keep this private directory outside the checkout and web build. It holds the materials, deliveries and review history. Reuse the same directory and scope to reopen the project.

1. In **Task studio**, select **New task** if both execution paths are available. Describe the analysis, procedure, specification or other text you want. Use [**Find similar deliveries**](project-retrieval.md) to compare previous work. **Start a task** asks about the audience and intended outcome.
2. Refine the brief, supply materials and put one acceptance criterion on each line. The evidence preview follows edits without calling an agent. A topic match suggests what to check. It makes no claim about the supplied proof. Optionally select an approved reference. Confirm the plan and inspect exactly what the author receives.
3. **Run with Codex** authorizes one potentially billable turn for that task. The author has no tools or repository access. Each new document task needs its own confirmation. The `--allow-one-run` switch only controls the separate GitHub path. To offer both paths, add `--documents` to the full GitHub scope below.
4. Review the summary, text, suggested checks and limits. Select a criterion to read a passage. The author can identify one exact quote per criterion. The reader suppresses missing, repeated or ambiguous matches. Older documents may identify a section by its explicit criterion ID. Select **Document** to see the entire artifact or **Materials** to check its inputs. A matched passage locates a claim. Studio verifies the receipt, inputs and saved text. Check factual claims against independent evidence. A document can contain up to 256 KiB of UTF-8 text. An oversized result fails validation without truncation.
5. Optionally enable [learning proposals](codex-learning.md) at startup with `HT_CODEX_LEARNING=1` and `--lessons`. A separate confirmation sends the displayed excerpt for one additional turn. The operator can save a draft before assessing the delivery. Only an accepted delivery and a separately approved revision can make this draft eligible for selection.

By default, login credentials change on restart. For a stable test login, put one non-empty password line in the operator-owned regular file `$work/state/admin-password` (mode 0600, directory 0700) and add `--local-admin`. The login name `admin` identifies the same pilot operator on `127.0.0.6`. It grants no Rancher or cluster privileges. A restart revokes old sessions. Keep this listener private and never forward it.

## Import public project activity

With `HT_PUBLIC_FORGES=1`, the local pilot offers anonymous reads from public GitHub.com and GitLab.com projects in **Connections**. Choose a provider, project and branch. The server resolves the canonical project and checks the branch. Saving the connection allows activity imports only. Sync checks access again. Public imports have no run associations and cannot authorize execution. Only the operator-selected GitHub activity can open the code path. Private, self-hosted and local sources use the [managed Studio configuration](../workspace/README.md). The opt-in is disabled by default.

## Scoped engineering delivery

For a scoped code profile add `explain-delivery` after `revise-code` and `generate-evidence` in the operator's `skills`. Add a `delivery` object containing `files` (the editable Python modules, starting with the scope's `file`) and `dependencies` (additional modules for the isolated check only). Paths are regular Git blobs from `baseCommit` in `charts/hybridteam-catalog/files/` or `workspace/hybridteam_workspace/`. Linux operators choose the trusted test module in `workspace/tests/`. No request controls a command or adds a path.

Give each expected behavior its own line in the scope's `acceptance`. Define the corresponding `test_c1_*`, `test_c2_*` and subsequent methods in that module. The planner maps confirmed criterion text back to the authorized test group. Reordering retains the link. Missing, ambiguous and edited text requires human review until the operator links a check. This regression executor needs at least one linked check that reproduces a failure. It cannot approve its own work.

The sealed plan includes the editable files, local dependencies, test digest, model, timeout and rendered skills. The [delivery skill](../tools/skills/explain-delivery/SKILL.md) ships with Studio. Its diagram and reproductions explain the change. Only observations from the check runner represent executed tests. The runner compiles the pinned modules and runs the full candidate test module in addition to criterion groups. An operator can set `HT_CODEX_DELIVERY_TIMEOUT` in seconds (default 1800) to bound an unattended model call. The isolated Python verifier has its own CPU, memory and time budgets.

In **Result**, choose a criterion, inspect the diagram, read the checks or switch between changed files. The file links open the original revision. To challenge the proposal, enable [Second opinion](second-opinion.md) and confirm a separate call for a selected criterion. Replaying a patch for integrity reads the pinned Git objects and reconstructs bytes in memory. Keep those objects available for later review.

## A GitHub task with a regression check

The [example scope](examples/studio-codex.json) links a [GitHub change](https://github.com/thbertoldi/HybridTeam/commit/50b2bceaed764e6dae42883e308397c7efc50139) to a separate code revision. Its [regression check](../workspace/tests/test_verdict_tokens.py) covers token counts by [delivery verdict](usage.md). The [API parity test](../workspace/tests/test_usage.py) compares Prometheus samples with the receipts. The operator supplies the context, constraints and acceptance criteria in the scope and can edit the brief before dispatch.

**Choose an available source before starting.** A new sync reads up to 50 recent commits on `main` and 50 recently updated issues or pull requests. The example commit may fall outside that window. For a repeatable offline exercise with pinned files, [plan the local batch](codex-work.md#inspect-the-plan-offline). For a live task, adapt a private copy of the scope to an available activity, matching code revision and test.

## Start GitHub planning only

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
```

Review `$work/scope.json`. Set `kind` to `commit` and `key` to the full SHA of an imported commit that is an ancestor of `baseCommit`, or choose `issue` and an open issue's decimal number as a string. Pull requests cannot trigger this pilot. The GitHub activity explains the work. The separate `baseCommit` pins the code. Select an appropriate file and regression module. Start the planning server in the same terminal.

```sh
PYTHONPATH="$work/extra" workspace/.venv/bin/python -B workspace/lab/codex_pilot.py \
  --state "$work/state" --scope "$work/scope.json" --lessons
```

Open the printed `127.0.0.6` URL on the same machine. The temporary credentials are in `$work/state/operator.json`. The directory must be private, external to the repository and separate from the web build. Keep the state private. It includes GitHub text, task history, code changes and local assessments. Stopping the service removes the login file. A restart with the same state invalidates prior sessions and generates a new login.

1. In **Connections**, choose **GitHub** and the configured project, name the connection, save it and start synchronization. This uses public GitHub reads.
2. Select **Open activity → Draft task** on the configured item. For the example, enter “Show token consumption by delivery outcome in project usage metrics.” Select **Start a task**.
3. Answer the question with “Add a Prometheus gauge for model input and output associated with the current owner verdict, including unassessed work.” Review the proposed context, constraints and acceptance check. For this example, keep the single criterion from the scope. Select **Confirm brief & plan**.
4. Inspect **Code change plan** and **Agent configuration**. The operator selects the source revision, file, check, profile, model and two skill revisions. The browser can change the request and brief. Editing the brief requires rebuilding the configuration.
5. Follow **Imported activity** back to the source and **Local task** to return. A local task link records Studio provenance separately from run identifiers in GitHub text.

## Curate skills and knowledge locally

With `--lessons`, open **Curation**. The **Library** shows approved local revisions. **Drafts** shows work in progress. **Templates** provide examples, and **Profile skills** lists the skills from the execution profile. Choose **New draft**, supply a name and version, then create it. Reusing an existing identity opens a path to the existing item. Save edits to keep them across reloads. Project memory lives in the private state directory. A review here applies only to that directory.

| What you want to preserve | Where to start | Review and reuse |
| --- | --- | --- |
| A repeatable method | **Skill** or **Profile skills → Make a copy** | Describe the trigger, instructions, limits and source. Preview and download `SKILL.md` or an unsigned, disabled `CatalogEntry` for [project review](catalog.md#read-a-skill-and-trace-its-use). |
| A project fact and its limits | **Knowledge** | Record the audience, verified fact, counterexample and source revision. Download the Markdown note. The project must still select an authorized source, publish the reviewed content and configure its access. |
| A code change and its outcome | **Curation → Deliveries** | Assess the exact evidence on the task. With acceptance and opt-in, [prepare a Case draft](codex-lesson.md). Reuse requires approval of the stored revision. |

Expand **Try a request** in **Curation**. Enter an example outcome and choose **Find suggestions** to test retrieval without creating a task or invoking Codex. Unapproved drafts are excluded. See [storage, retrieval and approval](project-memory.md).

### Large skill revisions

Studio accepts up to 256 KiB (262,144 UTF-8 bytes) for a local Skill body or a project catalog's inline instructions. The editors show the byte count and retain oversized text for correction. The catalog limit includes any generated header, limits and source sections. If the complete export exceeds the limit, keep the Markdown download. Knowledge notes still allow 4,096 characters. Private memory also checks for sensitive content and can reject text such as an external URL.

The example code profile sends the two fixed skills rendered from the pinned Git commit. Each packaged input file and each rendered instruction text must fit within 256 KiB. The selected Python source file has a separate 64 KiB limit. An explicitly selected local reference contributes its complete body as optional background. It cannot install another skill or enable its helpers.

The [worker](../tools/codex_work.py) rebuilds the prompt and compares it with the frozen text and digest before invoking the CLI. It records the exact skill text and hash and a separate hash for any selected reference. The [adapter](../tools/codex_exec.py) writes the full prompt to standard input. It sets no token budget. The provider's context window and output limits still apply to the combined request. A matching receipt verifies the local handoff. It cannot show whether the model followed every instruction.

### From an execution to a reviewed reference

1. **Inspect the source.** The [receipt check](../workspace/lab/pilot_memory.py) proposes a procedure and a finding after an eligible code run. For a document, use the optional [learning proposal](codex-learning.md). On startup it also checks earlier successful runs planned with memory enabled in the same state directory. It checks the execution claim, recorded inputs, patch, test and evidence. It skips incomplete records. Reopening the same run keeps previous revisions and decisions.
2. **Read the limits.** A procedure describes how to reproduce the failure and check a candidate. The note identifies the file, baseline and candidate. Only a recognized test checksum adds specific assertions about token counts. The extractor uses deterministic rules. It reads no personal memory files or chat logs and makes no model call. **Provenance & review history** lists the task, owner, execution, component versions and evidence hashes. Manual drafts carry the author's citation without a verified delivery link.
3. **Decide what to keep.** When an eligible item of the same kind cites the same file and test, **Compare an existing item from this check** shows one possible match. Check its scope and exception. If the evidence corrects that item, choose **Open existing item** and **Edit draft**. Keep the original delivery link and cite additional evidence in **Source and revision**. For a distinct procedure or observation, use the proposed item or start a new one. If the evidence only explains this delivery, dismiss the suggestion to keep it in history. Preview and save a private revision. Unsaved edits disappear on reload or sign-out. Keep private details and credentials out of drafts. The input checks cannot detect every secret.
4. **Review the exact revision.** A derived proposal stays blocked until the owner accepts the exact delivery evidence. The same local operator can make both decisions. Acceptance leaves the proposal pending. Inspect **Published locally** and **Latest revision** separately. Saving or dismissing R2 keeps an eligible R1 available. Compare the two before confirming **Approve for local use**. Approval replaces the published revision for this item in this state directory. Manual notes also need explicit approval. A conflicting edit or changed review requires a refresh.
5. **Select on another task.** During clarification the Studio looks for approved references matching the request. When the brief opens it looks again using the outcome. The brief defaults to **No reference**. Use **Refresh references** after editing the outcome or **Browse all references** to inspect the full eligible list. Choose one eligible revision under **Reviewed reference (optional)**, inspect the excerpt and rebuild the plan. A changed plan requires confirmation. If dispatched, the [executor](../tools/codex_exec.py) sends the excerpt and its revision metadata as optional background. This grants no tools, installs no skill and leaves the profile intact. The CLI's personal memory stays disabled.
6. **Verify attribution.** **Agent** shows the reference and whether the receipt records it as sent. **Technical details** contains the plan snapshot, hashes and receipt. The excerpt excludes the source citation, underlying patch, review history and delivery comment. A run can include the reference without improving its result. Compare against a separate task without the reference before drawing conclusions about quality.

### Withdraw or restore a revision

If the published text could lead to a wrong decision, open **Curation**, select the item and use **Withdraw revision** under **Published locally**. Check the revision number and choose **Confirm withdrawal**. This works immediately even with a newer draft open. The draft stays in place. Earlier approvals remain inactive. Refresh references and rebuild plans that selected the withdrawn revision.

To recover text, open **Provenance & review history**, expand the desired revision and choose **Restore R1 as draft** for R1. A withdrawn or dismissed latest revision also offers this action directly. Restoring copies the exact text and origin into a new revision. All intervening revisions and decisions stay in history. Check the source, compare the result and approve the new revision separately. Restoration alone leaves the published selection unchanged.

The pilot rechecks the stored revision, source import, connection, evidence and local approval before dispatch. Withdrawal cannot retract a request already sent. Plans and receipts retain their snapshots. Opening the state without `--lessons` disables these local endpoints and prevents dispatch of a plan that depends on them. The GitHub checks for the new task still apply. A previously spent scope cannot be reused for a second call.

## Authorize a single GitHub task

Stop the planning server and review the scope file, the entire selected file at the pinned commit, both skills and the local test. Use only content the operator may send to the model provider. Use Codex CLI 0.180.0 for new runs. Historical receipts from 0.179.0 retain their recorded version. A working host login is required. Local code checks also need Bubblewrap with user namespaces, a merged `/usr` and `/usr/bin/python3`. The [local adapter](codex-work.md#dispatch-deliberately) requests the model recorded in the plan. Provider routing is unverified.

```sh
PYTHONPATH="$work/extra" workspace/.venv/bin/python -B workspace/lab/codex_pilot.py \
  --state "$work/state" --scope "$work/scope.json" --lessons --allow-one-run
```

Sign in again and open the confirmed task. **Run with Codex** spends the operator's allowance. The CLI receives the brief, request, materials, base commit, selected file, skill instructions and any explicitly selected reference. The model returns exact replacements. The [local check runner](../tools/codex_check.py) tests the two versions in separate Bubblewrap processes. With an agent destination, the [dispatcher](../workspace/lab/agent_execution.py) verifies admission before claiming a run. The agent then requests the baseline check in the cluster before invoking the model. The web service never applies the patch to the checkout.

| Boundary | Behavior |
| --- | --- |
| Before the call | Verify the task owner, revision and confirmed plan. Rebuild the prompt from pinned inputs. Check the CLI and require an assertion failure on the original. Read the exact GitHub object again. A changed or closed issue, ambiguous truncated record, paused source or changed connection revision stops dispatch. |
| Local claim | Recheck the source, session and task in SQLite and claim one execution ID per scope digest in this state directory. Concurrent claims cannot both succeed. A new directory or changed scope can authorize a separate call. This is a local limit with no distributed budget enforcement. |
| Interruption | A previously running task becomes failed on restart with its ID preserved. Inspect the receipt before considering another call. If a hard stop leaves `operator.json` behind, verify the service has stopped and move the stale login aside before relaunching. An in-flight provider call cannot be revoked by pausing the source. |
| Review | **Result** compares the original and proposed versions. **Tests** shows the recorded comparison and the agent’s suggestion. **View code** opens the diff. **Technical details** contains the original records. **Usage metrics** links to the recorded run. An operator can submit one assessment on a successful delivery with matching evidence. With `--lessons`, an explicit acceptance and opt-in allow an unsigned, disabled Case draft. |

## Verify without model traffic

The [local tests](../workspace/tests/test_studio_dispatch.py) use synthetic tasks and a simulated executor. They exercise selection, scope checks, prompt attribution, interruption, withdrawal and restoration. They cannot establish the impact of reuse on delivery quality.

```sh
(cd workspace && PYTHONPATH=tests .venv/bin/python -B -m unittest \
  test_studio_dispatch test_github_dispatch test_pilot_lesson test_verdict_tokens test_usage \
  test_direct_studio test_pilot_documents test_pilot_learning)
```

The [browser checks](../workspace/lab/check-codex-pilot.cjs) use synthetic data, the built Studio and the Playwright dependency in `tests/rancher-ui`. Set `CHROMIUM_EXECUTABLE_PATH` to an installed browser and run `node --test workspace/lab/check-codex-pilot.cjs`. Neither suite requires a GitHub account, a live cluster or a Codex turn.

Two optional checks read existing, pinned local files. Set `HT_KAGENT_SKILL` to `.agents/skills/kagent/SKILL.md` from the kagent checkout at `e2ee2b6539091981e458979926023913e74a95ba`. Set `HT_PACKAGING_REVIEW` to the root of the [verified openSUSE distribution](engineering-skills.md#review-the-upstream-packaging-skill). Use absolute paths.

```sh
(cd workspace && PYTHONPATH=tests .venv/bin/python -B -m unittest -v \
  test_studio_dispatch.StudioDispatch.test_pinned_kagent_text_reaches_cli_input \
  test_catalog.CatalogTests.test_verified_packaging_entry_crosses_catalog_and_adapter_intact)
```

The kagent check saves and approves a revision in disposable local state, saves a later draft, restarts, selects the earlier revision and compares the input bytes at a simulated CLI boundary. The packaging check verifies the distribution, submits its entry point to a simulated catalog and compares the serialized adapter input with the pinned file. Neither check executes package helpers or establishes a real approval.
