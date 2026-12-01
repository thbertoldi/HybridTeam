# HybridTeam architecture

**Hack Week design draft · 30 November 2026.** A developer should be able to select an agent for a task, see exactly which revisions and permissions it requests, and let another engineer inspect what happened afterwards. The first runnable slice is a versioned CI report reader, a local kagent installation and an independent OpenHands sandbox. The shared application below is the proposed next layer. [Lab and evaluation results](../lab/README.md)

## A task crosses three boundaries

```mermaid
flowchart TB
    subgraph Clients
      Web[Catalog and review UI]
      Terminal[Herdr terminal or CLI]
    end
    subgraph Core["Proposed core in Kubernetes"]
      API[Authenticated API]
      Catalog[Catalog and policy decisions]
      Runs[Run controller and event ingestion]
      DB[(PostgreSQL)]
      Artifacts[(Content-addressed artifacts)]
    end
    subgraph Execution["Project execution boundary in Kubernetes"]
      Adapter[Runtime adapter]
      Sandbox[Isolated session and workspace]
      Gateway[Model gateway]
      Tools[Scoped tool services]
    end
    Web --> API
    Terminal --> API
    API --> Catalog
    API --> Runs
    Catalog --> DB
    Catalog --> Artifacts
    Runs --> DB
    Runs --> Adapter --> Sandbox
    Sandbox --> Gateway --> Model[Allowed model endpoints]
    Sandbox --> Tools --> Project[Project resources and knowledge]
    Sandbox -->|session events| Runs
    Tools -->|decision and outcome| Runs
    Gateway -->|model and usage| Runs
```

1. **Submit.** The client sends a task description, project, task-specific inputs and an optional PR URL and head SHA. A CI report is input for one run. A team procedure is a versioned knowledge source which the run may consult. The API returns a run ID that survives a client disconnect.
2. **Resolve.** The catalog searches by task category, required capabilities and project component. The first selection rule filters unavailable or prohibited combinations and prefers the smallest set of required capabilities. The user or curator confirms the candidate. Quality comparisons need observed runs and human reviews. Store the selection decision alongside the exact package digest, model binding, grants, sandbox profile and limits.
3. **Run.** The controller dispatches through a runtime adapter and records the native revision, session ID and sandbox identity. A kagent adapter creates an AgentTemplate and Agent, binds a namespace-local Harness and ModelConfig, waits for a prepared revision and invokes its session over A2A. A proposed OpenHands adapter would materialize the supported profile fields and subscribe to Agent Server events. Import reports must identify unsupported fields before scheduling.
4. **Review.** The core records the terminal state, outputs and evidence references. A reviewer can open a PR to see all associated runs, or open an agent revision to see its PRs. Links are scoped by project and persisted with the observed head SHA. A rating or comment records the author and time separately from automated checks.

## Configuration and ownership

