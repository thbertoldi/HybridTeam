# Check release isolation before installation

**Independent releases collide on a shared cluster.** The [catalog chart](../charts/hybridteam-catalog/Chart.yaml) defines the version under test. Two workflow releases each render 85 objects. They would claim the same 13 objects in `kagent` and the same four cluster-wide review controls. Changing the release and project namespaces leaves those identities unchanged.

## Repeat the check offline

Run from the repository root with Python 3, PyYAML and Helm 3 or 4. Set `HELM` to select a local executable. Use a trusted chart directory or an extracted preview's chart archive.

```sh
python3 -B tools/check_release_scope.py
PYTHONPATH=tests python3 -B -m unittest -v test_release_scope
python3 -B tests/test_blueprint_isolation.py -v
```

The diagnostic command prints the collision list. The tests pin the known identities, so a green test run reproduces the finding. The strict command exits **1** for a collision in either workflow mode, **0** for disjoint renders, and **2** for invalid inventories. For the packaged check, use a [preview](studio-package.md#build-from-a-checkout) with one catalog archive.

```sh
python3 -B tools/check_release_scope.py --json --require-disjoint
python3 -B tools/check_release_scope.py --chart ../hybridteam-preview/hybridteam-catalog-*.tgz --require-disjoint
```

The [checker](../tools/check_release_scope.py) runs local `helm template` with Kubernetes capabilities set to 1.30.0 and kubeconfig disabled. For each of `alpha` and `beta`, it uses `system-<release>` and `workflow.projectNamespace=project-<release>`. It compares API group, kind, effective namespace and name. Different served versions in one group refer to the same identity. Unknown scopes, empty inputs and duplicate identities within a release invalidate the comparison. The report contains counts and identities only. Helm's separate CRD installation, dependencies, effective permissions, references and live release metadata need separate qualification.

The [Factory check](../tests/test_blueprint_isolation.py) follows the [project workload](../deploy/ai-factory/aiworkloads/hybridteam-project.yaml) to its pinned Blueprint and chart. It renders two projects with release `hybridteam-catalog` in `hybridteam-system`. On a common target, **33 identities overlap** across the two renders. Five belong to the system namespace, 15 to `kagent` and 13 are cluster-wide. The two CRDs are counted separately. These coordinates also select the same Helm release.

Separate cluster names can resolve to a single target. Verify the underlying cluster identities. Renaming colliding objects alone can leave stale references to another project's Agent, MCP server or Secret. Check the [Factory prerequisites](../deploy/ai-factory/README.md), dependencies, credentials and destinations on each target.

## Shared objects by scope

| Scope | API group | Kind | Count | Names |
| --- | --- | --- | ---: | --- |
| Cluster | admissionregistration.k8s.io | ValidatingAdmissionPolicy | 2 | `case-reviews.hybridteam.local`, `component-reviews.hybridteam.local` |
| Cluster | admissionregistration.k8s.io | ValidatingAdmissionPolicyBinding | 2 | `case-reviews.hybridteam.local`, `component-reviews.hybridteam.local` |
| kagent | api.kagent.dev | Agent | 4 | `hybridteam-ci-reader`, `hybridteam-ci-supplied`, `hybridteam-engineering`, `hybridteam-engineering-compatible` |
| kagent | api.kagent.dev | AgentTemplate | 4 | `hybridteam-ci-reader`, `hybridteam-ci-supplied`, `hybridteam-engineering`, `hybridteam-engineering-compatible` |
| kagent | api.kagent.dev | ModelConfig | 3 | `hybridteam-ci-ollama`, `hybridteam-engineering-ollama`, `hybridteam-engineering-compatible` |
| kagent | api.kagent.dev | RemoteMCPServer | 1 | `hybridteam-ci-report` |
| kagent | core | Secret | 1 | `hybridteam-ci-access` |

**Negative control.** Restrict both enabled renders to their project namespaces. Each contains 52 objects. Fifty pairs share a group, kind and name. The namespaces differ, so there are zero shared identities. The tests also add one common cluster object to otherwise independent inventories and require the strict check to fail.

**Partial control.** Setting `workflow.enabled=false` leaves ten objects per release. All four admission objects still collide. Removing review enforcement to clear the count would invalidate the next checks.

## Access and recovery checks

[Managed Studio](../workspace/README.md) uses Rancher local accounts and the downstream proxy. The [direct-access comparison](../workspace/tests/test_standalone_trial.py) uses pre-issued credentials and simulated projects. Its identity, denial and revocation assertions cover a test transport only. It provides no independent login, live admission, delegated schedule credentials or direct Kubernetes deployment mode.

```sh
(cd workspace && KUBECONFIG=/dev/null .venv/bin/python -B -m unittest discover -s tests -p test_standalone_trial.py)
```

For an isolated [upgrade and rollback](execution-recovery.md#rehearse-an-upgrade-and-rollback), compare resource owners, review enforcement, task UIDs, execution IDs and decision revisions. Verify another project is unaffected. Keep schedules paused during recovery. Reconcile in-flight effects and check that restored records still identify the authorized owner and approved revision. A Helm rollback alone cannot recover deleted project data.
