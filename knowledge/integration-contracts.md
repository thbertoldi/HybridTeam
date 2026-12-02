# Integration contracts

| Interface | Property to check |
| --- | --- |
| Agent Skills | Resolve the exact skill revision. Availability, loading a skill and applying its procedure are distinct claims. |
| MCP | Bind each tool or resource to a project identity. Check an allowed operation and a denied one at the service. |
| A2A and ACP | A2A exposes an agent's capabilities, tasks and artifacts. ACP connects interactive clients to sessions and permission requests. |
| OSC 7501 | Read the terminal's current state while the process is alive. A process exit and its exit code are separate observations. |
| ATIF | Match a tool call to the observation in its trajectory. A match identifies the returned evidence. The task acceptance check determines whether the result is correct. |
| CloudEvents | Repeated delivery of the same source and event ID must resolve to the same work item. |
| OCI and ASP | Resolve images by digest. ASP describes the sandbox connection. The provider enforces isolation. |
| OTLP and W3C Trace Context | A propagated trace ID correlates operations across client, connector and sandbox. |
| PROV-O | An activity can relate a configuration to its source and derived revision. |

[Specifications and versioned references](agent-sharing-protocols.txt)
