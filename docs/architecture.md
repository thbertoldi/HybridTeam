# Clear to Humans architecture

Studio connects a request, an editable brief, the agent configuration, an execution receipt and a human decision. [Local Studio](studio-codex.md) uses the operator's private state, Codex CLI and configured scope. A managed project uses Kubernetes identities, reviewed components and a controller. The two paths share review views and keep their approvals separate.

## From request to result

In a managed project, a task owner can ask for a project artifact, supply materials, choose a compatible profile or require specific skills. The [delivery contract](task-contract.md) describes the requested work. The project controller checks the proposed [composition](composition.md) against the catalog, runtime bindings and grants during planning and again before dispatch.

```mermaid
sequenceDiagram
  accTitle: Managed task decisions and records
  accDescr: The owner confirms the brief and chooses whether to run a proposed agent. The controller rechecks the plan. After execution the owner examines the evidence and assesses the result. A separate human review controls reuse.
  actor Owner as Task owner
  participant Project as Studio and controller
  participant Catalog
  participant Runtime as kagent and Substrate
  actor Reviewer as Project reviewer
  Owner->>Project: Describe the request and supply material
  Project-->>Owner: Ask questions and propose a brief
  Owner->>Project: Confirm scope and criteria
  Project->>Catalog: Check components and Cases
  Project-->>Owner: Explain the plan and gaps
  Owner->>Project: Authorize a ready plan
  Project->>Project: Recheck plan and access
  alt Plan changed or access missing
    Project-->>Owner: Explain why dispatch stopped
  else Confirmed plan still valid
    Project->>Runtime: Open a session with the selected inputs
    Runtime-->>Project: Report result, calls and available usage
    Project-->>Owner: Show result and evidence by criterion
    Owner->>Project: Record the assessment
    opt Curator submits a Case after acceptance
      Reviewer->>Catalog: Review the exact stored revision
    end
  end
```

The controller uses kagent's Model Context Protocol (MCP) endpoint to open a session and read activity. It retrieves available token usage through the Agent2Agent (A2A) `GetTask` operation. The [adapter](../charts/hybridteam-catalog/files/run_substrate.py) links the session, runtime task and observed operations to the execution. [Recover an interrupted run](execution-recovery.md) if the recorded effects are uncertain.

For example, an attached CI report needs a model, harness, runtime and summarization skill. Requesting the project's record and evidence marker adds a source, a read tool, a grant and a marker skill. Check the `read_ci_report` call ID and destination receipt to establish a read. [Project profiles](../charts/hybridteam-catalog/templates/project-components.yaml) · [Compare two CI report sources](../lab/README.md#compare-two-ci-report-sources)

## Managed deployment

The [reference lab](../lab/README.md) places Rancher and SUSE AI Factory on the management cluster and project records, the controller and execution services on the target cluster. A Kubernetes Service routes inference to Ollama on the host. Check the [Factory installation guide](../deploy/ai-factory/README.md) for prerequisites.

```mermaid
flowchart TB
  accTitle: Managed project deployment
  accDescr: The Studio and Rancher clients use the signed-in user's access to project records. Factory installs the controller. The controller clarifies the task and opens a runtime session. A project CI read requires its own connector.
  subgraph Management["Management cluster"]
    UI["Rancher Dashboard<br/>HybridTeam extension"]
    Factory["SUSE AI Factory<br/>Fleet and Helm"]
  end
  subgraph Target["Target cluster"]
    API["Project API<br/>Tasks and catalog"]
    Core["Controller<br/>Elicitation and planning"]
    K["kagent<br/>Agent and harness"]
    S["Substrate worker<br/>gVisor sandbox"]
    T["CI connector<br/>Scoped Kubernetes read"]
    API <-->|spec and status| Core
    Core -->|open session| K
    K -->|run actor| S
    S -->|optional MCP call| T
  end
  W["Studio<br/>Vue and FastAPI"]
  O["Ollama<br/>Intake and execution models"]
  W -->|Rancher user proxy| API
  UI -->|Rancher user proxy| API
  Factory -.->|install or upgrade| Core
  Core -->|clarify| O
  S -->|infer| O
```

### Who owns each part?

