# HybridTeam

HybridTeam is a workspace for giving software engineering work to an agent on a shared Kubernetes cluster. A developer describes the outcome, supplies the project context and agrees on how to judge the result. Before anything runs, the developer can see which agent, model, skills and permissions the project proposes for that task.

A request to review a pagination function can start with the function and its contract. A request to write a migration guide needs the old and new interfaces and an intended audience. The developer can change the brief or request an additional skill, inspect the revised plan, then run it. The finished task keeps the artifact, the runtime session and the owner's assessment together. [Product walkthrough and responsibilities](docs/product.md)

```mermaid
flowchart LR
  A["Developer or imported work item"] --> B["Confirm the engineering brief"]
  B --> C["Inspect or revise the proposed executor"]
  P["Project catalog and approved Cases"] --> C
  C -->|Run| K["kagent session on Substrate"]
  K --> E["Artifact and observed tool calls"]
  E --> H["Owner evaluation"]
```

## Explore the workspace

| I want to… | Start here |
| --- | --- |
| Describe a task and inspect the proposed executor | **Task studio**. Confirm outcome, context, constraints and acceptance. Inspect each selected revision and its purpose before dispatch. [Workspace guide](workspace/README.md) |
| Read a skill or propose a new component | **Catalog**. Open a skill to read its instructions, or register a model API, MCP gateway, tool, activity source or agent for review. [Catalog and sharing](docs/catalog.md) |
| Bring work in from an issue tracker or Git | **Connections → Activity**. Bind a reviewed integration, sync its work items, then draft a task from one of them. [Sources and access](workspace/README.md#activity-and-attribution) |
| Give someone a project responsibility | **Project access**. Inspect effective permissions and manage individual assignments for the selected namespace. [Permission model](docs/product.md#what-the-project-controls) |
| Install the platform and inspect a run | Install the downstream application through the SUSE AI Factory Blueprint and the extension on the Rancher management cluster. [Installation](deploy/ai-factory/README.md) · [Lab walkthrough](lab/README.md#final-hack-week-demonstration) |

## How it runs

The standalone Task Studio and the Rancher extension share the project's Kubernetes task and catalog records. HybridTeam owns elicitation, selection of a sufficient configuration and evaluation against the brief. kagent prepares and runs the selected agent revision. Substrate supplies the worker that runs its isolated actor. The lab includes an engineering executor for supplied materials and a specialized CI reader that can exercise a narrow external grant. A general external action needs a corresponding runtime binding and permission at its destination. [Architecture, diagrams and resource measurements](docs/architecture.md)

| Repository area | Contents |
| --- | --- |
| [Project controller and catalog](charts/hybridteam-catalog) | Kubernetes schemas, admission policies, planner and runtime adapter |
| [Task Studio](workspace) | Developer interface, Rancher session handling, activity connections and schedules |
| [Rancher extension](charts/hybridteam-rancher) | Project tasks, agent and component inspection, Case review |
| [Package format](docs/catalog.md) | Export and inspect agent packages for sharing. [Versioned JSON schema](schemas/agent-package-v1alpha1.json) |
| [Deployment](deploy/ai-factory) | Factory Blueprints and versioned Helm charts |
