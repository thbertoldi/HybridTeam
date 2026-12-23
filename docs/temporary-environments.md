# Run a temporary Kubernetes smoke test

For Studio screenshots and API observations, use the [Evidence Runner](evidence-runner.md) with temporary Kubernetes Jobs or the [local evidence lab](evidence-lab.md) with dedicated and reusable browser sessions. The standalone smoke command below remains limited to Python checks.

The pilot checks whether the dedicated local kind cluster can run a restricted Python Job and remove its fresh namespace. It records the current checkout's Git commit for traceability. The Job runs only the fixed runtime checks. It never mounts the checkout or executes application code.

## Preview the plan

Run from the repository root with Python 3.10 or newer and Git. Supply a task ID and a non-personal team ID. Use up to 63 lowercase letters, digits and internal hyphens. The owner field records attribution. It grants no permissions.

```sh
python3 tools/ephemeral.py --task trial-42 --owner example-team
```

The default and `--dry-run` emit one JSON plan without invoking kubectl. Inspect the context, namespace labels, annotations, expected checks and complete Job spec. Each invocation generates a fresh random `ht-trial-…` name and a five-minute expiry. A preview reserves nothing.

## Opt in on the local test cluster

Only use this in the dedicated, single-writer lab. The operator needs kubectl and the configured kind identity with permission to discover resources, read the node, create and inspect the trial namespace and Job, list namespaced resources there and delete the trial namespace. The pilot does not provision access.

```sh
python3 tools/ephemeral.py --task trial-42 --owner example-team --run
```

The first JSON line describes this run before provisioning. Keep it and the final receipt together with the task. The tool uses only `~/.local/share/hackweek-26-agents/kubeconfig`. It checks the current context, cluster and identity against `kind-hw26-agents`, requires a certificate-verified HTTPS endpoint at `127.0.0.1` and pins both the server and context for subsequent requests. It rejects proxy or executable authentication configuration and stops if the file changes. It requires one ready node named `hw26-agents-control-plane` with the exact [pinned Python image](../tools/ephemeral_smoke.py) already cached. The Job cannot pull an image.

The [lifecycle](../tools/ephemeral.py) creates a new namespace with restricted Pod Security enforcement and one Job. The [workload](../tools/ephemeral_smoke.py) checks UID and GID 65532, a read-only root and absence of a mounted service account token. It drops all capabilities, disables privilege escalation and uses the runtime's default seccomp profile. See the [restricted Pod Security Standard](https://kubernetes.io/docs/concepts/security/pod-security-standards/#restricted).

The single container requests 25m CPU, 16 MiB memory and 8 MiB ephemeral storage. Its limits are 100m CPU, 48 MiB memory and 16 MiB ephemeral storage. The Job and Pod each have a 30-second active deadline. The Job allows no retries and has a 120-second TTL after completion. See [Job termination and cleanup](https://kubernetes.io/docs/concepts/workloads/controllers/job/#pod-backoff-failure-policy). These bounds apply to the workload. The pilot does not measure actual CPU or memory use or establish a namespace-wide quota.

## Read the receipt

| Field | What to verify |
| --- | --- |
| `setup` | Target, node, cached image digest, namespace UID and Job UID |
| `test` | Successful Job condition, Pod UID, observed image ID, exit code, checks and timestamps |
| `cleanup` | `absent`, the namespace delete preconditions and the time a new API read confirmed absence |

An executed trial exits with 0 only after the checks pass and cleanup is confirmed. Exit 1 means setup or testing failed. Exit 130 indicates cancellation. An unconfirmed cleanup takes precedence and exits with 2. Argument errors also use 2 before any trial begins.

The [cluster adapter](../tools/ephemeral_kube.py) never adopts an existing namespace. Before deletion the lifecycle checks the recorded namespace UID, trial labels, task, owner, revision, expiry and the Job and Pod ownership chain. It refuses unexpected objects, allowing Kubernetes lifecycle events, the default service account and root CA ConfigMap created for the new namespace. It sends a single [conditional namespace delete](https://kubernetes.io/docs/reference/kubernetes-api/definitions/preconditions-v1-meta/) with the creation UID and freshly read resource version. A conflict never triggers a delete by name alone.

## Review interrupted cleanup

Keep the plan and any final receipt. A lost delete response leaves cleanup `unconfirmed` even if deletion took effect. If the process exits during cleanup, the plan may be the only record. It has the name and trial metadata but lacks the creation UID.

Have the lab operator make an independent, read-only check of the exact name on the original target. Record the observation separately and leave the original receipt unchanged.

| Observation | Operator action |
| --- | --- |
| A complete read confirms absence | Record when absence was observed. No further deletion is needed. |
| The original UID remains, even if terminating | Review ownership, annotations, remaining resources and finalization. Do not retry deletion automatically. |
| A different UID has the same name | Leave the replacement untouched, even if every trial label matches. |
| A namespace remains without a trusted creation UID, or the read fails or is incomplete | Keep cleanup unresolved for human review. Never infer ownership from the current UID, prefix or labels. |

A retry uses a fresh name. The pilot never removes finalizers or sweeps old namespaces.

## Limits and regression tests

SIGINT and SIGTERM request cancellation after the current bounded operation. Cleanup runs on ordinary failure and cancellation. A process kill, lost create response, API outage or ownership change can leave a namespace for inspection. Expiry is recorded and checked by the running process. There is no persistent lease controller, restart recovery or automatic namespace reaper.

The inventory check and namespace deletion are separate requests. The namespace resource version cannot protect against another writer creating a child concurrently. Reserve the trial namespace exclusively for this process. The fixed Job makes no network requests. There is no network policy or guarantee of isolation against hostile workloads. The pilot offers no custom workload, remote target, cloud provisioning or task approval.

Run the checks without a cluster. The [lifecycle tests](../tests/test_ephemeral.py) inject a timeout or simulated process exit during deletion and use a fresh fake client for the follow-up read. They exercise the inspection procedure in memory. Durable recovery would require a persisted creation record and an independent cleanup controller.

```sh
python3 -m unittest discover -s tests -p 'test_ephemeral*.py'
```
