# Run code tasks under one project policy

Use **Task studio → New task → Internal code request** to start from an outcome. Use **GitHub activity** to keep the exact issue or commit with the request. Both paths use the same project permissions and the same evidence review. The operator can work on another request while a test proposal is being prepared.

## Configure the local project

This workflow runs in the private, single-operator [Codex pilot](studio-codex.md). It targets the local checkout of `thbertoldi/HybridTeam` and a [dedicated Kubernetes namespace](../deploy/agents/README.md). The operator needs the Studio source build, Git, Helm, a signed-in CLI and the destination configuration for this project. Use a separate private state directory outside the source tree and the web build. Keep it between restarts. Update the local main branch from a trusted remote before creating tasks.

Set `HT_STUDIO_DIST` to the compiled Studio directory and `HT_CODEX_AGENT_KUBERNETES` to the private agent destination. Select the smallest set of eligible files that makes sense for the project. For example, this policy lets the task owner choose between two modules.

```sh
umask 077
work=$(mktemp -d)
cat > "$work/project.json" <<'JSON'
{
  "kind": "project",
  "key": "main",
  "project": "thbertoldi/HybridTeam",
  "model": "gpt-6.3-astra",
  "effort": "max",
  "modules": [
    "workspace/hybridteam_workspace/metrics.py",
    "workspace/hybridteam_workspace/request_language.py"
  ]
}
JSON
export HT_CODEX_ELICITATION=1
workspace/.venv/bin/python -B workspace/lab/codex_pilot.py \
  --state "$work/state" --scope "$work/project.json" \
  --allow-project-runs --lessons --documents
```

Choose an available model and effort. Sign in with the credentials in the private state directory. The operator can authorize ordinary tracked Python modules directly under `workspace/hybridteam_workspace/` and `charts/hybridteam-catalog/files/` individually or grant either directory with its trailing slash. Only files selected for the particular task are editable. Each new task pins the then-current local main commit. Changes in the working tree and later commits are outside that snapshot.

The check runner uses isolated Python. Include required project imports in the selection only if they should also be editable. To keep them read-only for testing, grant them explicitly in `allowedCheckDependencies` in the Kubernetes destination. Studio resolves static imports recursively within those grants. Missing required top-level imports block design. Optional, dynamic and third-party imports may still prevent a check from running. The standard runner has no installed project dependencies.

## From a request to a reviewable change

1. Start an internal request or connect the catalog's **GitHub** integration for this repository and synchronize it. A linked issue must remain open and unchanged. A commit must be an ancestor of the task's local base. Public browsing connections have no execution permission.
2. Describe the outcome. An issue supplies an editable request. A commit is a reference for the next change. Write the new goal or choose **Use commit message** while the editor is empty. Expand **Draft source** to inspect the revision identifiers. Optionally [ask the elicitation agent](elicitation.md) to refine it. Edit each criterion on its own line. Select a reviewed reference if it applies. The file picker ranks mentions and name matches within the authorized revision. Inspect the paths, including ambiguous names.
3. **Generate checks** authorizes one model call by the cataloged test designer. The designer receives the request, brief, selected file contents, names of test dependencies and the selected reference. It cannot run code. Inspect the actual test, assertions, coverage and gaps. Use **Use my test** or **Edit test** to submit a Python unittest module without a model call. Use one direct `unittest.TestCase` class with methods such as `test_c1_zero(self)` for C1. Import selected modules directly and use deterministic in-memory assertions. The same structural checks apply. An invalid edit preserves the previous proposal. A mapped criterion means the suite declares a test group. Review whether those assertions would catch a wrong implementation.
4. Confirm the brief and review the plan. Changes to the definition, selection, reference, policy or destination can invalidate a proposal. Refresh after an interrupted request. Review the latest attempt before authorizing another potentially billable call. The operator sets the deadline for design and implementation calls with `HT_CODEX_DELIVERY_TIMEOUT` in seconds, default 1800.
5. **Run on Kubernetes** authorizes one execution of this task's confirmed plan. An agent Job requests a baseline check before asking for an implementation. At least one linked assertion must fail on the original. If all pass, Studio stops before calling the implementation model. Check the assertions and reproduce the missing behavior before requesting another change. The same checks and the complete proposed suite run on the candidate in another Job. The Studio host mediates the signed-in model call. The Jobs receive no provider credentials. Inspect [usage](usage.md) for each stage. A failed or interrupted run can consume the authorization. Check the recorded Jobs before starting another request.
6. In **Result**, compare each criterion, explanation and observed test. Open **Tests** to read the authorized suite. Follow the project revision or imported activity to check the origin. **View code → Download ZIP** retrieves the verified patch, regression suite and local validation instructions. Review them in an isolated checkout. The download neither applies the change nor updates a remote repository.
7. Use [discussion and additional checks](delivery-conversation.md) if needed. Decide whether to accept the work. The separate [curation workflow](codex-learning.md) governs proposals for reuse. A task-specific authorization never publishes an agent, a skill or a case.

## Check what works on main

After integrating a change, open **Result → Tests → What passes on main?** in the successful delivery. Opening the panel reads the local project and the latest attempt. Compare the local main revision, files, cluster and namespace. The Studio does not fetch from the remote. Update the local main branch from a trusted source before drawing conclusions about a published version.

**Test on main** authorizes one isolated Kubernetes Job with the original test suite and the same set of authorized modules and test dependencies read from the displayed commit. The original base must be an ancestor of that revision. No working tree files, new dependencies, models or provider credentials are included. The project grant, test tool, runtime and execution destination must remain valid. A changed revision or stale preview requires a fresh confirmation.

Read the result for each automated criterion and the full suite. A failing assertion identifies a regression or a change in expectations worth investigating. An untested criterion still needs review. A failed or interrupted Job supplies no verified verdict. Refresh after an interruption to inspect the latest attempt and its cleanup status. The Studio does not automatically resubmit a Job, and identifies results from older revisions.

This check observes behavior at the selected revision. It cannot establish that a particular patch was merged, that every effect of a change is correct or that a deployment succeeded. Its receipt is stored separately from the delivery. It leaves the original comparison, usage totals, assessment and curation decisions intact.

## Boundaries

Project mode requires the configured Kubernetes destination even when the prior single-activity profile could use a local verifier. The `--allow-one-run` flag belongs to that [fixed profile](studio-codex.md#start-github-planning-only). In project mode each task consumes its own authorization, and the operator must confirm each dispatch. Set `HT_CODEX_PROJECT_WORKERS` to the number of parallel deliveries that the project namespace, dispatcher and provider account can support. The default is one. Budget for an agent and an isolated check running together for each active code task. A higher value can lead to concurrent billable calls. The pool applies to project execution, independently of elicitation and test design.

Studio shows **Queued** until a worker takes the confirmed task. The owner can withdraw it before admission. Studio restores the plan and requires a fresh confirmation. Once a worker starts, withdrawal is unavailable. After a restart, unstarted reservations return to planning. Started work is recorded as interrupted without automatic replay. Protect the private state directory, which holds the approved tests and evidence. A verified patch still needs integration review, repository CI and a separate deployment decision.
