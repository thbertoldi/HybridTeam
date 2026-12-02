# Local runtime lab

The two runtimes are installed on the workstation. They share the host Ollama model service through the private Docker bridge `hw26-agents`. Port forwards and the model relay belong to the local user. Rendering the same bundle for another cluster requires that cluster's bindings.

| Runtime | Open locally | Configuration to try |
| --- | --- | --- |
| OpenHands Agent Canvas 1.47.0 / Agent Server 1.65.0 | [Canvas](http://127.0.0.1:18080/canvas/) · [recorded file read](http://127.0.0.1:18080/canvas/conversations/f276c733-a0f2-4f61-b7c3-b6d8a8e55aa9) | Select `hybridteam-report` for file inspection. In a fresh browser, **Skip for now** exits the walkthrough and keeps the configured local profile. The wider `hybridteam-sandbox` profile also uses local inference. |
| kagent 1.0.1 | [Agent catalog](http://127.0.0.1:18081/agents) | Open `ci-summary-v0-1-0`. The Agent references a template generated from the package and the built-in `kagent-default` Harness. |

## Run it again

At the repository root, `./lab/sandbox status` reports the two containers, HTTP status, agent and worker readiness. `./lab/sandbox stop` stops the lab containers and port forwards. `./lab/sandbox start` starts them again and waits for the UIs and kagent API. A cold start takes a few minutes while Kubernetes renews workload certificates. The separate host Ollama service serves other work and is managed independently. After stopping both containers and starting them again, the original OpenHands conversation still displayed its tool result. The same kagent session completed a second A2A task against a different report.

**OpenHands.** Open the recorded conversation or use the fixture at `/projects/ci-inspection/report.txt`. Ask the agent to read it with the file editor and return the exact marker. The following command creates a fresh conversation, waits for it and verifies the matching action, tool result and final reply. The operator script reads the Canvas session key inside its container.

```sh
docker exec -i hw26-openhands python - < lab/check-openhands.py
```

**kagent.** Open a new session and supply a CI report as the task input. No tool is requested in this version of the portable agent. The wrapper supplies the dedicated kubeconfig and controller/gateway URL. Inspect the UI or use a fresh CLI process to reconnect to the session ID.

```sh
./lab/sandbox kagent agent get ci-summary-v0-1-0
session=$(./lab/sandbox kagent agent session create --agent ci-summary-v0-1-0 -o json | jq -r '.session.id')
./lab/sandbox kagent agent invoke --session "$session" \
  --task 'Summarize this report. check=chart-image-version result=failed marker=HW26-REPLAY'
./lab/sandbox kagent agent session get "$session"
```

The shared evaluation form applies to an agent revision on a task. Two completed lab runs illustrate what can be scored from evidence and which permissions still need testing. [Agent evaluation form](agent-evaluation.md)

## Runtime evaluation · 30 November 2026

| Question | OpenHands | kagent |
| --- | --- | --- |
| What ran? | The `hybridteam-report` profile read a synthetic file in the dedicated Docker workspace. OpenHands recorded `file_editor.view`, a successful observation with the same call ID and the correct marker in its final answer. A fresh conversation reproduced the read and marker. | `ci-summary@0.1.0` compiled into an AgentTemplate and Agent, reached Ready on a gVisor WorkerPool, created a session and completed an A2A task. It returned the check name, failed outcome and exact marker from the prompt. |
| What is useful for HybridTeam? | The event stream distinguishes tool availability, the agent's claim, a tool action and its result. Profiles can bind a particular model and tool set. | A package revision can be associated with a prepared runtime revision, session, A2A task and model usage. This run reported 1,183 input and 36 output tokens. |
| What got in the way? | Two native-tool trials produced an invented report or a JSON-shaped assistant message. Neither generated a file read. A narrower profile with the SDK text tool protocol and a longer model context succeeded. Several settings changed between trials, leaving the cause open. | Helm 4 failed while parsing the rendered controller. The installation completed using Helm 3. The egress compiler rejected a numeric model origin, and corporate DNS search suffixes interfered with image resolution in the runtime provisioner. See the local settings below. |
| What control was actually exercised? | Dedicated container, disposable project directory and an explicit file editor. That tool also supports edits. The single-container Canvas setup shares its process and state boundary across conversations. A successful view establishes one read. | The controller admitted the requested egress grants, prepared the sandbox and returned a result. The model read user-supplied text. A per-operation MCP denial, multi-user identity and project-level isolation still need their own tests. |
| Evidence | [Initial trials and independent replay](evidence/openhands.json) | [Resolved revision, reply and tokens](evidence/kagent.json) |

For the next trial, record the product and runtime versions, package digest, model, effective permissions, task and expected outcome. Record observed action IDs, artifacts, latency or token usage when available, and the reviewer’s assessment. Use the same inputs and budget for a performance comparison.

## Local setup details

On 2 December the kagent controller in `hw26-agents` repeatedly hit its
10-second connection deadline at `dns:///api.ate-system.svc:443`.
For this lab, set the kagent chart value
`config.substrate.apiEndpoint=passthrough:///api.ate-system.svc:443` when
reinstalling. With the same Service name, port and client TLS configuration,
a fresh controller became Ready and `./lab/sandbox kagent agent session list`
returned the existing session. The distributed Blueprint uses the chart default.

- **Kubernetes.** Dedicated kind 0.33.0 cluster `hw26-agents` using `kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5`. The kubeconfig and lab-specific binaries are held in `~/.local/share/hackweek-26-agents/`. Helm 3.22.1 installed kagent 1.0.1 and Substrate 1.0.0. The release includes development PostgreSQL, the UI and the default gVisor WorkerPool. [kagent installation](https://kagent.dev/docs/kagent/latest/setup/installation/)
- **OpenHands.** Container `hw26-openhands` runs `ghcr.io/openhands/agent-canvas:1.47.0` at digest `sha256:4c7c30abf4a3584665cdd6e5ddd4ceb10ec4604bcb81afc9c33da3df3f2132bb`. The named volume `hw26-openhands-state` stores local profiles and conversations. Only the dedicated `workspaces` directory is bind-mounted at `/projects`. The host Docker socket is absent. The Canvas frontend receives its session key through the upstream loopback-only Docker setup. Anonymous telemetry was disabled for this local installation. [Upstream Canvas installation](https://github.com/OpenHands/OpenHands/blob/v1.47.0/README.md)
- **Models.** Host Ollama serves `qwen2.5-coder:7b`. kagent uses its native Ollama provider with a 16,384-token context and temperature zero. For OpenHands a local alias, `hybridteam-coder:7b`, uses the same weights with a 24,576-token context and temperature zero. The `hybridteam-tools` LLM profile uses Ollama's OpenAI-compatible endpoint and `native_tool_calling=false`. kagent's installer and the OpenAI-compatible client accepted a local placeholder credential.
- **Network.** `hw26-ollama-bridge.service` listens on the private Docker gateway and relays only the lab subnet to host loopback. The `hybridteam-ollama` Service and EndpointSlice in namespace `kagent` give this endpoint a cluster DNS name. The ModelConfig uses `http://hybridteam-ollama.kagent.svc.cluster.local:11435`. On this workstation the Substrate `atelet` DaemonSet needs pod DNS option `ndots: "1"` to resolve the registry hostname first. Retain this override if replacing that release.
- **Access.** The user services `hw26-kagent-ui` and `hw26-kagent-api` forward to `127.0.0.1:18081` and `127.0.0.1:18083`. The local kagent development installation uses its default admin identity. The model gateway with budgets, corporate SSO, approval workflow and central audit storage are proposed in the [shared architecture](../docs/architecture.md).
