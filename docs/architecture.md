# Target architecture

1. A developer submits a software engineering task through the project API. The elicitation agent clarifies the outcome, constraints and acceptance criteria with the developer.
2. The planner selects approved models, harnesses, skills, tools, knowledge sources and reusable cases for that project. The elicitation agent has its own governed configuration.
3. The execution service resolves the selected revisions against current grants and runs the task in an isolated Kubernetes workload.
4. The same project UI runs in Rancher and at a standalone URL. Standalone Kubernetes deployments use OpenID Connect with Authentik or another compatible identity provider. It exposes agents, skills, knowledge, tools, permissions and current task state. Herdr connects through the project API. SUSE AI Factory distributes HybridTeam as a Blueprint.

The catalog, namespace roles, package renderer, Rancher extension registration and Blueprint manifests are implemented. Project task intake, governed dispatch and the Herdr API client are pending.
