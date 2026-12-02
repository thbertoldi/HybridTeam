# Sharing an agent configuration

An agent configuration binds model requirements, a harness, instructions, skills, knowledge sources and tool contracts to a task. The harness controls execution. A skill describes a procedure. A knowledge source supplies material the agent may consult. A tool performs an operation. The project that owns the resource authorizes its use. [Open Agent Specification](https://oracle.github.io/agent-spec/26.3.1/agentspec/index.html) · [Agent Skills](https://agentskills.io/specification)

## What transfers between projects

| Component | Portable content | Receiving project binding |
| --- | --- | --- |
| Agent | Purpose, instructions, supported tasks and owner | Approved revision and project scope |
| Skill and knowledge | Procedure or source reference at an exact revision | Access to the referenced material |
| Model and harness | Model slot, required capabilities and runtime image digest | Model endpoint, credentials, sandbox and resource limits |
| Tool | Operation name, input, output and completion semantics | Implementing service, authorized operations and destinations |
| Reusable case | Task context, configuration, accepted result and limits of applicability | Project access and any adaptations for the new task |

Open Agent Spec can import a definition with an external model reference through a component registry. Rebinding that reference preserves the portable definition. An executor must supply the tool implementations. For an asynchronous operation, it must also understand how to resume from a receipt and retrieve the final result. [Disaggregated configuration](https://oracle.github.io/agent-spec/26.3.1/howtoguides/howto_disaggregated_config.html)

## Checking suitability

Compare the requested outcome and acceptance criteria with the case. Check the receiving project's repository, knowledge revisions, tool contracts, model, budget and grants. Compare alternatives using the quality of the accepted output and the effort required to configure, run, review and correct it. A curated case can hold an accepted artifact independently of a session transcript. [Project brief](https://hackweek.opensuse.org/26/projects/sharing-and-reusing-specialized-ai-agents-across-suse)
