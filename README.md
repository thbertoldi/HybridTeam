# HybridTeam

HybridTeam helps a developer describe an engineering task, agree on what a successful outcome looks like and inspect the agent proposed to do the work. The Rancher extension shows the selected model, harness, skills, knowledge, tools and permissions. After a managed Substrate run, the developer can compare the result and observed operations with the agreed criteria.

In the Hack Week lab, an attached CI report needs four components and zero external calls. Reading the project's CI record and citing its evidence marker adds a source, a tool, a read grant and a skill. Both configurations run on Kubernetes and can be inspected from the same Rancher session. [Architecture, diagrams and resource use](docs/architecture.md) · [Open the lab demonstration](lab/README.md#final-hack-week-demonstration)

| Component | Implementation |
| --- | --- |
| Catalog, task API, planner and permissions | [Kubernetes resources and controller](charts/hybridteam-catalog) |
| Standalone developer workspace, source connections and schedules | [Open the workspace guide](workspace/README.md) |
| Rancher extension | [JavaScript module and Helm chart](charts/hybridteam-rancher) |
| Agent packages | [Python CLI and package format](docs/catalog.md) |
| Installation | [SUSE AI Factory Blueprint](deploy/ai-factory/README.md) |

[Agent configuration and interoperability](knowledge/)
