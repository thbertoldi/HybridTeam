# HybridTeam and the execution platform

HybridTeam addresses a decision an engineering team makes before opening an agent session. For this piece of work, what would count as a successful delivery, which configuration can produce it and what access does the project authorize? The task preserves that decision so the owner can review what the executor actually delivered.

## A task from the developer's perspective

A developer wants a short migration guide for users moving from an offset API to cursor pagination. They supply both signatures, describe the audience, specify that the public API must stay unchanged, and ask for one example of moving to the next page. The planner can propose a documentation skill and a tool-free executor. The developer can request a code-review skill to check the example, inspect the updated proposal and then run it.

The same pattern fits a design comparison, a review of a supplied diff, proposed test cases or a code change returned in the task. The engineering executor works from the confirmed brief and supplied material. If the task calls for an unavailable source, a repository write or a command at a destination, the plan needs that capability and authorization. A returned patch can be reviewed by its owner. Applying the patch and observing a test run require execution support for those operations. [Planner](../charts/hybridteam-catalog/files/adaptation.py) · [Runtime adapter](../charts/hybridteam-catalog/files/run_substrate.py)

## What HybridTeam adds to kagent

| Responsibility | What owns it here |
| --- | --- |
| Agree on what to deliver | HybridTeam elicits outcome, context, constraints and acceptance. The owner can correct the brief and supply project materials. |
| Decide how to deliver it | HybridTeam checks project capabilities, compatible pinned components and live runtime bindings. With organizational memory enabled, a matching approved Case can supply a starting configuration. The proposal identifies retained, added and omitted components. |
| Prepare and execute the agent | kagent binds agent behavior to a harness, prepares a revision and opens its session. The harness uses its model configuration and its exposed tools. Substrate runs the actor on its worker pool. The lab uses gVisor. |
| Establish what happened | HybridTeam links the task to the session, task ID, selected skills, actual calls and output. Individual adapters can attach destination evidence. The owner evaluates delivery. A separately authorized human approves a specific Case revision before reuse. |

For example, a connector may expose a read operation while the run makes zero tool calls. The catalog describes availability, the plan identifies selection, and the receipt records use. Comparing these records answers a different question from inspecting an agent manifest alone. [kagent configuration contract](https://github.com/kagent-dev/kagent/blob/v1.0.1/docs/architecture/configuration-and-compilation.md) · [HybridTeam architecture and execution](architecture.md)

## What the project controls

| Project resource | Where to manage it | What takes effect |
| --- | --- | --- |
| Skills | **Catalog → Skill → Skill instructions** | A skill is a namespaced Kubernetes `CatalogEntry` with category `Skill`. Its version, capabilities, reference and instruction text are inspectable. An agent profile pins its component versions. The runtime adapter sends the selected instruction text and records its digest in the execution receipt. Helm seeds starter entries from Git. New Studio registrations live in the cluster. |
| Models and APIs | **Catalog → Register component → Model API** | Record the model identifier, provider, API, endpoint and runtime binding. A reviewer approves the current generation. The executor must also resolve the live runtime configuration. The lab offers native Ollama and OpenAI-compatible bindings to the same local Qwen weights. A hosted provider needs its own verified binding and credential. |
| MCP gateways, tools and grants | **Catalog → Register component** | A gateway describes the endpoint and transport. A tool identifies the operation, gateway and required permission. A permission identifies the destination subject, resource and allowed verb. A reviewer can inspect these records. A runtime integration must bind the operation to a live server and the destination must enforce access. The project CI connector provides a worked example of a read and a denied write. |
| Activity sources | **Catalog → Activity source**, then **Connections** | A reviewed source names an operator-registered site, project and optional branch. A connection manager selects the exact revision. Sync checks approval and scope, calls the read adapter and adds work items to the Activity inbox. A provider can supply task input without granting its API to the executor. |
| Individual access | **Project access** | The page shows effective permissions for the signed-in identity. An authorized administrator can assign an individual project role in the namespace. Catalog curation, revision approval, task submission and source administration have separate permissions. |
| Shared experience | **Rancher → HybridTeam → Cases** | A Case can preserve a procedure and evidence. Reuse requires an attributed human approval of the current generation. The engineering planner can use a compatible Case with pinned components when project memory is enabled. |

Project role management uses the signed-in user's Kubernetes access in that namespace. An administrator can delegate the `hybridteam-project-access-manager` Role. The UI edits individual subjects on the five managed RoleBindings for reader, author, curator, reviewer and connection manager. Grants from groups and other bindings still apply. An executor operating on a service uses its own destination identity and resource scope. [Project bindings](../charts/hybridteam-catalog/templates/project-access.yaml)

Changing a component specification creates a new Kubernetes generation. The curator can propose a revision, the reviewer can approve or reject it, and each consuming integration rechecks it before use. For a model or MCP gateway, **Verify runtime binding** compares the open catalog revision with the installed ModelConfig or RemoteMCPServer using the signed-in identity. It reports provider, protocol, endpoint and referenced credential differences. A matching definition establishes the binding. The execution receipt establishes observed use. The project also ships components through its versioned Helm release. The product tracks those shipped definitions separately from registrations made in the workspace. [Catalog API](../workspace/hybridteam_workspace/catalog.py) · [Component review](../charts/hybridteam-catalog/templates/component-reviews.yaml) · [Activity source walkthrough](../workspace/README.md#connect-a-reviewed-activity-source)

## Product direction

The following increments can be evaluated independently. Each row names an observable result.

| Increment | What would demonstrate it |
| --- | --- |
| Enterprise model and tool integrations | Add a permitted provider behind a project-scoped credential reference. Verify its actual model and operation, return a receipt and demonstrate that revoked access blocks the next run. Use the same checks for a managed MCP gateway. |
| SUSE project content | Let an authorized project curate approved agents, existing skills, brand guidance and organizational knowledge by revision and audience. Use one of those revisions for a real task and show which content reached the executor. The organization supplies the sources, access policy and rights to use that content. |
| Team notifications and a Herdr client | Open the same task in the web workspace and an authorized developer client. Deliver task-state notifications with a link back to the project record. Both clients must preserve the person's identity, scope and the same execution history. |
| Optional runtime isolation | Evaluate an OpenShell-backed execution option against the supported Substrate path using the same task contract, expected evidence, isolation and destination permissions. Record quality, resource use and operator effort before selecting it for a project. |
| Operating beyond the lab | Support shared hosting, identity federation, credential rotation, recovery and tenant isolation. Measure latency, cost and quality on the same representative engineering tasks. A correlated SUSE Observability view could link worker, model and tool activity to the execution ID. |

Current product flows use the local Rancher account and project namespace. A loopback Jira fixture exercises reviewed source imports with synthetic credentials. Provisioned provider access, a notifier, Herdr and an OpenShell execution adapter each need their own integration and acceptance evidence. [Workspace deployment and tests](../workspace/README.md) · [Runtime measurements](architecture.md)
