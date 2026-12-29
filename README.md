# Clear to Humans

Clear to Humans helps organizations delegate work to AI agents and decide whether to accept the result. A task connects the requested outcome, the approved capabilities, the work performed and the evidence available to the reviewer. The owner can inspect the agent's claims, see what was checked independently and identify what still needs a decision.

The Studio and product use the name Clear to Humans. The repository, API group, chart names and existing installations keep their HybridTeam identifiers.

Teams curate models, skills, knowledge, tools and agent configurations. The managed project runs engineering tasks on Kubernetes under project permissions. The [local Studio pilot](docs/studio-codex.md) also accepts document tasks directly and can [suggest a skill or a finding](docs/codex-learning.md) from a delivery. A separate review determines what future tasks can reuse.

A request to review a pagination function can start with the function and its contract. A request to write a migration guide needs the old and new interfaces and an intended audience. The elicitor can suggest an acceptance check, such as showing the old and new command side by side. The developer can edit the check or request an additional skill, inspect the revised plan, then run it. The finished task keeps the artifact, the runtime session and the owner's assessment together. [Product walkthrough and responsibilities](docs/product.md)

**See a delivery without running the lab.** HybridTeam wrote the first version of the token-count reader in its own usage exporter. You can read the original brief and returned Python, see the test that caught a bug, and inspect the integrated fix. [How HybridTeam helped build itself](docs/usage.md#what-hybridteam-helped-build)

**Where the product is going.** [Next steps](docs/next-steps.md) shows how to test a delegated tool call, review the evidence and try the lesson on a second task. The [roadmap](docs/roadmap.md) covers installation, scaling and governance. [Build a local package preview](docs/roadmap.md#build-a-local-package-preview)

![Task Studio with an engineering request, project tasks and the available agents](docs/images/studio-desktop.png)

Explore the Studio with synthetic project data. [Sign in](docs/images/login-desktop.png) · [Reviewed Case suggestion](docs/images/studio-case-check.png) · [Case draft](docs/images/studio-case-draft.png) · [Usage metrics](docs/images/studio-usage.png) · [Dark theme](docs/images/studio-dark.png) · [Mobile layout](docs/images/studio-mobile.png)

## Try it

**To start from a task**, open [Studio with a local Codex account](docs/studio-codex.md#start-a-document-task-without-a-repository). Describe a decision, guide or procedure and provide the facts the author should use. [Look up related work](docs/project-retrieval.md) before confirming the brief. Inspect the delivery, evidence and limits before recording your assessment.

**To check what the proposed agent can deliver**, review the [delivery contract](docs/task-contract.md) before dispatch. Inspect [what each component contributes](docs/composition.md) and [whether an approved Case changed the choice](docs/catalog.md#scope-for-engineering-work). After execution, [inspect conflicting observations and missing evidence](docs/delivery-evidence.md#start-with-exceptions) before recording your decision.

**To evaluate specialization**, [freeze the fixed configurations](docs/profile-trial.md) and [reconcile attempts and active review time](docs/delivery-cost.md) for each accepted delivery. The local examples exercise the measurement process with synthetic tasks.

**If execution is interrupted**, [inspect the recorded identity and destination](docs/execution-recovery.md) before submitting any more work. Operators can [rehearse an upgrade and rollback](docs/execution-recovery.md#rehearse-an-upgrade-and-rollback) in a disposable cluster.

**To adapt a team procedure**, explore the [engineering templates](docs/engineering-skills.md) for SUSE Observability, OpenTelemetry, OBS and IBS. Try the Collector check with a synthetic trace, or review a pinned openSUSE packaging skill offline.

**To test tool permissions**, [preview one public OBS build in Studio](docs/obs-studio.md#try-it-without-a-cluster). Confirm the exact package and source revision, then withdraw the permission between preview and confirmation. The default exercise runs offline. An optional anonymous read checks real openSUSE Factory history.

**To work on HybridTeam itself**, [start a local Studio pilot](docs/studio-codex.md). Import a GitHub issue or commit, confirm the task and inspect the exact file, skills and test before dispatch. Review the proposed diff alongside the independent check and token usage. With local memory enabled, [review a suggested skill or project note](docs/studio-codex.md#curate-skills-and-knowledge-locally) and choose an approved revision in a later brief. Planning is the default. For two independent files, the [Codex batch tool](docs/codex-work.md) supports parallel requests and a read-only review workspace.

**To try Studio without a cluster**, [build a local preview](docs/studio-package.md) with `./tools/package-preview.sh --with-studio ../hybridteam-preview`. In the extracted Studio directory, run `./studio smoke` to check the API, web assets and anonymous access restrictions. Run `./studio preview` and open the printed URL to see the sign-in page. Working with project data requires a configured Rancher connection.

**With a configured project**, sign in to **Task Studio** with your Rancher local account. Open **Agent catalog**, set **Category** to **Skill** and select **Revise supplied code** to read its instructions. Under **Task studio**, paste a short function and its contract, then ask for a change with a checkable example. Confirm the brief, inspect **Agent configuration**, and select **Run in Substrate**. The result and execution evidence stay in the task. The Studio and HybridTeam extension both work on the Community edition used in the lab. The official **Ask Liz** panel requires Rancher Prime. [Studio setup and walkthrough](workspace/README.md) · [Liz integration](deploy/rancher-ai/README.md)

**With only Helm and a checkout**, preview the components that a project can install. Run this command from the repository root. Find `engineering-executor`, its pinned components and the instructions in `revise-code`. This renders manifests locally. A live run also needs the target cluster, model and runtime.

```sh
helm template preview charts/hybridteam-catalog \
  --kube-version 1.30.0 --set workflow.enabled=true \
  --show-only templates/project-components.yaml
```

**To resume your work**, open **Task studio → My actions**. Filter for questions, briefs, blocks, plans or deliveries to evaluate. [Usage metrics](docs/usage.md) links run times, model tokens, tool calls and owner evaluations to their tasks.

**To try Case reuse**, open a task from a synced activity or describe it in the Studio. With memory enabled and an applicable reviewed Case, the developer can add, edit or dismiss a proposed check before confirming the brief. [Prepare an unsigned Case from a reviewed delivery](docs/case-draft.md) · [Try the two sample Cases](docs/elicitation.md#offer-an-acceptance-check-from-a-reviewed-case) · [Measure missed and unwanted suggestions offline](docs/intake-evaluation.md) · [Find an imported issue or commit](workspace/README.md#activity-and-attribution)

**To install a project**, follow the Factory guide for the management and target clusters, then start the Studio with its own project data directory. The workstation rehearsal scripts assume the named Hack Week lab already exists. [Factory installation](deploy/ai-factory/README.md) · [Run a Studio for an existing project](workspace/README.md#run-a-studio-for-an-existing-project)

**Hack Week scope.** The lab has delivered code, documentation, a design decision and a scoped CI read. It also demonstrates a blocked repository write. The Git source uses fixture commits, the model API and MCP registration examples await review, and the two API configurations use the same local model. [What works, what was tested and what needs provisioning](docs/capabilities.md) · [Project usage and budget roadmap](docs/usage.md)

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
| [Package format](docs/catalog.md) | Inspect and verify file-backed packages, and render supported runtime bindings. The installed project catalog lives in Kubernetes. [Versioned JSON schema](schemas/agent-package-v1alpha1.json) |
| [Deployment](deploy/ai-factory) | Factory Blueprints and versioned Helm charts |

## License

HybridTeam is licensed under the [Apache License 2.0](LICENSE). Third-party software, model weights and organizational content retain their own terms.
