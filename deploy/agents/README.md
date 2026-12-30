# Run a Studio delivery in a project Kubernetes namespace

The [Codex pilot](../../docs/studio-codex.md) can run the agent for a document or a scoped Python change in a Kubernetes [Job](https://kubernetes.io/docs/concepts/workloads/controllers/job/). The operator selects the destination before planning. The owner checks the destination, inputs, agent and tools in Studio before dispatch.

| Work | Where it runs | What the reviewer gets |
| --- | --- | --- |
| Rebuild the approved prompt, request the model and produce the proposed artifact | One agent Job | Plan, model request, skills, reference, result and limitations |
| Check Python code | Separate Jobs for the original and candidate | Observed assertions by criterion and the candidate's configured suite |
| Authenticate to the provider, verify inputs and compare the returned artifact with the provider response | Studio host and its signed-in CLI | Recorded usage when available and a verified delivery or a failure |
| Assess or propose reuse | Studio | Independent human decisions |

A document has no code tool. A code task with an unsuitable baseline can stop before the model call. Further discussion and [additional tests](../../docs/delivery-conversation.md) have their own permissions and destinations. Managed Studio keeps its existing controller.

## Prepare the destination

1. Check the [cluster requirements](../followup/README.md#check-the-cluster-first), including actual network enforcement and the runtime image. Use trusted inputs on a dedicated target. Review sandbox isolation separately before accepting untrusted code.
2. Follow the [cluster-wide admission steps](../followup/README.md#install-as-the-cluster-operator) through verification of the two policies and bindings. Use the current [admission policy](../followup/admission.yaml). Only the cluster operator should control the selected namespace labels.
3. Reserve a fresh namespace per project exclusively for this agent and its checks. The dispatcher can open a [port forward](https://kubernetes.io/docs/reference/kubectl/generated/kubectl_port-forward/) to any Pod there. Review all [RBAC grants](https://kubernetes.io/docs/concepts/security/rbac-good-practices/) and keep application services, external credentials and other workloads out. Change the name in a copy of [namespace.yaml](namespace.yaml) as needed. The example uses the cluster default runtime. To require a RuntimeClass, add the approved name as the label `followup.hybridteam.local/runtime` and set the same `runtimeClassName` in the destination file.

Run from the source root with the operator's explicit context. Stop on any failure.

```sh
set -eu
ctx=example-lab
ns=$(kubectl --context "$ctx" create -f deploy/agents/namespace.yaml -o jsonpath='{.metadata.name}')
kubectl --context "$ctx" -n "$ns" create -f deploy/followup/dispatcher.yaml
kubectl --context "$ctx" -n "$ns" create -f deploy/agents/channel.yaml
kubectl --context "$ctx" -n "$ns" get networkpolicy cth-check-isolation -o jsonpath='{.metadata.uid}{"\n"}'
```

Keep the [extra channel grant](channel.yaml) in this namespace alone. Apply resource quotas appropriate for concurrent work. Code requires room for the agent and one check Pod together. Each Pod requests 100 millicores and 128 MiB of memory, with limits of one CPU and 512 MiB. Scratch space uses up to 64 MiB of memory.

## Connect the pilot

Use the [private destination file format](../followup/README.md#configure-studio) with the new namespace, NetworkPolicy UID, API server, CA and a rotating short-lived token for its own `cth-check-dispatcher`. Set `allowedCheckDependencies` to the exact approved paths of any extra check inputs. Review cluster access to task materials, source files, tests and dependencies separately from access by the model. Install a compatible kubectl in `/usr/local/bin`, `/usr/bin` or `/bin` on the Studio host.

```sh
export HT_CODEX_AGENT_KUBERNETES=/private/project/agent-destination.json
```

Start the [pilot](../../docs/studio-codex.md) with the appropriate document or code allowance. Leave `HT_CODEX_FOLLOWUP_KUBERNETES` unset unless additional tests also have a destination. Use separate files and namespaces when both are enabled. The dispatcher uses a private temporary kubeconfig with the specified CA and token file. The agent listens on Pod loopback. The host forwards a random loopback port and both peers authenticate with per-run TLS credentials. The host brokers the specific model request and check inputs by digest and in order. Pods receive no Studio token, provider login, repository token or Kubernetes API token.

The agent deadline allows the model timeout, one `deadlineSeconds` interval for each of the two code checks and 60 seconds for coordination. For a 1,800-second model timeout and 120-second checks this is 2,100 seconds. A document allows 360 seconds. The example namespace permits 2,400 seconds via `followup.hybridteam.local/maximum-seconds`. Namespaces without this label retain the 600-second policy ceiling. Align the label with the approved plan. Before claiming a run, the dispatcher checks for kubectl, verifies both channel grants with [SelfSubjectAccessReview](https://kubernetes.io/docs/reference/access-authn-authz/authorization/) and tests admission with server-side dry runs. A changed plan, missing permission or failed cluster check cannot silently switch the run to local execution.

## Inspect and recover

Open the task's Kubernetes execution view. Check the planned runtime, tool and recorded Job outcomes, then compare the evidence in **Result**. [Usage](../../docs/usage.md) separates cumulative Job time from elapsed time. Private identifiers stay in the technical receipt.

The dispatcher creates a Job first so its UID can own the temporary ServiceAccount and inputs. The Job controller may report a transient `FailedCreate` for a missing account until provisioning finishes. Confirm `SuccessfulCreate` and a single matching Pod. If the warning persists, inspect account creation and admission decisions before attempting another run.

The dispatcher deletes each Job with a UID precondition and checks Job and Pod disappearance. The cluster garbage collector removes the owned ServiceAccount and input Secrets. Finished Jobs also request a 300-second cleanup TTL. Input Secrets include the worker bundle and ephemeral server identity or check inputs. Encrypt Secrets at rest, restrict node and API access, and account for logs, backups and snapshots in retention policy. The review receipt and artifact remain in private Studio storage.

After interruption, inspect the recorded IDs against the dedicated namespace and check any missing cleanup confirmations. Check provider activity before authorizing new work. Studio preserves the claim across restart and never automatically retries a provider request. This mode still depends on one host for the CLI, state and live channel. It does not provide distributed recovery or a shared budget.
