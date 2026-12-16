# Can the current Blueprint serve two isolated targets?

**Offline result for catalog 0.3.6.** One option for a future rehearsal is one HybridTeam installation per independently verified target cluster. Separate clusters can keep the chart objects distinct without changing the chart. On a common target the two renders share **33 identities** and name the same Helm release. The shared-cluster installation remains blocked.

## Reproduce locally

Use Python 3, PyYAML and local Helm from the repository root. Set `HELM` to select a local executable. The first command runs the trial with exactly two renders. The other commands reproduce the [existing scope checks](release-isolation.md) separately.

```sh
export KUBECONFIG=/dev/null TMPDIR=/tmp
python3 -B tests/test_blueprint_isolation.py -v
PYTHONPATH=tests python3 -B -m unittest -v test_release_scope
python3 -B tools/check_release_scope.py --require-disjoint
```

Both test suites should pass. The strict checker should exit **1** for known overlap. Exit 2 means the comparison failed.

## What the two renders measure

The [trial](../tests/test_blueprint_isolation.py) follows the [project AIWorkload](../deploy/ai-factory/aiworkloads/hybridteam-project.yaml) through its versioned [Blueprint](../deploy/ai-factory/blueprints/hybridteam-0.3.6.yaml) and checks the ClusterRepo name and [local chart](../charts/hybridteam-catalog/Chart.yaml) pin. Both renders use release `hybridteam-catalog` in `hybridteam-system`, with the workflow and organizational memory enabled. As in the [Factory render check](../deploy/ai-factory/tests/validate.py), Helm uses Kubernetes 1.37.0 capabilities and includes CRDs. No repository or cluster is contacted.

- **A** uses the checked-in `local` selector, `hybridteam-demo` project and default model routes.
- **B** uses an in-memory `trial-downstream` selector and `workflow.projectNamespace=trial-beta`. It exercises real chart values `workflow.ollamaURL` and `workflow.compatibleAPIBase` against a synthetic model Service name in that project. The controller URL and compatible ModelConfig change. The chart supplies neither upstream model Service.

The trial passes template metadata to [`inventory` and `compare`](../tools/check_release_scope.py). Each render has 85 template objects. Two cluster-wide CRDs, `catalogentries.hybridteam.local` and `engineeringtasks.hybridteam.local`, are checked separately and excluded from the counts below.

| Comparison on a common target | Shared identities | Reason |
| --- | ---: | --- |
| Project namespaces only | 0 | All 52 pairs have matching names and distinct namespaces. |
| `hybridteam-system` | 5 | Controller Deployment, ServiceAccount, two ConfigMaps and runtime CatalogEntry |
| `kagent` | 15 | 12 runtime custom resources, one Secret, one Role and one RoleBinding |
| Cluster-wide templates | 13 | Four policies, four bindings, four ClusterRoles and one ClusterRoleBinding |
| Full template inventories | **33** | The same release name and namespace also select a single Helm release on that target. |

The standalone checker varies release names and system namespaces as well as projects. That removes 16 of these overlaps, leaving **17** with the workflow enabled and **4** with it disabled. The Factory component keeps its release coordinates fixed. Counts describe matching identities, without predicting how Fleet or Helm handles a second request.

## What can still go wrong

**Target names can mislead.** The trial models the mapping from `spec.targetClusters` to cluster identities and compares objects only within a common cluster. The distinct-cluster case has zero overlaps by construction. Two aliases for one cluster, or a target list including the other workload's cluster, bring back all 33 overlaps. Empty or unresolved selections fail the trial. A real rehearsal needs independent evidence for target identity and distinct workload identities on the management side.

**A clean name comparison can hide a stale reference.** Renaming only B's 33 overlapping keys in memory produces zero collisions. B's `ci-summarizer` still names `kagent/hybridteam-ci-reader`, which exists only in A's inventory under that name. The unmodified renders trace this Agent through its template to the same `RemoteMCPServer/hybridteam-ci-report` and Secret reference. The server URL must select a different project connector Service in each render. No names or references were patched in the product.

**Dependencies remain per target.** Both renders still refer to `kagent/default-model-config`, the `kagent-default` harness and the corresponding Substrate worker pool. Confirm the [Factory prerequisites](../deploy/ai-factory/README.md), schema compatibility, repository access, model destinations and ownership of any shared services before a rehearsal. The trial establishes no runtime connectivity, permission, data isolation, upgrade, rollback or removal guarantees.
