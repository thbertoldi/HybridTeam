# HybridTeam intake for Liz

This optional chart runs a Streamable HTTP MCP server on the Rancher management cluster. Liz, the Rancher AI assistant, uses it to open a HybridTeam task for the signed-in Rancher user, read the elicitor's current question and submit the owner's answer. The owner confirms the brief, adapts the executor, runs the task and evaluates it in Task Studio. The bridge exposes no plan, run or evaluation tool. [Product context](../../docs/product.md#liz-for-intake-and-coding-agents-for-execution) · [Bridge](files/bridge.py) · [Tests](../../tests/test_liz_bridge.py)

## Tools

| Tool | What it does | Checks on each call |
| --- | --- | --- |
| `open_task_draft` | Creates an `EngineeringTask` with `action: elicit` from the user's request. The name is `studio-<UUIDv5(owner, draftKey)>`, the same form Studio uses, and the annotation `hybridteam.local/intake: liz` records its origin. A retry with the same `draftKey` and request returns the existing draft. | The caller's identity sets `spec.requestedBy`. The project admission policy requires that this matches the authenticated user. A reused key with a different request is refused. |
| `get_task_draft` | Returns the phase, the pending question and its ID, the brief captured so far, the `uid`, the `resourceVersion` and the Studio link `<studio.origin>/#/task/<name>`. | The task must belong to the caller. A task owned by someone else, one hidden by RBAC and a missing task all return the same message. |
| `answer_task_question` | Appends `{questionId, answer}` to `spec.answers` and requests elicitation again. | Owner, `uid`, `resourceVersion`, `Clarifying` phase and the pending question ID must match. The patch carries `uid` and `resourceVersion` preconditions. A replay of an answer already recorded for that question returns `alreadyRecorded: true` and appends nothing. A stale revision or a changed question is refused. |

The profile registers `answer_task_question` in Rancher AI's `humanValidationTools`. Liz invokes its read-only companion `answer_task_questionPlan` with the proposed arguments and displays the wording in its native confirmation prompt. Canceling discards the proposal. Confirmation runs the original tool against the current task revision. This matters because the model can rephrase or add details to a reply. An owner can read the proposed text before it becomes part of the engineering brief. [Profile](../../deploy/rancher-ai/hybridteam-intake.yaml) · [Liz confirmation middleware](https://github.com/rancher/rancher-ai-agent/blob/v1.1.1/app/services/agent/middleware/human_validation.py)

The three task operations return JSON text. Clients that negotiate protocol `2025-06-18` or later also receive `structuredContent` that matches the declared `outputSchema`. The companion returns the confirmation actions in Liz's text format. Task refusals are tool results with `isError: true`, so the model can tell the user what changed. An unknown tool is a JSON-RPC `-32602` error.

## Identity and transport

Configure the Liz agent with `authenticationType: RANCHER`. Liz 1.1.1 then sends the user's `R_SESS` session as the `R_token` header to the exact `mcpURL` ([source](https://github.com/rancher/rancher-ai-agent/blob/v1.1.1/app/services/agent/factory.py)). For each `tools/call`, the bridge sends that token as a bearer credential to the configured Rancher URL. It verifies the CA, runs a `SelfSubjectReview` on the configured downstream cluster and performs the task operation through `/k8s/clusters/<cluster>` as that user. A missing, malformed or rejected token returns HTTP 401 with JSON-RPC error `-32001`. Tools take no credential parameters, and their input schemas reject extra properties.

`initialize`, `ping`, `tools/list` and notifications are answered without a token, because Liz validates a new `AIAgentConfig` without a signed-in user. These methods return fixed schemas, never call Rancher and include no project or task data.

The server is stateless and issues no `Mcp-Session-Id`. It accepts one JSON-RPC message per `POST /mcp` and replies with `application/json`, or `202 Accepted` for a notification. `GET` and `DELETE` return 405. It negotiates protocol versions `2025-03-26`, `2025-06-18` and `2025-11-25`. It rejects any request that carries an `Origin` header, messages over 64 KiB and an unsupported `MCP-Protocol-Version`. Access logs record fixed labels for the HTTP verb, endpoint, recognized MCP method and tool, and the HTTP status.

Do not set `MCP_URL` or `RANCHER_API_TOKEN` on the Liz deployment. In 1.1.1 either variable replaces the per-agent URL or the user's token for every agent with Rancher authentication.

## Install

Install this chart in the Liz namespace on the management cluster and register the project profile. The pod uses the standard library of the pinned Python image used by `hybridteam-catalog` and mounts no service account token. [Installation commands and certificate setup](../../deploy/rancher-ai/README.md#install-for-a-project)

| Value | Meaning |
| --- | --- |
| `tls.secretName` | Required `kubernetes.io/tls` Secret with `tls.crt` and `tls.key`. The certificate needs the SAN `hybridteam-liz.cattle-ai-agent-system.svc`. |
| `rancher.url` | Trusted Rancher API, `https://rancher.cattle-system` by default. Must use HTTPS. |
| `rancher.caSecret`, `rancher.caKey` | Optional Secret and key (`ca.crt`) with the PEM CA for the Rancher certificate. Without it, only the image's public CA bundle is trusted. |
| `project.cluster`, `project.namespace` | The one downstream cluster ID and project namespace for all tasks. |
| `studio.origin` | Task Studio origin for handoff links. HTTPS, or HTTP on loopback, without a path. |
| `networkPolicy.clientPodLabels` | Pods allowed to connect, `app: rancher-ai-agent` by default. |

The Service `hybridteam-liz` listens on port 443 and forwards to container port 8443. Enroll the agent with `mcpURL: https://hybridteam-liz.cattle-ai-agent-system.svc/mcp` and a `caBundleRef` naming a Secret in `cattle-ai-agent-system` that holds the CA that issued the serving certificate. The lab profile is [hybridteam-intake.yaml](../../deploy/rancher-ai/hybridteam-intake.yaml).

## Tests

`python3 -X dev -W error::ResourceWarning -m unittest tests.test_liz_bridge` from the repository root covers negotiation, transport rejections, anonymous discovery against authenticated tool calls, ownership, stale revisions, changed questions, replays, concurrent submissions, TLS trust in both directions, socket cleanup and the rendered chart. The tests use an in-memory project API and throwaway certificates and make no model calls.
