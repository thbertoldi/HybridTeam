# HybridTeam architecture

**Hack Week design draft · 1 December 2026.** The design starts with a shareable definition of an agent and its parts, a project-specific plan for a possible run, and an auditable record of the work. Developers use the same interface while the shared Kubernetes cluster holds credentials and runs the agents. The lab has a versioned CI reader on kagent and a separate OpenHands workspace. [Framework and example profiles](framework.md) · [Evaluation form](../lab/agent-evaluation.md)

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

## Where isolation is enforced

| Boundary | How it would apply to an agent run |
| --- | --- |
| Kubernetes admission | The cluster can use Kubewarden policies to reject an unsafe pod specification, such as an agent workload requesting a privileged host mount. A controller may serve many sessions on an existing worker. Check per-session restrictions in the worker too. [SUSE admission example](https://www.suse.com/blog/kubecon-na-2026-secure-supply-chain-platform/) |
| Isolated process and workspace | In our kagent lab, Agent Substrate runs the session on a gVisor worker. The OpenHands trial used Docker. Its SDK provides a Kubernetes SIG Apps Agent Sandbox adapter that can request a configured gVisor or Kata runtime class. These paths require their own isolation checks. [Recorded kagent run](../lab/evidence/kagent.json) · [OpenHands Kubernetes adapter](https://github.com/OpenHands/software-agent-sdk/blob/v1.65.0/openhands-workspace/openhands/workspace/agent_sandbox/README.md) |
| Sandbox policy from the SUSE demo | NVIDIA OpenShell is another candidate for the execution boundary. Its Linux supervisor uses Landlock for file access and seccomp-mediated network operations. Test the same reviewer profile against permitted and forbidden paths and destinations before selecting a backend. Combining OpenShell with a particular harness needs a separate integration test. [SUSE demo](https://www.suse.com/blog/agentic-secops-on-suse-ai-factory-with-nvidia-agent-safety-platform/) · [OpenShell architecture](https://docs.nvidia.com/openshell/latest/about/architecture) |
| Project permissions and approvals | The core binds a developer and project to a run. The service holding the resource enforces the permitted operation. A sandbox allowed to connect to Git may still be denied permission to publish a patch. Keep the grant, the service's decision and the actual result linked to the run. [Run evaluation](../lab/agent-evaluation.md) |

## Open protocols and candidate integrations

| Boundary | First choice | What needs to be demonstrated |
| --- | --- | --- |
| Author and exchange | Open Agent Specification for the logical definition, Agent Skills for portable procedure text, HybridTeam manifest for curation metadata and hashes | The checked-in bundle imports with PyAgentSpec and the narrow adapter renders it for kagent. Field mappings and limitations are explicit. [Format and authoring](catalog.md) |
| Call an agent | kagent exposes a session over A2A. Herdr could initially host a plain CLI client and later use an ACP adapter for richer interaction. | Reconnection to the same remote session and backend enforcement for every client. Herdr integration is proposed. |
| Use a tool | An MCP endpoint can advertise tool contracts. The project-scoped service checks permissions before executing a call. | Record the same call ID in the session and the tool audit. Test an allowed read and a denied write with the same identity. |
| Run and compare | kagent with a Kubernetes WorkerPool for central execution. OpenHands Agent Server for coding sessions. NVIDIA NeMo Helix is a candidate for comparing run traces and human evaluations. | Keep the runtime and evaluation choices independent. A comparison needs matched tasks, inputs, model and budgets. [Helix experiments](https://github.com/NVIDIA-NeMo/nemo-helix/blob/dff9f3f7ad3238b83a0245ef01bafe84414416de/docs/evals/experiments.mdx) |

The first adapter can call kagent headlessly. A project that brings its own harness could use Agent Substrate and its `env` workspace API. The OpenHands SDK also offers a coding harness with a Kubernetes workspace adapter. [Engine comparison and local checks](runtime-engines.md)

## Where SUSE AI Factory fits

Users install HybridTeam, the software factory, from SUSE AI Factory. The target workload includes HybridTeam's catalog plus the runtime dependencies. Rancher hosts the control panel on the management cluster. Herdr is intended to connect to the remote installation with a project-scoped identity. The chart work proceeds against upstream release artifacts in parallel with building selected open-source dependencies in the public Open Build Service. [Blueprint](../deploy/ai-factory/README.md) · [Interfaces and current evidence](product-interfaces.md)

A later release can add the task, plan and run API to the same product Blueprint and record the installed workload and Blueprint revision with each run. [Factory Blueprint lifecycle](https://documentation.suse.com/suse-ai-factory/latest/html/AI-Factory-usage/ai-factory-managing-blueprints.html)

<details>
<summary>Integration research from the SUSE demos</summary>

The **SecOps reference architecture** gives us a review workflow worth adopting. A person picks a target, approves a specific proposal before the write-capable sandbox starts, and controls merge. Independent tooling supplies the before-and-after result. We could apply that to an ordinary CI change with one agent and a reviewer. Evaluate OpenShell alongside the existing sandbox using the same task. Pin the sandbox policy revision and match its allow/deny events to the tool service's call and result. OpenShell's OCSF JSON export is best-effort, so missing events should mark the evidence as incomplete. SUSE's accompanying announcement identifies OpenShell as supported and describes further safety-platform components as planned. [SUSE SecOps design](https://www.suse.com/blog/agentic-secops-on-suse-ai-factory-with-nvidia-agent-safety-platform/) · [OpenShell audit export](https://docs.nvidia.com/openshell/observability/ocsf-json-export) · [SUSE support statement](https://www.suse.com/blog/suse-at-nvidia-gtc-berlin-2026-put-agentic-ai-to-work-without-giving-up-control-booth-3053/)

The **KubeCon supply-chain demo** gives us independent evidence for curation. For a harness built with a SUSE Application Collection image, verify the signature of that dependency. Pin the finished harness image separately and attach its software bill of materials (SBOM) and scan report for the matching digest and platform. The curator approves the package's own instructions and skills. Kubewarden admission can enforce pod policy at deployment. Authorization for reading a report or writing to a PR belongs at the service performing that action. The post describes the eBPF Runtime Enforcer as a technical preview. [SUSE supply-chain announcement](https://www.suse.com/blog/kubecon-na-2026-secure-supply-chain-platform/) · [Signature verification](https://docs.apps.rancher.com/developer-toolkit/verify-signatures-with-cosign) · [Scanner report identifiers](https://documentation.suse.com/cloudnative/vulnerability-scanner/latest/en/user-guide/querying-reports.html)

| Reusable interface | How it fits the Hack Week project |
| --- | --- |
| **SUSE Inference Endpoint Blueprint 1.0.1** | Bind `team-model` to the internal LiteLLM gateway in front of vLLM. The Blueprint supports team keys, model access, budgets and rate limits. Rendering `ci-summary@0.1.0` locally with a different kagent `ModelConfig` name preserved the package digest. A live trial could record the returned model and usage, then link the run to an OpenTelemetry trace in SUSE Observability. [Published Blueprint](https://github.com/SUSE/aif/blob/c1181e913455f34216a41e6d77b9469ce1539eb9/charts/aif-operator/files/blueprints/inference-endpoint-litellm-vllm-1.0.1.yaml) · [Factory telemetry guide](https://documentation.suse.com/suse-ai-factory/latest/html/AI-monitoring/index.html) |
| **SUSE Security Vulnerability Scanner MCP** | The experimental server exposes `get_image_vulnerability_summary`. Rendering upstream v0.12.0 with `mcp.readOnly=true` produced a cluster-wide binding with only `get`, `list` and `watch`. For a shared pilot, expose only the requesting project's reports. The authenticated Application Collection MCP is a separate source for vendor catalog metadata. [Scanner tools and read-only mode](https://documentation.suse.com/cloudnative/vulnerability-scanner/latest/en/user-guide/mcp-server.html) · [Chart binding](https://github.com/kubewarden/sbomscanner/blob/v0.12.0/charts/sbomscanner/templates/mcp/rolebinding.yaml) · [Application Collection MCP](https://docs.apps.rancher.io/developer-toolkit/mcp-server) |
| **Rancher AI Assistant (Liz)** | Before building a Rancher plugin, try registering a scoped HybridTeam catalog lookup as a custom specialist. Rancher's `AIAgentConfig` already accepts a system prompt, MCP endpoint, model override and tools requiring human confirmation. HybridTeam would retain the package revision, grants and PR review history. [Linked KubeCon agent demo](https://www.suse.com/blog/kubecon-na-2026-agentic-platform-management/) · [Rancher agent configuration](https://github.com/rancher/rancher-ai-agent/blob/5d4682dac98f0b754a804b7ace362d5fb0326454/crd-generation/api/v1alpha1/aiagentconfig_types.go) |

**Optional Factory trial.** Give a reviewer a single PR-linked run for a CI check on one image digest. Start with an exported scanner report as task input. For the tool trial, add a package revision and adapter binding for one read. Have the project tool service record that read and reject a write to a disposable fixture with the same identity. The reviewer should be able to recover the source report, package and policy revisions, tool decisions, model usage and human verdict from the run ID. The current adapter accepts an empty tool list. The Factory endpoint, scanner MCP and Rancher client are proposed integrations. [Current package and adapter](catalog.md)

The most useful handoff from the SecOps demo owners would be one redacted example PR, the scanner report behind it, and an allow/deny event pair with its policy revision. Those artifacts would let us test what a reviewer can reconstruct across the two systems.

</details>

## Open decisions for the two project owners

- Which component revisions and decisions must a reviewer see before approving the first shared configuration?
- Which runtime makes a single project-scoped tool call and its denial easiest to explain and verify?
- Which minimum core API should the first two clients share? A starting set is register revision, search catalog, request run, fetch events and attach review.
- Where should organizational procedures live for the first team? A versioned document reference is enough for the pilot. Add retrieval or RAG once a task demonstrates a discovery problem.
- Which evidence justifies another integration? The gate for Herdr, a Rancher extension, NVIDIA tooling or another gateway is a concrete capability with a repeatable acceptance test.
