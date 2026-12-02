# Installing and using HybridTeam

The installable product is **HybridTeam**, a software factory for human–agent collaboration and reuse of organizational knowledge. SUSE AI Factory distributes its Blueprint. Rancher hosts the control panel. The target Kubernetes cluster owns its resources and executes its agents.

| Surface | Available in this checkout | Next acceptance check |
| --- | --- | --- |
| Install from SUSE AI Factory | A product Blueprint, pinned upstream charts and a chart for the HybridTeam catalog. A single-cluster pilot can serve the product charts from a ClusterIP Service. | Select HybridTeam in a running Factory and verify the resulting workload and its dependencies. [Blueprint](../deploy/ai-factory/README.md) |
| Catalog and permissions | A namespaced CatalogEntry API and reader, curator and reviewer roles. An entry records its category, version and reference. A reviewer can update the status for the reviewed generation. An edit advances the generation. An independent Kubernetes test exercises the three identities. | Bind actual team groups with namespace RoleBindings. Before using an approval to run anything, verify the entry generation, data policy and every requested operation. [Catalog chart](../charts/hybridteam-catalog) · [RBAC test](../tests/catalog-rbac.sh) |
| Rancher | A management-cluster extension registers **HybridTeam → Catalog** and **Agents** for the selected downstream cluster. It uses Rancher's own resource pages and the signed-in identity. The asset server runs without a service-account token. | Install the extension into Rancher with extension support enabled and exercise navigation with a real project user. [Extension chart](../charts/hybridteam-rancher) |
| Herdr | A terminal can already query the catalog via Kubernetes and, with a configured runtime, inspect kagent sessions. The lab wrapper points at a dedicated installation. | Connect Herdr as a user of the shared product API. Select a task, identify the active run and its current step, follow events across a reconnect, and answer the agent. An agent's Ready condition describes runtime availability. Run events establish which task is actually executing. |

For a management cluster with the Rancher extensions API enabled, install the control panel with the management context. Install the product workload through the target-cluster Blueprint. The two contexts can point to the same cluster in the single-cluster pilot.

```sh
helm --kube-context "$RANCHER_MANAGEMENT_CONTEXT" install hybridteam-rancher charts/hybridteam-rancher \
  --namespace cattle-ui-plugin-system
kubectl --context "$TARGET_CONTEXT" -n "$PROJECT_NAMESPACE" get catalogentries.hybridteam.local
```

In a Herdr terminal belonging to the current local project, the existing lab wrapper offers these read operations. A remote deployment needs the team's authenticated Kubernetes and runtime endpoints. The lab's development identity is suitable only for its synthetic workload.

```sh
./lab/sandbox kubectl -n hybridteam-system get catalogentries.hybridteam.local
./lab/sandbox kubectl -n kagent get agents.api.kagent.dev
./lab/sandbox kagent agent session list
```

The shared application API is planned to own the task, elicitation, effective plan, run events, decisions and case history. It must authorize operations for the receiving project even when a user reaches it from a different client.

## Governance starts with the elicitation agent

The project can select a reviewed revision of the planner through its catalog, just as it selects an executor. Its profile should identify the model and harness, which tasks it may read, which sources and cases it may consult, which operations it may call and its budget. At bootstrap an administrator selects the initial revision. For each subsequent task the platform records the effective revision and checks its grants before supplying context. If the planner suggests changing its own profile, the existing revision continues to govern it until an independently authorized identity approves and activates the change. No per-task human approval is implied by that separation.

The Kubernetes pilot tests a planner identity against its own entry. It may read the entry, while editing and approval are denied. A separate reviewer can record a decision for that generation. Binding that approved profile at session creation, enforcing tool and source grants on every call, and choosing a fallback on revocation are product implementation tasks. [Executable RBAC test](../tests/catalog-rbac.sh)

The product lives in a private Git repository. Teams can configure their source repositories and chart registry independently. The public OBS project publishes the upstream kagent controller for x86_64. [Public dependency build](https://build.opensuse.org/package/show/home:thbertoldi:HybridTeam/kagent-controller)