The source-code study of eleven harnesses by Barbaste and colleagues describes seven dimensions. We use these to ask what is configurable in a particular runtime version. The control points and verification methods in this table are HybridTeam design choices. [Paper, Figure 1 and Table 1](https://arxiv.org/pdf/2609.00006v1#page=4)

| Harness dimension | What the catalog or deployment owner records | How to check a run |
| --- | --- | --- |
| Execution loop | Harness image/digest, instruction revision, stop and iteration limits | Native completion reason, iteration count |
| Model integration | Logical model slot, approved endpoints, routing rule, context limit | Resolved model, gateway request ID and token usage |
| Tools and actions | Tool revision, operation schema and requested scopes | Tool call ID, authorized action and returned result |
| Memory and context | Input references, consulted knowledge revision, retention boundary | Source digest or passage ID, retrieval or context event |
| Safety and permissions | Project identity, sandbox, allowed paths, egress and approvals | Enforcement decision, reviewer where required, outcome |
| Orchestration | Session owner, optional delegation and inherited budget | Parent–child run IDs and cancellation status |
| Extensibility | Skill revision and how the runtime loads it, adapter and protocol versions | Loaded revision, invocation event if one exists |

For each field the adapter should report whether the product exposes it as fixed behavior, a configurable field, an extension or an unsupported capability. A skill embedded into the system prompt can be shown as **loaded**. Only a distinct invocation can justify **invoked**. A tool listed in an AgentTemplate is **declared**. An action event and a matching result establish what it did.

## What the core stores and enforces

| Record | Owner and lifecycle | Implementation boundary |
| --- | --- | --- |
| Agent, skill, tool and knowledge-source revisions | Authors submit, a project curator reviews, an approver promotes, an owner retires. Each revision has an owner, digest and provenance. | PostgreSQL indexes identities, permissions, labels and dependencies. Artifact storage holds immutable definitions. Git, a directory or OCI can carry an exported package. |
| Configuration and bindings | Pin component revisions. The platform operator owns approved runtime images, model and tool endpoints. A project owner grants use for a particular scope and expiry. | The core snapshots resolved revisions and grants. External policies can revoke future starts and outstanding credentials. Running work needs explicit cancellation on urgent revocation. |
| Run and evidence | A run belongs to one project and principal. Input and output visibility follows that project. A reviewer adds an independent verdict and comments. | Append events keyed by run, source and native event ID. Deduplicate retried deliveries. Keep raw transcripts and artifacts under access control with retention and redaction. |
| Model cost and routing | The operator sets allowed providers, data residency, per-run budget and permitted fallback. | The gateway records selected model, tokens, latency and price version when available. Reject forbidden fallbacks and cancel on limits. Self-hosted inference records usage and deployment cost separately. |

A Kubernetes service account belongs to the workload. Each tool service checks the specific project, operation and run identity. Grant read access to the selected repository or CI report independently of permission to write a PR. An approval is enforced at the service that performs the action. A separate worker sandbox bounds filesystem, network and process access. Kubernetes RBAC protects Kubernetes resources. Restrictions on Git, CI and external storage belong at their respective interfaces.

## Open protocols and candidate integrations

| Boundary | First choice | What needs to be demonstrated |
| --- | --- | --- |
| Author and exchange | Open Agent Specification for the logical definition, Agent Skills for portable procedure text, HybridTeam manifest for curation metadata and hashes | The checked-in bundle imports with PyAgentSpec and the narrow adapter renders it for kagent. Field mappings and limitations are explicit. [Format and authoring](catalog.md) |
| Call an agent | kagent exposes a session over A2A. Herdr could initially host a plain CLI client and later use an ACP adapter for richer interaction. | Reconnection to the same remote session and backend enforcement for every client. Herdr integration is proposed. |
| Use a tool | An MCP endpoint can advertise tool contracts. The project-scoped service checks permissions before executing a call. | Record the same call ID in the session and the tool audit. Test an allowed read and a denied write with the same identity. |
| Run and compare | kagent with a Kubernetes WorkerPool for central execution. OpenHands Agent Server for coding sessions. NVIDIA NeMo Helix is a candidate for comparing run traces and human evaluations. | Keep the runtime and evaluation choices independent. A comparison needs matched tasks, inputs, model and budgets. [Helix experiments](https://github.com/NVIDIA-NeMo/nemo-helix/blob/dff9f3f7ad3238b83a0245ef01bafe84414416de/docs/evals/experiments.mdx) |

The first adapter can call kagent headlessly. A project that brings its own harness could use Agent Substrate and its `env` workspace API. The OpenHands SDK also offers a coding harness with a Kubernetes workspace adapter. [Engine comparison and local checks](runtime-engines.md)

## Open decisions for the two project owners

- Which component revisions and decisions must a reviewer see before approving the first shared configuration?
- Which runtime makes a single project-scoped tool call and its denial easiest to explain and verify?
- Which minimum core API should the first two clients share? A starting set is register revision, search catalog, request run, fetch events and attach review.
- Where should organizational procedures live for the first team? A versioned document reference is enough for the pilot. Add retrieval or RAG once a task demonstrates a discovery problem.
- Which evidence justifies another integration? The gate for Herdr, a Rancher extension, NVIDIA tooling or another gateway is a concrete capability with a repeatable acceptance test.
