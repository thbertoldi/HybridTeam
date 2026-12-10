# HybridTeam

HybridTeam brings software engineering tasks to agents on a shared Kubernetes cluster. A developer describes the outcome, supplies the project context and agrees on how to judge the work. The team can inspect the proposed executor and its permissions before it runs, then trace the result back to the configuration that produced it.

Consider two requests about the same API. Reviewing a pagination change calls for the diff, the public contract and a review skill. Writing a migration guide calls for both interfaces, the intended audience and a documentation skill. Opening a pull request adds a separate requirement for a tool and permission in the destination repository.

## From request to delivery

```mermaid
flowchart LR
  T["Engineering task"] --> B["Confirmed brief"]
  B --> P["Proposed agent configuration"]
  C["Project catalog"] --> P
  M["Applicable approved Case"] -.-> P
  P --> H["Developer inspects or revises"]
  H --> K["kagent and Substrate"]
  K --> R["Artifact and run evidence"]
  R --> E["Owner evaluates the delivery"]
```

HybridTeam handles the work around execution. Its catalog describes the model, harness, runtime, skills, sources, tools and permissions an agent can use. The planner selects relevant revisions for a task. kagent prepares and dispatches the bound agent. Substrate runs its actor in an isolated environment. The execution receipt distinguishes components selected for the task from operations the agent actually performed.

## Repository guide

| To understand… | Read… |
| --- | --- |
| How tasks, people, components and execution fit together | [Architecture](docs/architecture.md) |
| What can be versioned and shared across projects | [Catalog and agent packages](docs/catalog.md) · [Package schema](schemas/agent-package-v1alpha1.json) |
| How the project represents its catalog on Kubernetes | [Catalog Helm chart and resource definitions](charts/hybridteam-catalog) |
| Where the cluster operator interacts with HybridTeam | [Rancher extension](charts/hybridteam-rancher) |
| How the platform is distributed | [SUSE AI Factory Blueprint](deploy/ai-factory/README.md) |

The files on this branch cover the catalog foundation, packaging and Rancher extension. The development lab also exercises a separate Task Studio, project-level curation and task-specific execution. Each new model API or external tool needs a verified runtime binding and authorization at its destination.
