# Engineering delivery contracts

Before an executor is selected, the [engineering planner](../charts/hybridteam-catalog/files/adaptation.py) describes what the owner expects and how they could check it. Look at `status.plan.deliveryContract` on a task whose input source is `brief`. An evidence requirement describes a future check. An actual observation belongs to a [run or review](delivery-evidence.md).

## Examples

| Requested work | Available input | Owner's check | Evidence to request | What would block the plan |
| --- | --- | --- | --- | --- |
| Review the list API | The contract says a zero limit returns no rows. The implementation substitutes the default for zero. | Explain the effect of a zero limit. | Cite the expression and the behavior a caller would observe. | The API contract or relevant behavior is missing. |
| Propose regression tests | A retry count may be zero but must reject Boolean values. | Cover zero and a rejected value. | Proposed inputs and expected results, including a control. | The expected behavior is unknown. |
| Run those regression tests | A test target and cases | Show actual results. | A runner records the revision, command and observed results. | The brief executor cannot run commands. Ask whether a proposal would suffice or arrange a separately authorized run. |
| Write a CLI migration guide | In v2, `pull NAME` replaces `fetch NAME`. | Preserve the argument when migrating. | Map the old and new examples to the supplied change. | The replacement syntax is missing, or the owner requires the executor to run the examples. |
| Record an architecture decision | A dashboard tolerates stale data for a minute. A replica lags ten seconds. Exports require current data. | Justify which reads can use the replica. | Compare alternatives, cite assumptions and identify a change that would reverse the recommendation. | A required freshness constraint has not been supplied. |

The planner accepts inline context. A separate attachment is optional. The existing [capability fit](../charts/hybridteam-catalog/files/elicitation.py) identifies missing information and external operations. The contract preserves these gaps. Local checks also catch explicit placeholders and direct requests to run tests or examples in English and Portuguese. For example, “Proponha testes” asks for a proposal, “Execute os testes” requests an observed run, and “Explique como executar os testes” can be answered in writing. A bare request for tests under `tests.design` prompts a question when the mode is unclear.

The local patterns cover common wording. They cannot determine whether an excerpt is accurate, whether it contains both sides of a change, or whether every required input is present. A material omission identified by the fit still blocks the plan even if there is an attachment.

## Reading the plan

- `version` versions the contract format. `family` and `definitionVersion` identify the selected work definition.
- `objective`, `constraints` and `acceptance` preserve confirmed text. `criterionIds` assigns C1, C2 and so on to nonempty lines, following the [runtime convention](../charts/hybridteam-catalog/files/run_substrate.py).
- `inputs` points to the supplied context and materials without copying attachments. `requiredInput` describes the input expected for the selected family. A field can be present and still contain a placeholder.
- `requestedOperation` describes the requested action. `allowedOperations` describes the brief executor's scope for a ready plan. Blocked plans expose an empty list. This field conveys no destination grant. A named skill or an instruction inside supplied material cannot grant one.
- `deliverable` and `evidence` give family guidance for reviewing the criteria. Each evidence item has a kind, a description and a verifier. The owner still judges each criterion. `gaps` records unresolved task requirements. Inspect `plan.gaps` for additional catalog or binding failures.

The plan fingerprint covers the contract, the original brief and the requirements. Changing a definition revision triggers review on the next pre-dispatch check. An older planned task with a different fingerprint must be replanned. Older results remain readable without a contract. No task specification changes are required. The separate CI report workflow keeps its existing checks.

## Multiple outputs

While editing the brief, inspect **Suggested scope** in the [Studio preview](../workspace/ui/src/TaskBreakdown.vue). It can ask you to clarify an explicit dependency or a change of responsibility. The preview uses the draft wording. The confirmed plan also checks the capabilities identified for this task.

The [planner](../charts/hybridteam-catalog/files/task_granularity.py) can include `workItems` in `status.plan.deliveryContract`. Each item has an `id`, `capability`, `deliverable` and `state`. The IDs identify proposed outputs separately from acceptance criteria such as `C1` and `C2`. Inspect the owner's wording when an item is marked `needs-confirmation`. A supporting skill alone cannot establish an explicit request.

| Confirmed outcome | How to read the plan |
| --- | --- |
| Propose a patch and write regression tests | The fix and its checks can be one delivery. The number of criteria does not determine the number of outputs. |
| Propose a patch and write a separate test plan | The change and test plan can be proposed separately when the required capabilities are present. |
| Write a README and write a migration guide | Two explicit results can share `docs.write`. |
| Review the API and, if needed, write a migration guide | A conditional mention cannot establish both results. Clarify the intended scope. |

These descriptions affect the plan fingerprint. They preserve one task, selection, execution and assessment. They do not schedule dependencies, confer grants or create additional runs. Check the [breakdown tests](../tests/test_task_breakdown.py) with `python3 -B tests/test_task_breakdown.py`.

## Adding a family

Add a versioned entry in [FAMILIES](../charts/hybridteam-catalog/files/task_contract.py). Give it capability identifiers, an outcome pattern, an operation, an input description, a deliverable, an evidence kind and description, and a verifier identifier. The first matching definition wins. Unrecognized work uses the general engineering definition. A direct run request takes precedence over an inferred test proposal.

Select an existing verifier or register a function in `VERIFIERS` that accepts the brief, requirements and definition and returns unresolved requirements as strings. Verifiers run during planning. A new evidence-producing operation would also need a runtime binding, authority and a receipt. Reuse an existing capability only when it covers the work. Increment the definition version when its semantics change.

Run `python3 tests/test_task_contract.py` with Helm and PyYAML available. The tests use the rendered catalog and an offline runtime boundary. One registers a risk register and its verifier using the existing artifact capability. It checks a missing policy, a successful plan with the same executor components and a fingerprint change after a revision.