| Component | Responsibility in this installation |
| --- | --- |
| Liz and the optional HybridTeam MCP bridge | The Rancher AI backend calls the bridge on the management cluster to open a draft, fetch the current question or submit the owner's reply. The bridge authenticates the caller at the downstream project API. The project elicitor prepares the brief and the owner continues in Task Studio. The official chat panel requires Rancher Prime. [Integration and handoff diagram](../deploy/rancher-ai/README.md) |
| Rancher Dashboard and HybridTeam extension | Show Tasks, Agents, Catalog and Cases. Requests use the signed-in person's access to the selected project namespace. Kubernetes admission verifies who owns the task when it is created or changed. [Dashboard client](../charts/hybridteam-rancher/files/tasks.js) · [Rancher authentication proxy](https://ranchermanager.docs.rancher.com/v2.14/reference-guides/rancher-manager-architecture/communicating-with-downstream-user-clusters) |
| SUSE AI Factory, Fleet and Helm | The administrator installs or upgrades the HybridTeam Blueprint. Fleet delivers the chart to the target cluster and reports readiness. The [project workload](../deploy/ai-factory/aiworkloads/hybridteam-project.yaml) pins the Blueprint for an existing kagent and Substrate runtime. [Release isolation](release-isolation.md) |
| Project API and catalog | Two namespaced Kubernetes resources form the application contract. `EngineeringTask` holds the request, confirmed brief, plan, run receipt and owner evaluation. `CatalogEntry` describes versioned components and Cases. The project curator manages which component revisions are available. [Task schema](../charts/hybridteam-catalog/crds/engineeringtasks.yaml) · [Catalog schema](../charts/hybridteam-catalog/crds/catalogentries.yaml) |
| Project workflow controller | A Python controller reads tasks and updates their status. Its elicitor calls Ollama with the project's clarification skill, asks for missing information, proposes an editable acceptance check and identifies the task type. The owner confirms the brief. A deterministic planner checks enabled profiles, component pins, capabilities, live runtime bindings and destination permissions. It checks again before dispatch. [Elicitor](../charts/hybridteam-catalog/files/elicitation.py) · [Planner](../charts/hybridteam-catalog/files/planner.py) · [Controller](../charts/hybridteam-catalog/files/workflow.py) |
| kagent 1.0.1 and the agent harness | A kagent `Agent` binds an `AgentTemplate` (model configuration and exposed tools) to a `Harness` (how the agent runs and which worker pool it uses). The controller prepares the revision and opens a session. The CI executor uses the Go ADK harness to call the model and handle its tool requests. [kagent configuration](https://github.com/kagent-dev/kagent/blob/v1.0.1/docs/architecture/configuration-and-compilation.md) · [Runtime adapter](../charts/hybridteam-catalog/files/run_substrate.py) |
| Substrate 1.0.0 and gVisor | Substrate manages the session's running actor on the shared worker pool. gVisor supplies its sandbox. PostgreSQL stores runtime session and task history. The harness points to RustFS for snapshots. The task and evaluation visible to the developer reside in the project API. [Substrate runtime](https://github.com/kagent-dev/substrate/tree/v1.0.0) · [kagent architecture](https://github.com/kagent-dev/kagent/blob/v1.0.1/README.md#architecture) |
| Ollama and the CI connector | The chart defaults use the same Ollama model for supplied and project CI reports. For the project record, a narrow adapter translates the selected tool request when needed. The MCP connector reads under its own Kubernetes service account. The destination grants access to one named report. The receipt links the model's choice, the actual call and the destination response. [Model adapter](../charts/hybridteam-catalog/files/runtime-ollama.py) · [Connector](../charts/hybridteam-catalog/files/runtime-ci-mcp.py) |

## Computational resources

The planner first requires capability coverage, compatible runtime bindings and a valid grant. Among feasible configurations it prefers fewer components and fewer surplus capabilities. This controls what the agent receives and can use. For the same composition, eligible Cases from different skill preferences compete together. A verified UID and generation take precedence over a version-only match. Then compare the size of the symmetric difference of the two sets of (component name, version) pairs divided by their union, excluding the agent. Two empty sets have distance zero. A replacement removes one pair and adds another. The final tie-breaker is the Case name. Instruction conflicts still require a human choice. Distance measures how much the configuration changed. It cannot predict quality or savings. CPU time, GPU time, latency and price are absent from the ranking. [Planner selection](../charts/hybridteam-catalog/files/planner.py)

The [controller deployment](../charts/hybridteam-catalog/templates/workflow.yaml) requests 25m CPU and 32 MiB memory, with limits of 300m CPU and 128 MiB memory. The Substrate worker, agent actor and model service have separate resource boundaries. [Inspect the actor, pool, resource settings and execution](../lab/README.md#inspect-execution-and-resource-settings) on the intended target. Use [usage metrics](usage.md) to compare recorded tool calls and reported executor tokens. Wall time includes waits.

The controller handles up to three tasks by default. Set `workflow.maxConcurrentTasks` to an integer from 1 to 8 after measuring the target's memory, worker pool and model throughput. This bounds work within a single controller process. Tasks waiting on model or runtime responses occupy a slot. The controller still polls the task collection. Independent replicas need shared claims and recovery before they can safely share a queue.

The engineering planner groups Cases offering identical pinned skill preferences per profile. It evaluates the preference once, preserves the Case-name tie-break and materializes the evidence for candidates as it tries them. During one planning pass, a failed physical binding is checked once for identical configurations. A later plan and the check before dispatch start fresh.

With Helm and PyYAML installed, run `python3 -B tests/benchmark_planner.py` from the repository root for [in-memory planning](../tests/benchmark_planner.py) with synthetic Cases. Run `python3 -B tests/test_controller_pool.py` for an [offline burst and restart check](../tests/test_controller_pool.py). Neither exercise measures live cluster capacity.

## Developer workspace and authentication

The developer can start in the standalone task studio or in the Rancher extension. Both use the same project namespace, task UID, catalog and execution receipt. The standalone UI hosts the elicitation conversation, editable brief, agent composition, component registration and review, source connections and individual project role assignments. Rancher hosts the native Factory installation, cluster administration, catalog inspection and Case approval. The task detail views link to each other. The extension offers the link for the configured project namespace and cluster. [Project admission](../charts/hybridteam-catalog/templates/workflow.yaml)

The [managed Studio service](../workspace/README.md#run-a-studio-for-an-existing-project) serves the Vue client and FastAPI endpoints on loopback by default. The user signs in with a local Rancher account in the workspace. FastAPI proxies project requests with that identity. SQLite holds source metadata, explicit run references, timer occurrences and review records. [Capture storage](artifact-storage.md) defaults to SQLite with an optional private S3-compatible bucket for PNGs. The downstream controller performs elicitation, selects a configuration and dispatches to Substrate.

Connections import Git activity or work items into an editable task draft. A new remote connection pins the reviewed integration revision to its authorized site and project. Both manual and scheduled syncs recheck that binding. An explicit run reference can be resolved against the project execution receipt. A timer can sync a connection or repeat a previously completed task. Repetition rechecks the saved configuration and uses an expiring credential scoped to the owner's cluster. The task owner evaluates the delivery. [Connector support](../workspace/README.md#activity-and-attribution) · [Schedule handling](../workspace/hybridteam_workspace/automation.py)

### Delivery checks for general engineering work

For an engineering deliverable, kagent validates a structured result containing the artifact or a description of indispensable missing input. The controller records a question as an incomplete run and keeps the original task for inspection. A completed run records the returned artifact and observed tool calls. The owner evaluates the technical content against the confirmed criteria. The owner can start a revised task when more information is needed after dispatch. [Execution adapter](../charts/hybridteam-catalog/files/run_substrate.py)

The native Ollama profile uses a project inference adapter. It sends the confirmed messages and selected skill instructions without offering tools. It encodes the provider’s actual text as the artifact or missing input. The second profile sends Chat Completions to the local OpenAI-compatible endpoint and uses its structured output. Both check the model against the local weights digest. [Native protocol adapter](../charts/hybridteam-catalog/files/engineering_api.py) · [kagent compatible endpoint](https://kagent.dev/docs/kagent/latest/setup/model-providers/byo-openai/)

Ollama controls the context window and output length by default. The native engineering and CI adapters forward explicit `num_ctx` and `num_predict` values from the bound ModelConfig's `spec.ollama.options`. Both adapters and the elicitor request the full input and reject [incomplete replies](../charts/hybridteam-catalog/files/ollama_chat.py), including a length stop with valid JSON.

[kagent 1.0.1](https://github.com/kagent-dev/kagent/blob/v1.0.1/go/core/internal/mcp/sessions.go#L30-L31) accepts up to 128 KiB for the entire first message, including the brief, materials and selected skills. A skill that fits the [catalog](catalog.md#read-a-skill-and-trace-its-use) can exceed this transport limit. The engineering adapter accepts requests up to 256 KiB and the CI adapter up to 128 KiB. Native chat and kagent RPC responses each have a 1 MiB read limit. If kagent clips a polling summary, the controller requests the complete final turn once and rejects a second clipped summary.

The engineering templates bind no project MCP tools. The kagent installation also has controller-wide built-in tools. The current contract requires zero observed calls for a successful engineering artifact. That check runs after execution. The runtime configuration and destination grants determine which actions a sandbox can take. [kagent runtime settings](https://github.com/kagent-dev/kagent/blob/v1.0.1/docs/architecture/process-configuration.md)

## Organizational memory and cases

[Project memory](project-memory.md) compares the local and Kubernetes paths. The local Codex pilot uses Studio's existing SQLite database for private revisions and reviews. It can suggest reviewed procedures and findings during elicitation. It does not synchronize local approvals with Kubernetes.

With `workflow.organizationalMemory` enabled, an eligible Case can contribute a [proposed acceptance check](elicitation.md#offer-an-acceptance-check-from-a-reviewed-case) before the developer confirms the task. The controller performs literal matching locally, records the source revision and rechecks it when the owner makes an explicit choice. The task receipt distinguishes accepting a check from reusing a pinned executor configuration.

An accepted engineering run planned with memory enabled can supply an [unsigned draft](case-draft.md). One human with the project's Case approval permission can approve the **exact stored revision** for reuse. This can be the task owner when authorized. The engineering planner records the applicable Case and the pins it retained, added or omitted. [Review and revision policy](catalog.md#approve-a-case-revision)
