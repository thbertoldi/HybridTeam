# Agent packages

Store each package at `catalog/<name>/<version>/package.yaml`. The [manifest schema](../schemas/agent-package-v1alpha1.json) defines the owner, stage, task types, agent definition and skills. Each asset has a SHA-256 digest.

The Python CLI requires PyYAML and jsonschema. Run it from the repository root.

```sh
uv run tools/catalog.py list
uv run tools/catalog.py verify
uv run tools/catalog.py render-kagent NAME@VERSION --namespace PROJECT --model-config MODEL --harness HARNESS
```

The renderer outputs an AgentTemplate and an Agent. Model credentials stay in the target cluster. A package's stage is metadata. Kubernetes roles govern the catalog entry and its approval.

## Install the catalog and upgrade its schema

Case review uses the stable Kubernetes admission policy API available from Kubernetes 1.30. Install the cluster-wide catalog once and bind its roles in each project namespace. On older Kubernetes versions the chart still installs the catalog and its namespace roles. Keep Case approval and reuse disabled there. [Kubernetes admission policies](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/)

The original CRD discarded `status.approvedBy`. Existing unsigned Case decisions retain their recorded generation and decision. A person with review permission must review the current revision before it can be reused. If a previous deployment accepted attributed Case decisions without this policy, clear the unverified `status.approvedBy` fields on those Cases before installing the binding.

```sh
helm upgrade --install hybridteam-catalog charts/hybridteam-catalog \
  --namespace hybridteam-system --create-namespace
```

For an existing release on Kubernetes 1.30 or newer, run the Helm upgrade before adding the reviewer field to the CRD. Wait for the policy controller to observe this revision and check that the binding enforces it. Helm installs files in `crds/` during initial installation and leaves schema upgrades to the operator. [Helm CRD management](https://helm.sh/docs/chart_best_practices/custom_resource_definitions/)

```sh
guard=case-reviews.hybridteam.local
generation=$(kubectl get validatingadmissionpolicy "$guard" -o jsonpath='{.metadata.generation}')
kubectl wait --for="jsonpath={.status.observedGeneration}=$generation" \
  --timeout=60s "validatingadmissionpolicy/$guard"
kubectl get validatingadmissionpolicybinding "$guard" -o json |
  jq -e --arg name "$guard" '.spec.policyName == $name and (.spec.validationActions | index("Deny") != null)'
kubectl apply -f charts/hybridteam-catalog/crds/catalogentries.yaml
```

## Approve a Case revision

Grant the reviewer ClusterRole with a RoleBinding in the project or tenant's namespace. Use the Kubernetes username from the downstream Rancher session. Bind the people who may approve Cases, including the activity owner when authorized.

```sh
kubectl -n "$project" create rolebinding case-approvers \
  --clusterrole=hybridteam-catalog-reviewer --user="$reviewer"
```

Reviewers write `status.decision`, `status.observedGeneration` and `status.approvedBy` through `catalogentries/status`. The admission policy checks the generation against the stored object and the reviewer against the authenticated Kubernetes request. Kubernetes system identities, including service accounts, cannot approve Cases. The status records the most recent decision. Other catalog categories keep their existing review behavior.

A client may reuse a Case from the selected namespace when the admission policy and its enforcing binding are active, the decision is `Approved`, the recorded generation equals `metadata.generation`, and the entry identifies its human reviewer. Each spec change increments the generation and requires a new review. Include the selected entry's `metadata.resourceVersion` in the status patch so that a concurrent update or replacement requires the reviewer to read the entry again.

On a test cluster, run `bash tests/catalog-rbac.sh CONTEXT` with kubectl, jq and administrator access. The test creates a temporary namespace, exercises namespace grants and admission using synthetic people and a service account, and removes its fixtures.
