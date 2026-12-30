# Who decides what a task can do

Project policy determines which combinations of eligible components a task can use. The owner decides whether to run the selected configuration. Each operation also needs authorization at its destination. Running the task, accepting its delivery and publishing a reusable configuration or lesson are separate decisions. The same person can hold several roles when authorized.

## Decision rights

| Step | Decision and record | Limit |
| --- | --- | --- |
| [Intake](task-inputs-check.md) | The signed-in author submits a request and can identify the source import. | A provider assignment conveys no project role. The source revision describes the material imported into Studio. |
| [Elicitation](elicitation.md) | The owner confirms outcome, context, constraints and acceptance. Inspect the elicitor's own model, instructions and available tools. | The local GitHub pilot can supply a [synchronized issue title](elicitation.md#read-a-related-issue) on a confirmed turn. It cannot post a comment. The managed elicitor has no such tool. |
| [Curation](catalog.md) | The catalog, installation policy and current reviews determine which revisions are eligible. | A skill describes a procedure. Selecting it grants no permission to invoke tools or write to a destination. |
| [Planning](task-contract.md) | The owner can adjust a proposed configuration. The planner checks capabilities, [components](composition.md), bindings and grants against the confirmed task. | A plan can describe several outputs in one execution. A declared capability cannot guarantee delivery quality. |
| [Execution](architecture.md) | After confirmation the controller rechecks the plan. The runtime and destination constrain the executor identity. | Planned access, an attempted operation and an observed result are different records. Check [uncertain effects](execution-recovery.md) before retrying. |
| [Acceptance](delivery-evidence.md) | The owner reviews the result and the evidence revision. Follow a criterion through [History](task-history.md). | Passing checks cannot substitute for the owner's verdict. An agent claim alone cannot substantiate a run. |
| [Reuse](project-memory.md) | A curator can draft a lesson. An authorized reviewer approves the exact revision. An eligible Case may suggest a criterion or influence component selection. | A previous grant never transfers. Local approval conveys no shared project approval. A reference in a prompt cannot establish a benefit. |

## Example

A developer asks for an API review and a migration guide. Check both proposed outputs before dispatch. A prior Case may suggest preserving the command argument in the guide. The developer can accept the suggestion while choosing another eligible configuration. The delivery still needs evidence of API compatibility as well as an accurate migration example. Publishing the procedure requires a separate [revision review](catalog.md#approve-a-case-revision).

For the distinction between a multi-output plan and independently authorized work, see the [product goals](roadmap.md#delegate-work-within-explicit-authority).
