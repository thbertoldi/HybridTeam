# Run additional delivery tests in a dedicated Kubernetes namespace

This optional destination runs an owner-authorized [additional test](../../docs/delivery-conversation.md) from the [Studio pilot](../../docs/studio-codex.md). Give each project a **new, empty namespace**. Keep Studio, application services, credentials and other projects outside it. The dispatcher can read every Pod log and delete any Job in this namespace.

## Check the cluster first

Use Linux nodes and a cluster with [ValidatingAdmissionPolicy v1](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/), [restricted Pod Security](https://kubernetes.io/docs/concepts/security/pod-security-standards/#restricted), Job cleanup, owner garbage collection and [delayed Pod replacement](https://kubernetes.io/docs/concepts/workloads/controllers/job/#delayed-creation-of-replacement-pods). Kubernetes 1.34 or newer provides stable support for the required Job field. Nodes must be able to run the [pinned Python image](admission.yaml). Verify that the runtime reports the pinned reference or its exact digest in `imageID`. A different platform manifest or image configuration digest prevents verification. The dispatcher never requests node access. Disable workload identity, sidecar and credential injection for this namespace.

Verify ingress and egress enforcement with the cluster's network plugin using synthetic workloads before allowing project data. [NetworkPolicy](https://kubernetes.io/docs/concepts/services-networking/network-policies/) rules are additive and traffic to the Pod's own node is an exception. Check node-local services, cloud metadata and other network controls separately. Use an isolated execution environment and a reviewed sandbox runtime for untrusted code. A namespace and a deny policy alone cannot provide that guarantee.

## Install as the cluster operator

Run from the repository root. Replace the example context. The two [admission policies and bindings](admission.yaml) are shared cluster resources. Install them once. Both bindings select only namespaces labeled `followup.hybridteam.local/enforce=v1`. Check the selection and existing resource ownership before installing or upgrading.

```sh
ctx=example-lab
kubectl --context "$ctx" get namespaces -l followup.hybridteam.local/enforce=v1
kubectl --context "$ctx" apply -f deploy/followup/admission.yaml
kubectl --context "$ctx" get validatingadmissionpolicies \
  cth-check-workloads.hybridteam.local cth-check-inputs.hybridteam.local \
  -o 'custom-columns=NAME:.metadata.name,GENERATION:.metadata.generation,OBSERVED:.status.observedGeneration,WARNINGS:.status.typeChecking.expressionWarnings'
kubectl --context "$ctx" get validatingadmissionpolicybindings \
  cth-check-workloads.hybridteam.local cth-check-inputs.hybridteam.local
```

Wait for matching generations and no warnings. For each project, change `metadata.name` in a copy of [namespace.yaml](namespace.yaml). For a specific RuntimeClass, add `followup.hybridteam.local/runtime` to its labels with the approved class name. With no such label, admission requires the cluster default. The commands below use the example namespace unchanged. Stop if creation fails, including when the name is already in use.

```sh
ns=$(kubectl --context "$ctx" create -f deploy/followup/namespace.yaml -o jsonpath='{.metadata.name}') &&
  kubectl --context "$ctx" --namespace "$ns" create -f deploy/followup/dispatcher.yaml &&
  kubectl --context "$ctx" --namespace "$ns" get networkpolicy cth-check-isolation \
    -o jsonpath='{.metadata.uid}{"\n"}'
```

Record the NetworkPolicy UID. Review the [local grants](dispatcher.yaml) and any other bindings for the dispatcher, the namespace's service accounts and authenticated users. Only the dispatcher needs these grants. It cannot read Secrets, request tokens, write policies, create Pods or grant permissions through this Role. Reserve changes to the namespace and its labels for the operator. Enforce separate quotas for aggregate usage if needed.

## Configure Studio

Keep the following JSON, the trusted API CA in PEM format and a short-lived dispatcher token in private files outside the checkout and the web build. Set `project` to the exact scope identity, choose a non-sensitive `target` for owner review, and substitute the server, paths, namespace and observed UID.

```json
{
  "project": "thbertoldi/HybridTeam",
  "target": "example-lab",
  "server": "https://api.example.invalid:6443",
  "namespace": "cth-check-example",
  "networkPolicyUID": "00000000-0000-0000-0000-000000000000",
  "caFile": "/private/project/api-ca.pem",
  "tokenFile": "/private/project/dispatcher.token",
  "allowedCheckDependencies": [],
  "deadlineSeconds": 120
}
```

List each additional check dependency that may leave the machine under `allowedCheckDependencies`, using its exact path in the pinned project, for example `"workspace/hybridteam_workspace/store.py"`. The default allows none. Listing a path does not add it to the delivery. It must already be a dependency in the verified code scope. This also applies when repeating an earlier local proposal. A missing grant blocks the preview and submission. The owner separately authorizes the complete payload.

Studio rechecks the destination file before each Job and before transferring inputs. Removing or changing the configuration blocks new dispatches during a session. Restart Studio to adopt a new destination. Already dispatched Jobs may still finish. For immediate revocation, withdraw the dispatcher's grant and inspect active Jobs.

If you labeled the namespace with a runtime, set `runtimeClassName` to the same value. The [adapter](../../workspace/lab/followup_cluster.py) reads the token file on each request. Have an authorized issuer rotate the token for `cth-check-dispatcher` in this namespace. For a short trial the issuer can use [kubectl create token](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_create/kubectl_create_token/) with output redirected to a new private file.

```sh
umask 077
kubectl --context "$ctx" --namespace "$ns" create token cth-check-dispatcher \
  --duration=30m > /private/project/dispatcher.token
export HT_CODEX_CONVERSATION=1 HT_CODEX_FOLLOWUP=1
export HT_CODEX_FOLLOWUP_KUBERNETES=/private/project/destination.json
```

Start Studio with these settings. Check the destination before authorizing execution. The [dispatcher](../../workspace/lab/followup_jobs.py) checks that the pinned NetworkPolicy is the only one and denies both traffic directions for all Pods. Server-side dry runs must reject a Job using the dispatcher identity and a mutable input Secret with the expected policy messages, then admit the proposed Job. This samples admission behavior. It cannot test network enforcement or exclude concurrent changes by an administrator.

## Data, trust and cleanup

Each version uses a distinct Job with a 1–600 second deadline, zero retries and a 300 second TTL after completion. Only the namespace's dispatcher may create Jobs. Admission also checks Pods created by `system:serviceaccount:kube-system:job-controller` or `system:kube-controller-manager`. It checks the image, Python flags, security settings, fixed resources and mounts. Studio controls the Python program and verifies the approved inputs. Protect its credentials accordingly.

The [payload](../../tools/followup_payload.py) includes the approved test and the version's files. The cluster receives them as immutable Opaque Secrets. Treat cluster operators, API audit sinks, nodes and backups as part of the data boundary. Configure [Secret encryption and access controls](https://kubernetes.io/docs/concepts/configuration/secret/#information-security-for-secrets). The Job owns the input Secrets and its token-free ServiceAccount. CEL checks owner fields and names within each request. It cannot independently resolve a reference against a live Job.

Studio records each Job name before dispatch, its UID when confirmed, and whether foreground deletion of the Job and removal of its Pods were confirmed. Secret and ServiceAccount cleanup relies on Kubernetes garbage collection. A lost response, interruption or failed collector can leave objects behind. An operator should check Jobs, Pods, ServiceAccounts and Secret names and ownership after an interrupted run. Avoid printing Secret contents. To retire a project, stop dispatch, revoke the RoleBinding, inspect remaining resources and remove the confirmed dedicated namespace. Keep the shared policies installed while any project uses them.

## Offline checks

With PyYAML, `python3 -B tests/test_followup_policy.py` checks the manifests, grants and binding scope. The full suite also evaluates CEL on the dispatcher's manifests and simulated Pod mutations using the optional `cel-python` interpreter. With dependencies cached, run it without network or cluster access.

```sh
KUBECONFIG=/dev/null uv run --project workspace --frozen --offline --isolated \
  --with cel-python==0.4.0 python -B tests/test_followup_policy.py -v
```

The offline interpreter does not model API defaulting, Kubernetes type checking, authorization or controller behavior.
