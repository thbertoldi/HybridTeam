# Governance from a request to a reusable decision

A person or an authorized source describes a problem. The platform uses the task, project knowledge and current permissions to recommend the smallest sufficient agent configuration. The owner can examine the plan, the delivery and what supported each claim. A curator decides which experience can guide later work.

Open [Task history](task-history.md) to inspect how these decisions relate to a criterion, the underlying work and the original request.

## Decision rights

**A project may authorize a new combination of approved components for a specific task under its existing policy.** Each operation must be allowed at the destination. An approval to run one task never publishes the composition. Publishing a reusable configuration or lesson requires curation of the exact revision. The owner’s decision about the delivery is separate. The same person can hold more than one role.

This is a product rule. The managed planner implements parts of it through eligible catalog entries, compatible profiles, scoped capabilities, destination checks and confirmation. A general policy evaluator for arbitrary compositions and operations remains open. Local profiles belong to a private operator scope and convey no project approval.

**During elicitation an agent may read a related issue within the project's authorized scope.** Show the source in the conversation. Granting read access never grants a write. Posting a comment, changing an issue, or any other write requires a separate authorization for that operation and destination. The [local implementation](elicitation.md#read-a-related-issue) covers synchronized titles. Managed issue lookup during elicitation is still open.

## Business domains and handoffs

| Domain | Decision and record | Current boundary |
| --- | --- | --- |
| Intake and triage | Which request, source revision and owner define the work? | Managed Studio can start from text and imported activity. Shared assignment, duplicate resolution and Bugzilla intake remain open. |
| [Elicitation](elicitation.md) | Which outcome, constraints and checks are confirmed by the owner? | The elicitor has its own composition. An editable proposal can include criteria. The local pilot still constrains the execution path by origin. |
| [Component curation](catalog.md) | Which revision of a model, harness, runtime, skill, knowledge source, tool or permission is eligible? | Managed catalog approval and installation policy control eligibility. A skill describes how to work. Calling a tool also needs an operation and an eligible destination. |
| [Task planning](task-contract.md) | Which outputs and capabilities are needed, and what evidence would make them reviewable? | A managed plan can propose multiple deliverables. They still share one execution. Dependency scheduling and independent grants per part are future work. |
| [Composition and adaptation](catalog.md#compose-an-executor-from-a-prior-case) | Which sufficient profile can meet the request? What changed because of an earlier Case? | The planner compares eligible revisions, retains or omits applicable components and adds missing capabilities where supported. Its alternative catalog plan is a comparison before execution. A removal analysis tests declared sufficiency. Neither proves the lowest cost or the best quality. |
| [Execution](architecture.md) | What may the selected identity actually do, where and for how long? | Check the destination again before dispatch. A bound MCP server covers specific operations. A configured tool, an attempted call and a successful observation have distinct records. |
| [Evidence and acceptance](delivery-evidence.md) | For each criterion, what did the agent deliver, what was observed and what is still unknown? | The task owner records an assessment. The managed reader handles image pairs, comparisons, tests, flows and measurements. Local receipts cover the selected code or document path. |
| [Knowledge retention](project-memory.md) | Which part of the experience is worth retaining and under what conditions? | A human or an agent can propose a lesson. A reviewer can approve or withdraw a revision separately. Recovering a reference alone cannot establish that it improved a delivery. |

## How to test the reasoning

Take the same request through direct intake and an imported issue. Hold the evidence requirements and permitted destination constant. Compare the plan without project memory to one with an applicable approved Case and one with an inapplicable Case. For each trial record which question, criterion, component revision, instruction and operation changed. Reject transfers of old permissions and expose any unresolved ambiguity to the owner.

For a compound request such as an API review and migration guide, first distinguish the outputs. Split the work into executable tasks only when their inputs, dependencies, roles or verification requirements warrant it. Each proposed atomic task needs a precondition, an observable result, a capable configuration, a scoped grant and evidence for its own checks. Independent execution and aggregation back into one owner decision are design goals.

Compare time spent clarifying, supervising and correcting work, cost per accepted delivery, and known defects missed at review. Track the cost of handing work between agents. Record a reuse benefit only when the observed result improves under comparable conditions.
