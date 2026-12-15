# Local Kubernetes lab

`./lab/sandbox` uses the workstation's dedicated HybridTeam kubeconfig and service units.

```sh
./lab/sandbox start
./lab/sandbox status
./lab/sandbox kubectl -n hybridteam-demo get catalogentries.hybridteam.local
./lab/sandbox stop
```

On this workstation the controller uses `config.substrate.apiEndpoint=passthrough:///api.ate-system.svc:443`. The Service DNS name and TLS verification are retained.

## Liz task intake

Open the NovaDocs migration-note task in Studio with the local Rancher presenter account. Rancher AI 1.1.1 opened the draft from a chat request and relayed the project elicitor's question. The demo account canceled a proposal for a Java example, then accepted a reply asking for two curl examples, an unchanged v1 and the literal placeholder `<nextCursor>`. The project task contains the accepted wording. Its owner can review the brief before planning or running the executor. [Open the NovaDocs task](http://127.0.0.1:18471/#/task/studio-11b82694-bc17-54fc-b969-798bc4c3086c) · [Same task in Rancher](https://127.0.0.1:19443/dashboard/c/c-42dx9/hybridteam/tasks?task=studio-11b82694-bc17-54fc-b969-798bc4c3086c)

The workstation runs Rancher Community 2.14.2. The rehearsal used the installed Rancher AI backend with the project account and the released chat protocol. The official **Ask Liz** panel is available on Rancher Prime. [Prime walkthrough, deployment and handoff diagram](../deploy/rancher-ai/README.md) · [Official UI edition check](https://github.com/rancher/rancher-ai-ui/blob/rancher-ai-ui-1.1.1/pkg/rancher-ai-ui/index.ts)

## Standalone task studio

Open the workstation's Task studio in a separate tab and sign in with the local Rancher project account. **Task studio** and **Agent catalog** use the same downstream tasks and catalog entries as the extension. In **Activity**, open **Review the CI report before release → Draft task** to begin with the demonstration Git commit. The task owner clarifies the request, confirms the brief and inspects the agent before dispatch. [Open Task studio](http://127.0.0.1:18471/#/studio) · [Workspace setup and walkthrough](../workspace/README.md)

Open the completed Git task to see the conversation, four component revisions and `handoff-links / passed`. Choose **Open in Rancher**, select the single namespace `hybridteam-demo`, then choose **Open in Task Studio** to return to the same execution. **Automations** shows the completed timer run and the scheduled Git sync, both paused. [Completed task in Studio](http://127.0.0.1:18471/#/task/studio-565c8749-1d4e-4c6e-8541-c0b93bc718ba) · [Same task in Rancher](https://127.0.0.1:19443/dashboard/c/c-42dx9/hybridteam/tasks?task=studio-565c8749-1d4e-4c6e-8541-c0b93bc718ba) · [Automations](http://127.0.0.1:18471/#/automations)

## Task Studio and project administration

Open **Task Studio** on the workstation. Choose **Agent catalog → Skill → Review a code change** to read the actual instruction. With a curator account, **Register component** opens the registration form. A reviewer can inspect a pending generation and record a decision. **Project access** shows the rights of the current Rancher identity. **Connections** binds a reviewed activity integration to one of the project's configured sites. [Task Studio](http://127.0.0.1:18471/#/studio) · [Review skill](http://127.0.0.1:18471/#/catalog/review-change) · [Access](http://127.0.0.1:18471/#/permissions)

For an engineering task, describe the deliverable and provide its materials. Confirm the brief, inspect the proposed skills, change a profile or require another skill, then choose **Rebuild configuration**. **Run in Substrate** dispatches the confirmed revision. Open the returned artifact and execution receipt before recording an owner evaluation.

The pagination task shows a design decision made from the supplied API constraints. The owner added the test-design skill to the automatically selected design-comparison skill before running it. The documentation task used a different executor and the OpenAI-compatible API to return a guide for a supplied function. Both used the same local Qwen model and have separate Substrate receipts. [Pagination decision](http://127.0.0.1:18471/#/task/studio-db0227d1-e96e-4ec3-8600-a6aeea5cf525) · [Function guide](http://127.0.0.1:18471/#/task/studio-88d52175-3b14-4ed9-b704-72e4fa75c826)

To try the decision task from scratch, ask for a comparison of cursor and offset pagination for a read-only issue list. Give the elicitor the sort order `(createdAt, id)` descending, the possibility of inserts while scrolling, and an acceptance criterion covering duplicates and the next-page cursor. In **Require specific skills**, add **Design test cases** and inspect the revised proposal. To see a destination requirement, open the separate task requesting a new pull request in a private repository. The plan records the missing operation and permission before creating a session. [Blocked pull request](http://127.0.0.1:18471/#/task/studio-1cbe8fa3-7b82-4a40-9ffa-05656c33afa1)

Open the model or MCP gateway proposal and choose **Verify runtime binding** to compare its definition with the target. These generation-one proposals are available for an authorized catalog reviewer to inspect. A reviewer can record a decision on the exact generation. [Model proposal](http://127.0.0.1:18471/#/catalog/qwen-local-api-proposal) · [Gateway proposal](http://127.0.0.1:18471/#/catalog/project-mcp-gateway-proposal) · [Activity connections](http://127.0.0.1:18471/#/connections)

## Final Hack Week demonstration

Use one authenticated Rancher session. The lab uses a dedicated management Rancher and the downstream `hw26-agents` cluster. In Cluster Explorer select the single namespace `hybridteam-demo`. The sidebar contains **HybridTeam → Tasks, Agents, Catalog, Cases**. The task owner can submit and evaluate their own task. A presenter who can open SUSE AI Factory on the management cluster can show installation in the same session. [Factory installation](../deploy/ai-factory/README.md)

Run `./lab/sandbox links` on the lab workstation for direct links to the installed Blueprint catalog, workload, agents, component catalog and saved tasks. The command reads the task names from Kubernetes. In **Tasks**, open *Could you summarize the CI report for the documentation handoff?* for the attached report or *Can you check the CI run for our engineering handoff?* for the project read. Each task retains its conversation, confirmed brief, components, operations, checks and recorded evaluation.

To demonstrate free-form engineering intake, open **Task Studio** or **HybridTeam → Tasks** and look for *Please write a migration note for the Orbit CLI*. The **AwaitingConfirmation** task has an editable acceptance suggestion. The **Succeeded** task retains the presenter’s edited criterion and the returned before-and-after commands. [Task elicitation, model selection and trial](../docs/elicitation.md)

In the Docker-hosted management lab, Rancher itself needs DNS for the extension and chart repository Services. If the UIPlugin reports **Failed to cache plugin** after a restart, check name resolution for `hybridteam.cattle-ui-plugin-system.svc` and `hybridteam-charts.hybridteam-charts.svc` inside the management container. Restore the lab’s DNS mappings to the current Service addresses and wait for the UIPlugin to report `cached`.

1. **Install or inspect the Blueprint.** On the management cluster open **SUSE AI Factory → Blueprints**, select the HybridTeam catalog and inspect the installed version. The lab was upgraded from 0.3.5 to [0.3.6](../deploy/ai-factory/README.md) with its project values preserved. Rancher loaded extension 0.3.3. The project Blueprint targets a cluster with Substrate and kagent already running. In **Workloads**, open `hybridteam-project-c-42dx9` and select **Status**. Verify that the target `hw26-agents` shows **Running**. Enter Cluster Explorer on that target.
2. **Inspect the agents.** In **Agents**, open **Task elicitor**, **Attached CI report reader** and **CI report analyst**. The profile lists its versioned components and their selection conditions. Follow a model, skill or grant to its catalog record. The CI profiles show the running Agent and its referenced AgentTemplate, model, harness, external operations and readiness. **Catalog** supports search and filtering by category. The seeded project entries are labeled as demonstration data.
3. **Elicit a task.** Open **Tasks** and submit “Can you check the CI run for our engineering handoff?” Answer the elicitor with the project CI record `ci-run-4821`, read-only access, and the expected check name, observed outcome and evidence marker when requested. Review and edit the four fields in the resulting brief. The developer confirms the outcome, context, constraints and acceptance criteria before execution.
4. **Compare two configurations.** First select **Supplied report**, insert the synthetic report, leave the marker unchecked, and build the plan. The attached-report reader uses a model, harness, runtime and summarization skill. Switch to **Project record**, select `ci-run-4821`, request the marker, and rebuild. The CI analyst additionally needs the marker skill, project source, MCP tool and read grant. Open the links in **Agent composition** to inspect the exact selected revisions and reasons.
5. **Check the permission boundary.** With permission to curate this project, open the read grant in **Catalog**, disable it for project planning and attempt to run the previously prepared project task. Check that dispatch is blocked. Restore the grant and rebuild the plan. Kubernetes also evaluates the connector's effective access to the named destination under its own identity. Disabling a catalog entry changes planning eligibility. A project's Kubernetes RBAC independently determines access at the destination.
6. **Execute and evaluate.** Choose **Run on Substrate**. Follow the task and session IDs, compare the returned fields with the acceptance checks, and inspect the recorded call and receipt when a project tool was used. The attached example carries `docs-links / passed / DOCS-48`; the project demonstration record carries `chart-image-version / failed / HW26-CI-4821`. The person responsible for the activity can record **Accepted** or **Needs work** with a comment. Reload the task to inspect the saved verdict.

### Case review

In **Cases → All Cases**, inspect the procedure and run evidence of a candidate. **Available for reuse** shows signed, current approvals under the project's access rules. A project-authorized reviewer can approve the exact revision. Editing its specification requires another review. When organizational memory is enabled, a compatible approved Case with pinned components can guide the engineering proposal. The plan records which components came from the Case. The two delivered engineering tasks above started from the project catalog. The Jira Cloud reader has a local protocol rehearsal. Automatic post-run Case proposals are on the product roadmap. [Case admission and permissions](../docs/catalog.md#approve-a-case-revision) · [Product scope](../docs/product.md)

The earlier 30 November kagent run analyzed supplied text. The separate OpenHands trial exercised a workspace read. The December walkthrough above uses the Rancher task and its own Substrate receipt. [Earlier kagent run](https://github.com/thbertoldi/HybridTeam/blob/be6d4b0023e84a14a796474a25f8e091f2c81b0b/lab/evidence/kagent.json) · [Earlier OpenHands trial](https://github.com/thbertoldi/HybridTeam/blob/be6d4b0023e84a14a796474a25f8e091f2c81b0b/lab/evidence/openhands.json)

## Inspect execution and resource settings

Use the task name shown under **Task record** or printed by `./lab/sandbox links`. Set `task` to that name. These read-only queries show the run's actor and pool, actual calls, executor token counts and timestamps, plus the resource settings at each execution layer. [Diagram and recorded comparison](../docs/architecture.md#computational-resources)

```sh
./lab/sandbox kubectl -n hybridteam-demo get engineeringtask "$task" -o json |
  jq '{phase: .status.phase, agent: .status.plan.agent,
       components: (.status.plan.components | length), actor: .status.run.actor,
       pool: .status.run.workerPool, sandbox: .status.run.sandboxClass,
       toolCalls: (.status.run.toolCalls | length), executorUsage: .status.run.usage,
       started: .status.startedAt, finished: .status.finishedAt, checks: .status.run.checks}'

./lab/sandbox kubectl -n kagent get workerpool kagent-default -o json |
  jq '{replicas: .spec.replicas, ready: .status.readyReplicas, sandboxes: .spec.sandboxClasses}'
./lab/sandbox kubectl -n kagent get configmap kagent-controller -o json |
  python3 -c 'import json, sys, yaml; d = yaml.safe_load(json.load(sys.stdin)["data"]["controller.yaml"])["runtimeDefaults"]; print({k: d[k] for k in ("cpu", "memory")})'
./lab/sandbox kubectl -n kagent get deployment kagent-default -o json |
  jq '.spec.template.spec.containers[] | {name, resources}'
./lab/sandbox kubectl -n hybridteam-system get deployment hybridteam-catalog-workflow -o json |
  jq '.spec.template.spec.containers[] | {name, resources}'
```
