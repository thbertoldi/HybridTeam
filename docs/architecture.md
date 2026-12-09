# Target architecture

1. A developer submits a software engineering task through the project API. The elicitation agent clarifies the outcome, constraints and acceptance criteria with the developer.
2. The platform selects or adapts an executor using human-approved cases and resources enabled for the project. Its configuration identifies the model, harness, skills, tools and knowledge sources it will use. The elicitation agent has its own governed configuration.
3. The execution service resolves the selected revisions against current grants and runs the task in an isolated Kubernetes workload.
4. The Rancher extension gives each component catalog its own view and shows project permissions and task state. Each tenant can inspect its available knowledge sources, its organizational memory and the cases retained from that memory. Publishing a new skill or agent to the shared catalog for public use requires approval. SUSE AI Factory distributes HybridTeam as a Blueprint.

## Final Hack Week presentation

The presenter uses one authenticated Rancher session to inspect the installed SUSE AI Factory Blueprint, open the HybridTeam catalog, submit a task and evaluate the result. The CI demonstration selects an executor from the project's enabled resources. The target design can also draw on approved Cases and other project integrations such as Jira.

Substrate manages execution for the presentation. The project API must respect the initiating user's access, and the destination must enforce the executor's grants. In Rancher, the person responsible for the activity evaluates each delivery against what was agreed, using the run evidence. The division of responsibilities in a possible HybridTeam infrastructure layer remains open. [Presentation steps and evidence](../lab/README.md#final-hack-week-demonstration)

## Later clients and authentication

The target architecture also includes a standalone UI with OpenID Connect through Authentik or another compatible identity provider, and a Herdr client for the project API. Standalone access and direct HybridTeam integrations with identity providers are future work. The Rancher presentation can proceed independently of those clients and integrations.

## Organizational memory and cases

Each organization chooses whether to enable organizational memory. The target workflow uses a high-capacity model to propose a candidate `Case` from the procedure performed and its supporting evidence. The lab includes a candidate proposed from a recorded run and a separate review flow. The project or tenant configures who may approve Case revisions. One authorized person can approve the exact revision for reuse. The activity owner can both evaluate the delivery and approve the revision if granted that permission. An authorized curator can also approve it. The platform records the approver's identity with the approved revision. Tenant and project access rules still apply to an approved Case.

## Future SUSE Observability StackPack

A future HybridTeam StackPack for SUSE Observability would correlate infrastructure, agent and tool metrics and traces for each execution. The final Rancher POC uses its own run evidence and can be demonstrated independently of this future work.

## Implementation status

SUSE AI Factory distributes the project workflow as a Blueprint to a cluster with Substrate and kagent. The HybridTeam extension runs on the Rancher management cluster. Its Tasks, Agents, Catalog and Cases pages use the signed-in user's Kubernetes access to the selected downstream namespace. [Blueprint and deployment](../deploy/ai-factory/README.md) · [Rancher walkthrough](../lab/README.md#final-hack-week-demonstration)

The project API stores versioned components in `CatalogEntry` and the request, dialogue, confirmed brief, plan, run receipt and owner evaluation in `EngineeringTask`. Kubernetes admission binds the task to the initiating account. The task controller uses the project's model and elicitation skill to ask for missing information. The owner confirms the outcome, context, constraints and acceptance criterion. [Task schema](../charts/hybridteam-catalog/crds/engineeringtasks.yaml) · [Admission and controller](../charts/hybridteam-catalog/templates/workflow.yaml)

The planner compares enabled executor profiles and their pinned component revisions against the confirmed requirements. It checks the capability coverage and physical model, harness and runtime bindings, and asks Kubernetes about effective destination permissions. It repeats those checks before dispatch. The demonstration supports CI interpretation from supplied text or a named project report. The project variant uses a scoped MCP connector, and records the actual call separately from the tools the profile could have used. [Planner](../charts/hybridteam-catalog/files/planner.py) · [Execution adapter](../charts/hybridteam-catalog/files/run_substrate.py)

Cases have an independent human review path. Adapting an executor from an approved Case, automatically proposing a Case after each run and a live Jira integration remain open. [Case review](catalog.md#approve-a-case-revision)
