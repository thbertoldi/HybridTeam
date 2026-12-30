# Local Kubernetes lab

Use this guide for an existing dedicated lab with Rancher, a downstream kind cluster and the [project workflow](../deploy/ai-factory/README.md). For local tasks without a cluster, use the [Codex pilot](../docs/studio-codex.md) or [isolated review fixture](../docs/delivery-evidence.md#run-an-isolated-example).

## Inspect the lab

[The sandbox helper](sandbox) uses a dedicated kubeconfig, the `hw26-agents-control-plane` container and workstation user services. Its `start` and `stop` commands affect those services and the entire lab cluster. It does not provision a new environment.

```sh
./lab/sandbox status
./lab/sandbox kubectl -n hybridteam-demo get catalogentries.hybridteam.local
./lab/sandbox links
```

If the Factory receipt is unavailable, set `RANCHER_CLUSTER_ID` to the target ID in Cluster Explorer. Use `RANCHER_URL` and `HYBRIDTEAM_NAMESPACE` for nondefault links. The command lists tasks from the selected project. Choose a single namespace in Rancher before opening **HybridTeam → Tasks**. [Connect Studio](../workspace/README.md#connect-the-rancher-extension) to inspect the same task from both clients.

In a containerized management lab, check that Rancher can resolve `hybridteam.cattle-ui-plugin-system.svc` and `hybridteam-charts.hybridteam-charts.svc` if the UIPlugin reports **Failed to cache plugin**. Check the actual Service names and addresses before restoring any lab DNS mappings. Wait for the UIPlugin to report `cached`.

## Compare two CI report sources

Use an isolated project with the [CI fixture](../charts/hybridteam-catalog/files/runtime-ci-lab.yaml) and [project components](../charts/hybridteam-catalog/templates/project-components.yaml). The following exercise creates a task. Dispatch uses the project's model and runtime.

1. In **HybridTeam → Tasks**, ask for the check name and outcome of a CI run. Answer the elicitor's questions. Choose the CI report workflow and check the outcome, context, constraints and acceptance criteria.
2. Choose **Supplied report** and **Insert synthetic CI report**. Leave the marker unchecked and build the plan. Inspect the attached-report reader and its selected components.
3. Change the source to **Project record**, enter `ci-run-4821`, request the exact evidence marker and choose **Rebuild plan**. Inspect the additional skill, source, MCP operation and destination grant. Check that the brief still describes the intended source.
4. If authorized, choose **Run on Substrate**. Compare the result with the selected source. The [supplied report](../charts/hybridteam-rancher/files/tasks.js) has `docs-links / passed / DOCS-48`. The project fixture has `chart-image-version / failed / HW26-CI-4821`. A failed CI check can be reported accurately.
5. For a project read, locate the observed operation and matching destination receipt. Review missing or contradictory evidence before choosing **Accepted** or **Needs work**. To compare actual executions, create a separate task for the other source.

For a general engineering delivery, follow the [managed project walkthrough](../docs/product.md). An eligible accepted run can supply a [Case draft](../docs/case-draft.md). The project reviews that generation separately. The CI report exercise does not qualify for this draft.

## Inspect execution and resource settings

Set `task` to the Kubernetes task name in the selected project. These read-only queries use the default lab namespaces and resource names. Compare the recorded calls, actor, worker pool, token counts and timestamps with the [controller and runtime settings](../docs/architecture.md#computational-resources). Resource limits alone cannot establish actual consumption.

```sh
./lab/sandbox kubectl -n hybridteam-demo get engineeringtask "$task" -o json |
  jq '{phase: .status.phase, execution: .status.executionId,
       session: .status.run.sessionId, runtimeTask: .status.run.taskId,
       agent: .status.plan.agent,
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
