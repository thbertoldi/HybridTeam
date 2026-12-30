# Start a project task with Liz in Rancher

In Rancher Prime, open **Ask Liz**, select **HybridTeam** in the agent picker and describe a software engineering task. Try “I need a migration guide for users of our search API.” Liz opens a draft and can read the project elicitor's question. Answer in the chat. Review the wording Liz proposes to record. Cancel to restate a reply or confirm to save it. Follow the **Task Studio** link and sign in with the same Rancher identity to review the brief, inspect or adapt the proposed executor and start the run.

```mermaid
sequenceDiagram
    accTitle: Open a project task through Liz
    accDescr: Liz opens a task for the caller and relays the project question. The owner reviews the proposed reply, confirms the wording and opens the same task in Studio.
    actor Owner as Task owner
    participant Liz
    participant Bridge as MCP bridge
    participant Project as Project API
    participant Studio
    Owner->>Liz: Describe the task
    Liz->>Bridge: Open a draft as the owner
    Bridge->>Project: Create an EngineeringTask
    Project-->>Bridge: Task UID
    Bridge-->>Liz: Draft and Studio link
    Liz->>Bridge: Read the current draft
    Bridge->>Project: Check the observed revision
    Project-->>Bridge: Pending question
    Bridge-->>Liz: Question and ID
    Liz-->>Owner: Ask the project question
    Owner->>Liz: Supply the missing detail
    Liz->>Bridge: Preview the reply
    Liz-->>Owner: Show the proposed wording
    Owner->>Liz: Confirm this wording
    Liz->>Bridge: Submit the reviewed reply
    Bridge->>Project: Answer this question
    Owner->>Studio: Open the same task and review the brief
    Studio->>Project: Read as the owner
```

## Install for a project

Install Rancher AI and its official UI extension on the management cluster. The published chat panel requires Rancher Prime. The protocol and configuration references below target Rancher AI 1.1.1. Choose a model that emits native tool calls and can carry their results across turns. Assign Rancher's **Liz (Rancher AI Assistant) User** role to the intended users. Each also needs their usual HybridTeam task access in the target project. [SUSE installation guide](https://documentation.suse.com/cloudnative/rancher-ai/latest/en/quick-start.html) · [Liz access and MCP configuration](https://documentation.suse.com/cloudnative/rancher-ai/latest/en/how-tos/how-to-admin.html) · [Official UI extension](https://github.com/rancher/rancher-ai-ui/blob/rancher-ai-ui-1.1.1/pkg/rancher-ai-ui/index.ts)

In `cattle-ai-agent-system`, provide a Kubernetes TLS Secret named `hybridteam-liz-serving-tls` for the bridge service DNS name `hybridteam-liz.cattle-ai-agent-system.svc`. Put its issuing CA certificate in key `ca.crt` of a separate Secret named `hybridteam-liz-serving-ca` for Liz. If Rancher uses a private CA, supply that CA in `hybridteam-liz-rancher-ca`. Choose a Rancher HTTPS hostname covered by its certificate, the downstream cluster ID and namespace, and a Studio origin reachable in a developer's browser. Use loopback for a local workstation and HTTPS for a shared Studio.

```sh
helm upgrade --install hybridteam-liz charts/hybridteam-liz \
  --kube-context "$RANCHER_MANAGEMENT_CONTEXT" -n cattle-ai-agent-system \
  --set-string tls.secretName=hybridteam-liz-serving-tls \
  --set-string rancher.url="$RANCHER_URL" \
  --set-string rancher.caSecret=hybridteam-liz-rancher-ca \
  --set-string project.cluster="$HYBRIDTEAM_CLUSTER_ID" \
  --set-string project.namespace="$HYBRIDTEAM_NAMESPACE" \
  --set-string studio.origin="$HYBRIDTEAM_STUDIO_ORIGIN" --wait
kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" apply -f deploy/rancher-ai/hybridteam-intake.yaml
kubectl --context "$RANCHER_MANAGEMENT_CONTEXT" -n cattle-ai-agent-system \
  wait --for=jsonpath='{.status.phase}'=Ready aiagentconfig/hybridteam --timeout=120s
```

For a Rancher certificate issued by a public CA, omit `rancher.caSecret`. Keep the Liz agent deployment's `MCP_URL` and `RANCHER_API_TOKEN` environment variables unset. With `authenticationType: RANCHER`, Liz 1.1.1 sends the caller's Rancher session token to the registered MCP URL over TLS. Either override can change that routing or identity. [Upstream MCP client](https://github.com/rancher/rancher-ai-agent/blob/v1.1.1/app/services/agent/factory.py) · [Helm values](../../charts/hybridteam-liz/values.yaml)

### Workstation inference

The optional [workstation unit](../../lab/hw26-liz-inference.service) binds Ollama to the lab Docker bridge at `http://172.20.0.1:11436`. Verify the address and network access before using it. The unit serves one request at a time and downloads [Qwen3](https://ollama.com/library/qwen3:4b-instruct-2507-q4_K_M) into the user's runtime directory if missing. When installed in `~/.config/systemd/user/`, it starts and stops with `./lab/sandbox`. The project elicitor and executor have their [own model settings](../../docs/elicitation.md#choose-an-intake-model).

## What a successful handoff proves

| Operation | Expected result |
| --- | --- |
| Register the profile | Liz can discover the three task operations and their confirmation helper during startup without a session. Every call that reads or changes a task requires an authenticated project user. |
| Open a draft | `open_task_draft` creates a namespaced `EngineeringTask` owned by the caller. Retrying with the same request and key returns the existing task. |
| Read or answer | `get_task_draft` returns the owner's current question or brief. The profile asks Liz to display the proposed answer before recording it. Canceling leaves the question open. On confirmation, `answer_task_question` rechecks the task UID, resource version and question ID. A repeated identical reply has one stored answer. |
| Continue in Studio | The link opens the same Kubernetes UID, owner and conversation. The task owner reviews the proposed brief before planning or dispatch. |

The bridge uses the caller's permissions at the downstream API. The pod runs without a service account token, and its default network policy admits connections from Liz in the release namespace. An agent profile marked **Ready** establishes discovery. A recorded question and answer on the same task establish use. [Integration profile](hybridteam-intake.yaml) · [Bridge and chart](../../charts/hybridteam-liz) · [Regression tests](../../tests/test_liz_bridge.py)

For a protocol-level rehearsal, follow the released UI's confirmation message format. It sends the selected agent, `yes` or `no`, the `confirmation` tag and an empty context object. Rancher AI appends nonempty resource context to a prompt and resumes the pending write only on an exact `yes`. Check the downstream answer count after both choices. [UI confirmation handler](https://github.com/rancher/rancher-ai-ui/blob/rancher-ai-ui-1.1.1/pkg/rancher-ai-ui/composables/useChatMessageComposable.ts) · [Backend message handling](https://github.com/rancher/rancher-ai-agent/blob/v1.1.1/app/routers/websocket.py)
