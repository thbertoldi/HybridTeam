# HybridTeam

HybridTeam is a software factory for human and agent collaboration on engineering tasks.

The Kubernetes catalog stores versioned agents, skills, tools, knowledge sources and other components. Namespace roles control reading, editing and approval. The Rancher extension registers catalog views. The SUSE AI Factory Blueprint packages the workload.

| Component | Implementation |
| --- | --- |
| Catalog and permissions | [Kubernetes resources and RBAC](charts/hybridteam-catalog) |
| Rancher extension | [JavaScript module and Helm chart](charts/hybridteam-rancher) |
| Agent packages | [Python CLI and package format](docs/catalog.md) |
| Installation | [SUSE AI Factory Blueprint](deploy/ai-factory/README.md) |

[Target architecture](docs/architecture.md) · [Knowledge](knowledge/)
