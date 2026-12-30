# From a request to a reviewed delivery

A developer asks, “Can you help our users migrate to the new command?” Follow this example in a [managed Studio project](../workspace/README.md#run-a-studio-for-an-existing-project). The [local document workflow](studio-codex.md#start-a-document-task-without-a-repository) uses a private operator account and a fixed profile.

## Clarify the request

In **Task studio**, start a task or [draft one from an issue](task-inputs-check.md). Answer the elicitor's questions and check the proposed brief. The owner can correct any field.

| Field | Example |
| --- | --- |
| Outcome | Write a migration guide for people who maintain scripts. |
| Context | A command rename in v2 replaces `fetch NAME` with `pull NAME`. |
| Constraints | Use the supplied syntax. Return the guide in this task. |
| Acceptance | Identify the version that changes the command. Show both invocations with the same argument. |

Put each criterion on a separate line to review it individually. With organizational memory enabled, an [approved Case](elicitation.md#offer-an-acceptance-check-from-a-reviewed-case) may suggest comparing the two invocations. Add, edit or dismiss the suggestion. Confirm only the wording you want the agent to use.

## Adapt the agent

Choose **Confirm brief & plan**. Under **Agent configuration**, check whether the proposed skills include writing technical documentation. Inspect **Planned revision** and **What if we remove this component?** to see what the [selection covers](composition.md). If the guide needs test cases, specify the expected examples in the brief. You can require **Design test cases** and rebuild the proposal.

The [planner](../charts/hybridteam-catalog/files/adaptation.py) checks the confirmed requirements against eligible project profiles, versions, runtime bindings and permissions. A compatible [Case](catalog.md#compose-an-executor-from-a-prior-case) can influence component selection independently of any suggested criterion. Inspect what the plan kept, added or omitted. A requirement to execute shell commands needs a separate capability and authorization. Writing examples alone grants no such access.

## Run and evaluate

Choose **Run in Substrate** when the plan is ready and the scope is correct. The controller checks the plan again. kagent prepares the agent and opens a session on Substrate. Inspect the [recorded execution](architecture.md#from-request-to-result) for the actual result, inputs and observed calls. A missing-input response means the agent could not complete the work.

For the second criterion, compare `fetch album` with `pull album` in the returned guide. If the example says `pull` alone, record the missing argument and choose **Needs work**. If the text meets both criteria, the owner can choose **Accepted**. A claim that the commands ran would need a separate observation. Use [Task history](task-history.md) to trace the source and [review the evidence](delivery-evidence.md) for each criterion.

## Curate a lesson

After acceptance, a curator can [draft a Case](case-draft.md) from an eligible run. A useful lesson is to preserve the same input across a command rename. Exclude changes that also alter the argument syntax. An authorized human reviews the stored revision before reuse. A new task still needs its own confirmed brief, eligible components and [authorization](task-governance.md).

## What the project controls

| Project resource | Where to manage it | What takes effect |
| --- | --- | --- |
| Skills | **Catalog → Skill → Skill instructions** | A skill is a namespaced Kubernetes `CatalogEntry` with category `Skill`. Its version, capabilities, reference and instruction text are inspectable. An agent profile pins its component versions. The runtime adapter sends the selected instruction text and records its digest in the execution receipt. Helm seeds starter entries from Git. New Studio registrations live in the cluster. |
| Models and APIs | **Catalog → Register component → Model API** | Record the model identifier, provider, API, endpoint and runtime binding. A reviewer approves the current generation. The executor must also resolve the live runtime configuration. The [chart defaults](../charts/hybridteam-catalog/values.yaml) provide native Ollama and OpenAI-compatible settings. A hosted provider needs its own verified binding and credential. |
| MCP gateways, tools and grants | **Catalog → Register component** | A gateway describes the endpoint and transport. A tool identifies the operation, gateway and required permission. A permission identifies the destination subject, resource and allowed verb. A reviewer can inspect these records. A runtime integration must bind the operation to a live server and the destination must enforce access. The project CI connector provides a worked example of a read and a denied write. |
| Activity sources | **Catalog → Register component → Activity source**, then **Connections** | A reviewed source names an operator-registered site, project and optional branch. A connection manager selects the exact revision. Sync checks approval and scope, calls the read adapter and adds work items to the Activity inbox. A provider can supply task input without granting its API to the executor. |
| Individual access | **Project access** | The page shows effective permissions for the signed-in identity. An authorized administrator can assign an individual project role in the namespace. Catalog curation, revision approval, task submission and source administration have separate permissions. |
| Shared experience | **Rancher → HybridTeam → Cases** | A Case can preserve a procedure and evidence. Reuse requires an attributed human approval of the current generation. The engineering planner can use a compatible Case with pinned components when project memory is enabled. |

Project role management uses the signed-in user's Kubernetes access in that namespace. An administrator can delegate the `hybridteam-project-access-manager` Role. The UI edits individual subjects on the five managed RoleBindings for reader, author, curator, reviewer and connection manager. Grants from groups and other bindings still apply. An executor operating on a service uses its own destination identity and resource scope. [Project bindings](../charts/hybridteam-catalog/templates/project-access.yaml)

Changing a component specification creates a new Kubernetes generation. The curator can propose a revision, the reviewer can approve or reject it, and each consuming integration rechecks it before use. For a model or MCP gateway, **Verify runtime binding** compares the open catalog revision with the installed ModelConfig or RemoteMCPServer using the signed-in identity. It reports provider, protocol, endpoint and referenced credential differences. A matching definition establishes the binding. The execution receipt establishes observed use. The project also ships components through its versioned Helm release. The product tracks those shipped definitions separately from registrations made in the workspace. [Catalog API](../workspace/hybridteam_workspace/catalog.py) · [Component review](../charts/hybridteam-catalog/templates/component-reviews.yaml) · [Activity source walkthrough](../workspace/README.md#connect-a-reviewed-activity-source)

## Liz for intake and coding agents for execution

In Rancher, the optional **HybridTeam** profile lets Liz open a draft, read the elicitor's question and submit a confirmed reply. Check the exact wording before saving it. The bridge authenticates the Rancher user and binds a reply to the task UID, revision and pending question. The owner follows the link to Studio to confirm the brief, adapt the executor and start the run. [Install the Liz integration](../deploy/rancher-ai/README.md)

The [managed runtime verifier](../charts/hybridteam-catalog/files/run_substrate.py) checks the native kagent harness, the structured result and its receipt. The [local CLI workflow](codex-work.md) runs outside the managed project.
