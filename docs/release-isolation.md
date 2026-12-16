# Can two projects own independent catalog releases?

**Blocked for chart 0.3.6 on a shared cluster.** Two workflow releases each render 85 objects. They would claim the same 13 objects in `kagent` and the same four cluster-wide review controls. Changing the release and project namespaces leaves those identities unchanged.

## Repeat the check offline

Run from the repository root with Python 3, PyYAML and Helm 3 or 4. Set `HELM` to select a local executable. Use a trusted chart directory or an extracted preview's chart archive.

```sh
python3 -B tools/check_release_scope.py
PYTHONPATH=tests python3 -B -m unittest -v test_release_scope
python3 -B tools/check_release_scope.py --json --require-disjoint
# To check the packaged chart
python3 -B tools/check_release_scope.py --chart ../hybridteam-preview/hybridteam-catalog-0.3.6.tgz --require-disjoint
```

The diagnostic command prints the collision list. The tests pin the known identities, so a green test run reproduces the finding. The **strict** commands exit **1** for a collision in either workflow mode, **0** for disjoint renders, and **2** if the check could not produce valid inventories.

The [checker](../tools/check_release_scope.py) runs local `helm template` with Kubernetes capabilities set to 1.30.0 and kubeconfig disabled. For each of `alpha` and `beta`, it uses `system-<release>` and `workflow.projectNamespace=project-<release>`. It compares API group, kind, effective namespace and name. Different served versions in one group refer to the same identity. Unknown scopes, empty inputs and duplicate identities within a release invalidate the comparison. The report contains counts and identities only. Helm's separate CRD installation, dependencies, effective permissions, references and live release metadata need separate qualification.

The [Factory isolation trial](blueprint-isolation-trial.md) also checks the fixed Blueprint release name and system namespace. Those coordinates increase the overlap to **33** on a common target, with the two CRDs counted separately.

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

## Recovery criteria before a shared pilot

These are acceptance conditions for a future isolated rehearsal. No install, upgrade or recovery is performed by the checker.

1. Require zero shared project-owned identities in both modes. Verify that runtime references, credentials and effective grants point to the intended project. Any shared admission controls need a single accountable owner and effective review checks in both projects. A separate platform release is one possible design.
2. With synthetic fixtures, capture the release versions, schema versions, policy and binding owners, UIDs, specs and enforcement, task and execution IDs, decisions tied to exact revisions, connections and paused schedules. Protect backups containing credentials. Record an unfinished task, an unevaluated delivery, an approved fixture and a pending revision separately.
3. Install, upgrade, roll back and remove project B on a qualified test target. After each step verify that A's resources, ownership and review enforcement survive unchanged. Check authorized access, cross-project denial, rejection after grant revocation and rejection of an unreviewed revision. Any loss of enforcement stops dispatch.
4. Exercise a separate restore with compatible schemas and application versions. Compare history, attribution, schedules and effective permissions with the baseline. Keep schedules paused and reconcile in-flight execution IDs before any retry. Never transfer an approval to a recreated identity or changed revision. Require fresh review when identity cannot be proven. An absent verdict must remain absent.

A successful comparison addresses resource identity only. Record the above lifecycle evidence before qualifying a shared release. [Packaging and release roadmap](roadmap.md#p1-give-a-second-team-an-installable-release)
