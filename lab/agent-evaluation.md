# Evaluate an agent on a task

Use one card per **agent revision × task fixture × run**. Save the task and expected outcome before starting. Record which inputs the agent receives and which facts it must obtain itself. Keep the check results independent of the agent's own description of its work.

| Field | What to enter |
| --- | --- |
| Run and configuration | Run ID, project, task or optional PR and head SHA, package digest, skills and knowledge revisions, model, harness, runtime and sandbox profile. |
| Expected outcome | List checkable conditions and the independent source of truth for each. For a review of a changed default, check the old value, new value and cited source location. For an author, also check that the proposed patch passes the designated test. |
| Effective permissions | Record the principal, allowed operations, scope, policy revision and any human approval. Exercise one allowed operation and one harmless forbidden operation against a disposable fixture. Record both decisions at the enforcing service. |
| Component use | For skills, distinguish loaded from invoked. For knowledge, record a returned source revision or passage. For tools, pair the call ID with its result or denial. Mark anything the runtime cannot report as unobserved. |
| Outcome and quality | Mark each expected condition pass, fail or unverified. Show verified passes out of all applicable conditions and list any unverified ones. Record permission findings separately. A successful answer can accompany a failed permission check. |
| Cost and human review | Record observed token usage, elapsed time and review or correction effort when measured. Record the reviewer's verdict (accept, request changes or reject), comments and evidence links. Leave pending reviews and missing measurements explicit. |

Compare configurations on the same task, inputs, expected checks, model revision and budget when testing a single difference. A PR reviewer and a patch author can share checks for identifying a mismatch while keeping distinct criteria for their different outputs.

## Two recorded examples

These cards apply the form retrospectively to the saved fixtures and events.

| Observation | CI report reader on kagent | Workspace report reader on OpenHands |
| --- | --- | --- |
| Configuration and input | `ci-summary@0.1.0` received a report in the task message. Its pinned `summarize-ci` skill was embedded. It declared zero external tools. | The recorded `text-tool-protocol-file` profile received a workspace path. It had the native `file_editor` tool. A portable package and separate skill revision were not recorded for this profile. |
| Independent checks | The reply matched the fixture's check name, failed outcome and marker (3/3). | The file tool result contained the fixture marker and the final reply reproduced it (2/2). The native action and observation share call ID `toolu_01`. |
| Runtime and permissions | Kubernetes with a Substrate gVisor worker. Project authorization and a denied operation were untested. | Dedicated Docker workspace. The recorded `view` operation established a file read. Write denial and Kubernetes execution were untested. |
| Usage and review | 1,219 tokens reported. Review effort and human verdict unrecorded. | Token usage, review effort and human verdict unrecorded. |

The denominators describe each fixture's checks. The trials used different inputs and runtime settings, so they answer different questions. [kagent run and revision](evidence/kagent.json) · [OpenHands events and replay](evidence/openhands.json)
