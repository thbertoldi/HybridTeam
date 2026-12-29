# HybridTeam architecture

HybridTeam turns an engineering request into an agreed task, chooses a configuration capable of doing it and records what happened when it ran. The developer can inspect the proposed agent before dispatch and evaluate its output against the original acceptance criteria. The engineering executor produces an artifact from the confirmed materials. The project also offers a specialized CI report reader with an optional destination grant.

## Implementation status

The lab has two Kubernetes clusters on one workstation. Rancher and SUSE AI Factory run on the management cluster. The HybridTeam controller, project records and execution services run on the downstream cluster, `hw26-agents`. The local Ollama process serves inference from the workstation through a Kubernetes Service. A deployment on separate machines could use the same boundaries. [Install the Blueprint](../deploy/ai-factory/README.md) · [Open the running demonstration](../lab/README.md#final-hack-week-demonstration)

```mermaid
---
config:
  flowchart:
    subGraphTitleMargin:
      top: 5
      bottom: 22
---
flowchart TB
  accTitle: HybridTeam deployment in the Hack Week lab
  accDescr: Both the Rancher extension and the standalone workspace reach the downstream project API with the user’s permissions. Factory installs the controller. The controller clarifies with Ollama and dispatches through kagent to a Substrate sandbox. Only a project read uses the CI connector.
  subgraph Management["Management cluster"]
    UI["Rancher Dashboard<br/>HybridTeam extension"]
    Factory["SUSE AI Factory<br/>Fleet and Helm"]
  end
  subgraph Downstream["Downstream cluster"]
    API["Project API<br/>Task and catalog records"]
    Core["HybridTeam controller<br/>Elicitation and planning"]
    K["kagent<br/>Agent and Harness"]
    S["Substrate worker<br/>gVisor sandbox"]
    T["CI connector<br/>Scoped Kubernetes read"]
    API <-->|spec and status| Core
    Core -->|open session| K
    K -->|run actor| S
    S -->|optional MCP call| T
  end
  W["Standalone task studio<br/>Vue and FastAPI on lab host"]
  O["Lab host · Ollama<br/>Qwen2.5-Coder 7B"]
  W -->|Rancher user proxy| API
  UI -->|Rancher user proxy| API
  Factory -.->|install or upgrade| Core
  Core -->|clarify| O
  S -->|infer| O
```

[Open the deployment diagram as a vector graphic](diagrams/deployment.svg)

### Who owns each part?

| Component | Responsibility in this installation |
| --- | --- |
| Liz and the optional HybridTeam MCP bridge | The Rancher AI backend calls the bridge on the management cluster to open a draft, fetch the current question or submit the owner's reply. The bridge authenticates the caller at the downstream project API. The project elicitor prepares the brief and the owner continues in Task Studio. The official chat panel requires Rancher Prime. [Integration and handoff diagram](../deploy/rancher-ai/README.md) |
| Rancher Dashboard 2.14.2 and HybridTeam extension 0.3.0 | Show Tasks, Agents, Catalog and Cases. Requests use the signed-in person's access to the selected project namespace. Kubernetes admission verifies who owns the task when it is created or changed. [Dashboard client](../charts/hybridteam-rancher/files/tasks.js) · [Rancher authentication proxy](https://ranchermanager.docs.rancher.com/v2.14/reference-guides/rancher-manager-architecture/communicating-with-downstream-user-clusters) |
| SUSE AI Factory 2.4.0, Fleet and Helm | The administrator installs or upgrades the HybridTeam Blueprint. Fleet delivers the chart to the target cluster and reports readiness. Blueprint 0.3.8 installs the project workflow on an existing kagent and Substrate runtime. [Blueprint](../deploy/ai-factory/blueprints/hybridteam-0.3.8.yaml) |
| Project API and catalog | Two namespaced Kubernetes resources form the application contract. `EngineeringTask` holds the request, confirmed brief, plan, run receipt and owner evaluation. `CatalogEntry` describes versioned components and Cases. The project curator manages which component revisions are available. [Task schema](../charts/hybridteam-catalog/crds/engineeringtasks.yaml) · [Catalog schema](../charts/hybridteam-catalog/crds/catalogentries.yaml) |
| HybridTeam workflow controller | A Python controller reads tasks and updates their status. Its elicitor calls Ollama with the project's clarification skill, asks for missing information, proposes an editable acceptance check and identifies the task type. The owner confirms the brief. A deterministic planner checks enabled profiles, component pins, capabilities, live runtime bindings and destination permissions. It checks again before dispatch. [Elicitor](../charts/hybridteam-catalog/files/elicitation.py) · [Planner](../charts/hybridteam-catalog/files/planner.py) · [Controller](../charts/hybridteam-catalog/files/workflow.py) |
| kagent 1.0.1 and the agent harness | A kagent `Agent` binds an `AgentTemplate` (model configuration and exposed tools) to a `Harness` (how the agent runs and which worker pool it uses). The controller prepares the revision and opens a session. The CI executor uses the Go ADK harness to call the model and handle its tool requests. [kagent configuration](https://github.com/kagent-dev/kagent/blob/v1.0.1/docs/architecture/configuration-and-compilation.md) · [HybridTeam runtime adapter](../charts/hybridteam-catalog/files/run_substrate.py) |
| Substrate 1.0.0 and gVisor | Substrate manages the session's running actor on the shared worker pool. gVisor supplies its sandbox. The pool has one worker in this lab. PostgreSQL stores runtime session and task history. The harness points to RustFS for snapshots. The task and evaluation visible to the developer reside in the project API. [Substrate runtime](https://github.com/kagent-dev/substrate/tree/v1.0.0) · [kagent architecture](https://github.com/kagent-dev/kagent/blob/v1.0.1/README.md#architecture) |
| Ollama and the CI connector | Ollama serves the same quantized Qwen2.5-Coder model to both profiles. For the project record, a narrow adapter translates the selected tool request when needed. The MCP connector reads under its own Kubernetes service account. The destination grants access to one named report. The receipt links the model's choice, the actual call and the destination response. [Model adapter](../charts/hybridteam-catalog/files/runtime-ollama.py) · [Connector](../charts/hybridteam-catalog/files/runtime-ci-mcp.py) |

## From request to result

```mermaid
sequenceDiagram
  accTitle: HybridTeam request, selection and execution
  accDescr: After clarification and owner confirmation, HybridTeam shows the configuration and rechecks its grant. A changed plan blocks dispatch. A valid plan opens a kagent session on Substrate. A project report requires a destination read. The owner receives evidence and evaluates the result.
  participant Owner as Task owner
  participant HT as HybridTeam
  participant K as kagent
  participant S as Substrate sandbox
  participant CI as CI destination
  Owner->>HT: Describe the task
  HT-->>Owner: Ask for the source and criteria
  Owner->>HT: Confirm the brief
  HT-->>Owner: Show agent, components and grants
  Owner->>HT: Run the confirmed plan
  HT->>HT: Recheck revision and grant
  alt Revision or grant changed
    HT-->>Owner: Block dispatch and explain why
  else Valid plan
    HT->>K: Open agent session
    K->>S: Start actor and harness
    opt Project record required
      S->>CI: Retrieve named report via MCP
      CI-->>S: Return report and read receipt
    end
    S-->>K: Return answer and activity
    K-->>HT: Task ID, session ID, activity and usage
    HT-->>Owner: Show result, evidence and checks
    Owner->>HT: Evaluate the delivery
  end
```

[Open the task sequence as a vector graphic](diagrams/task-execution.svg)

For an engineering artifact, the developer confirms the brief and can add project materials, prefer a compatible executor, or request specific skills. The planner adapts the configuration before showing it. A code review and a design comparison can use the same model and different skills. For the specialized CI example below, an attached report calls for a model, harness, runtime and summarization skill. Requiring the project's record and its evidence marker adds a source, a read tool, a grant and a marker skill. The model helps interpret the request. The planner chooses among the compatible profiles. Only the executor calls the CI tool, and only on the project-record path. OpenHands was exercised separately in the lab. [Project profiles and component definitions](../charts/hybridteam-catalog/templates/project-components.yaml) · [Demonstration steps](../lab/README.md#final-hack-week-demonstration)

On the control path, HybridTeam uses kagent's Model Context Protocol (MCP) endpoint to open a session and read activity. It retrieves available token usage through the Agent2Agent (A2A) `GetTask` operation. On the task path, the agent's `read_ci_report` MCP tool reaches the project connector. Its call ID and destination receipt establish that the agent actually read the report. [Session and execution adapter](../charts/hybridteam-catalog/files/run_substrate.py)

## Computational resources

The planner first requires capability coverage, compatible runtime bindings and a valid grant. Among feasible configurations it prefers fewer components and fewer surplus capabilities. This controls what the agent receives and can use. CPU time, GPU time, latency and price are absent from the ranking. [Planner selection](../charts/hybridteam-catalog/files/planner.py)

In the 9 December lab inspection, kagent's actor defaults were **1 CPU and 1 GiB per actor**. The compiler incorporates those limits into each agent revision. The shared worker pool had **one ready replica** and its worker container had no explicit Kubernetes CPU or memory requests or limits. The HybridTeam controller had a request of **25m CPU / 32 MiB** and limits of **300m CPU / 128 MiB**. It handles up to three reconciliations concurrently. Inference runs in host Ollama, outside the actor's resource allowance. The project had no automatic worker scaling or per-project inference budget. [kagent compilation contract](https://github.com/kagent-dev/kagent/blob/v1.0.1/docs/architecture/configuration-and-compilation.md) · [Controller deployment](../charts/hybridteam-catalog/templates/workflow.yaml) · [Kubernetes resource accounting](https://kubernetes.io/docs/concepts/configuration/manage-resources-containers/)

| Recorded CI execution | Components | External tool calls | Executor tokens | Dispatch to recorded completion | Acceptance |
| --- | ---: | ---: | ---: | ---: | ---: |
| Attached report, `ci-brief-reader` | 4 | 0 | 1,335 | 19 s | 4/4 |
| Project record and marker, `ci-summarizer` | 8 | 1 | 1,813 | 12 s | 5/5 |

These are single runs of different tasks. The token counts cover the executor and the durations start at dispatch. Elicitation costs, GPU usage and monetary cost were outside that measurement. To evaluate an optimization, replay the same brief and acceptance criteria on alternative eligible configurations. Record quality, model calls and tokens across both stages, elapsed time, host inference usage and worker consumption per accepted delivery. [Inspect the lab measurements](../lab/README.md#inspect-execution-and-resource-settings)

The controller handles up to three tasks by default. Set `workflow.maxConcurrentTasks` to an integer from 1 to 8 after measuring the target's memory, worker pool and model throughput. This bounds work within a single controller process. Tasks waiting on model or runtime responses occupy a slot. The controller still polls the task collection. Independent replicas need shared claims and recovery before they can safely share a queue.

The engineering planner groups Cases offering identical pinned skill preferences per profile. It evaluates the preference once, preserves the Case-name tie-break and materializes the evidence for candidates as it tries them. During one planning pass, a failed physical binding is checked once for identical configurations. A later plan and the check before dispatch start fresh. [Planning benchmark and load qualification](roadmap.md#p2-qualify-the-runtime-under-load)

## Developer workspace and authentication

The developer can start in the standalone task studio or in the Rancher extension. Both use the same project namespace, task UID, catalog and execution receipt. The standalone UI hosts the elicitation conversation, editable brief, agent composition, component registration and review, source connections and individual project role assignments. Rancher hosts the native Factory installation, cluster administration, catalog inspection and Case approval. The task detail views link to each other. The extension offers the link for the configured project namespace and cluster. [Open Task studio](http://127.0.0.1:18471/#/studio) · [Project admission](../charts/hybridteam-catalog/templates/workflow.yaml)

The Vue and FastAPI client runs as a loopback service on the lab workstation. The user signs in with a local Rancher account in the workspace. FastAPI proxies project requests with that identity. SQLite holds source metadata, explicit run references and timer occurrences. The downstream Kubernetes controller still performs elicitation, selects the sufficient configuration and dispatches to Substrate. Production hosting, federation through an external identity provider and a Herdr client remain architectural options. [Workspace guide](../workspace/README.md)

Connections import Git activity or work items into an editable task draft. A new remote connection pins the reviewed integration revision to its authorized site and project. Both manual and scheduled syncs recheck that binding. An explicit run reference can be resolved against the project execution receipt. A timer can sync a connection or repeat a previously completed task. Repetition rechecks the saved configuration and uses an expiring credential scoped to the owner's cluster. The task owner evaluates the delivery. [Connector support](../workspace/README.md#activity-and-attribution) · [Schedule handling](../workspace/hybridteam_workspace/automation.py)

The target catalog gives each tenant views of its knowledge sources, organizational memory and retained Cases. Publishing a new agent or skill for shared use requires approval. The division of responsibilities in a possible HybridTeam infrastructure layer remains open.

### Delivery checks for general engineering work

For an engineering deliverable, kagent validates a structured result containing the artifact or a description of indispensable missing input. The controller records a question as an incomplete run and keeps the original task for inspection. A completed run records the returned artifact and observed tool calls. The owner evaluates the technical content against the confirmed criteria. The owner can start a revised task when more information is needed after dispatch. [Execution adapter](../charts/hybridteam-catalog/files/run_substrate.py)

The native Ollama profile uses a project inference adapter. It sends the confirmed messages and selected skill instructions without offering tools. It encodes the provider’s actual text as the artifact or missing input. The second profile sends Chat Completions to the local OpenAI-compatible endpoint and uses its structured output. Both check the model against the local weights digest. [Native protocol adapter](../charts/hybridteam-catalog/files/engineering_api.py) · [kagent compatible endpoint](https://kagent.dev/docs/kagent/latest/setup/model-providers/byo-openai/)

Ollama controls the context window and output length by default. The native engineering and CI adapters forward explicit `num_ctx` and `num_predict` values from the bound ModelConfig's `spec.ollama.options`. Both adapters and the elicitor request the full input and reject [incomplete replies](../charts/hybridteam-catalog/files/ollama_chat.py), including a length stop with valid JSON.

[kagent 1.0.1](https://github.com/kagent-dev/kagent/blob/v1.0.1/go/core/internal/mcp/sessions.go#L30-L31) accepts up to 128 KiB for the entire first message, including the brief, materials and selected skills. A skill that fits the [catalog](catalog.md#read-a-skill-and-trace-its-use) can exceed this transport limit. The engineering adapter accepts requests up to 256 KiB and the CI adapter up to 128 KiB. Native chat and kagent RPC responses each have a 1 MiB read limit. If kagent clips a polling summary, the controller requests the complete final turn once and rejects a second clipped summary.

The engineering templates bind no project MCP tools. The kagent installation also has controller-wide built-in tools. The current contract requires zero observed calls for a successful engineering artifact. That check runs after execution. The runtime configuration and destination grants determine which actions a sandbox can take. [kagent runtime settings](https://github.com/kagent-dev/kagent/blob/v1.0.1/docs/architecture/process-configuration.md)

## Organizational memory and cases

[Project memory architecture and production options](project-memory.md) compares the local and Kubernetes paths. The local Codex pilot uses Studio's existing SQLite database for private revisions and reviews. It can suggest reviewed procedures and findings during elicitation. It does not synchronize local approvals with Kubernetes.

An eligible Case can contribute a [proposed acceptance check](elicitation.md#offer-an-acceptance-check-from-a-reviewed-case) before the developer confirms the task. The controller performs literal matching locally, records the source revision and rechecks it when the owner makes an explicit choice. The task receipt distinguishes accepting a check from reusing a pinned executor configuration.

Each organization chooses whether to enable organizational memory. In the target workflow a high-capacity model proposes a candidate Case from the procedure and its supporting evidence. The task owner evaluates the delivery. One person with the project's Case approval permission can approve the **exact revision** for reuse. This may be the owner or another authorized curator. The recorded approver and the revision remain inspectable. The lab demonstrates Case review independently. The engineering planner can reuse component pins from a matching approved Case and records the exact revision and changes. Automatic post-run Case proposals and acceptance against a live Jira tenant remain future work. The workspace includes a Jira Cloud issue reader. [Review and revision policy](catalog.md#approve-a-case-revision)

## Final Hack Week presentation

Use the existing Rancher session for the installed Factory workload, the component catalog, task intake and evaluation. In either completed CI task, open **Conversation**, **Confirmed brief** and **Substrate run** to move from the owner's request to the observed result. [Open the lab walkthrough](../lab/README.md#final-hack-week-demonstration)

## Future SUSE Observability StackPack

A proposed StackPack would correlate infrastructure, agent and tool metrics and traces by execution. Task Studio reads the signed-in project's retained receipts through Rancher. It serves per-run executor usage and observed tool calls at `/api/usage` and aggregates the same fields as Prometheus text at `/api/metrics`. Continuous collection, per-stage instrumenting, budget reservations and a cross-stack execution view have separate acceptance criteria. [Project usage and budget controls](usage.md)
