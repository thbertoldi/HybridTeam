# Task elicitation

A developer can start with a request in their own words. If the task lacks a goal, source material or operating constraint, the elicitor asks for it. When the available information supports a draft, the developer can review the outcome, context and constraints alongside an editable acceptance check in Task Studio or **HybridTeam → Tasks** in Rancher.

In the Orbit CLI demonstration, the owner supplied a flag rename, its JSON argument and permission to use the task text. The elicitor suggested checking that the note names both flags and the argument. The owner could ask for an example of each invocation before confirming. The initial suggestion stays in the task record. Confirming saves the owner’s wording and builds the plan. **Run in Substrate** starts execution as a separate action.

## Inspect who clarified the task

The managed controller resolves the enabled project profile named `task-elicitor`. Its declared components and version pins must match its model, harness and skill. It checks the role, category, capability, project, revision and tool policy before contacting the model. This harness accepts no external tools. The task records the agent, resolved component identities and model digest. Open the configuration in the conversation to compare the recorded versions to the current catalog.

The [local Studio pilot](studio-codex.md) supports an optional operator-scoped Codex elicitor. Set `HT_CODEX_ELICITATION=1` on the pilot process. **Consult the elicitor** confirms one potentially billable call. Each turn sends the conversation, reply, delivery mode and any explicitly selected reviewed reference. A turn may ask another question or propose an editable brief. The owner can continue manually instead. A turn cannot run the task, approve a reference or issue a tool grant. The optional reference applies to one turn. Choose any execution reference separately when confirming the brief.

The pilot rechecks the current task, session, scope, model configuration, CLI and selected reference before a call. A revision admits at most one attempt. A late response cannot replace a newer brief. On failure the user can continue manually. **Request** preserves the elicitation record with a completed delivery, and **Usage** separates recorded elicitation turns from execution. The operator-selected model is the requested model. The pilot does not attest which model actually served it.

## Read a related issue

For a task started from the pinned GitHub connection, the pilot catalog adds the `read-linked-issue` Tool and `allow-linked-issue-title` Permission. In the request or an answer, mention a standalone issue number such as `#42`. Studio can supply its synchronized title on a confirmed turn. The lookup uses only the same enabled connection. It ignores other repositories, pull requests, links, model suggestions, the origin itself and direct document tasks. It never follows URLs or passes issue bodies or credentials to the model. A missing reference adds no context.

The source shown in the conversation records what Studio supplied, including the activity and revision. The link opens the current imported item. A title is neither proof that the agent used it nor a claim about the live tracker. Studio checks the snapshot again before applying the result. The CLI cannot call the tracker. This read permission cannot post a comment or modify anything on the tracker. A write would need its own authorization. The managed controller does not consume these local records.

## Offer an acceptance check from a reviewed Case

In a project with organizational memory enabled, the controller can offer one additional check when the draft brief is ready. The ordinary brief still works if memory is disabled, the admission guard is unavailable or the controller cannot identify one applicable approved revision. The intake model receives no Case narrative or evidence. A project reviewer controls the proposed question, reason and check.

1. In an isolated project, inspect the [two synthetic Case proposals](examples/intake-cases.yaml). They carry no approval. Install them in that project's namespace with `kubectl -n "$project" apply -f docs/examples/intake-cases.yaml`. A person authorized to [review that revision](catalog.md#approve-a-case-revision) can inspect the settings under **HybridTeam → Cases** in Rancher.
2. Try “Validate a Python retry count. The value comes from a configuration file. Return only a function.” The [count-reader example](usage.md#what-hybridteam-helped-build) proposes checking zero and Boolean inputs. A request about fractional timeouts should receive no such suggestion.
3. Try “Write a migration guide. The command rename changes fetch to pull. Return plain text.” The second example proposes showing the old and new command with the same argument.
4. In **Task Studio** or **HybridTeam → Tasks**, inspect the source and revision. **Add check** opens an editable extra line. **Dismiss** leaves existing criteria alone. **Undo** resets the choice. Confirming the brief saves the chosen text. Dispatch remains a separate action.

The first comma-separated required phrase must occur in the outcome. All required terms must occur in the outcome or context. Exclusions veto a match. Starting in 0.3.6 a reviewer can restrict the action with `intakeActionPhrases` and veto phrases in the outcome with `intakeOutcomeExclusions`. Supporting material alone cannot establish an action. A negated action can veto it. Changing any setting requires review of the new Case revision. The matcher can still miss paraphrases or misread tentative wording.

![Synthetic Studio example with an editable check from a reviewed Case](images/studio-case-check.png)

`status.caseSuggestion` identifies the offer and the exact reviewed revision. An explicit choice goes into `spec.caseDecision`. At planning time the controller checks applicability again and records whether it attributed use in `status.caseDecision.used`. The confirmed text belongs to the task owner even when the original Case is no longer eligible. [Configuration reuse](catalog.md#compose-an-executor-from-a-prior-case) separately requires compatible component pins. These examples contain none.

When the developer edits the additional check, the two clients preserve that block separately as `spec.caseDecision.editedCheck`. To credit an edit, the controller requires the exact block at the end of the confirmed criterion, the original check at the start of the block and a still-eligible source. A paraphrase or a legacy edit without a separate block stays in the brief without credit. The [offline comparison](intake-evaluation.md) measures text retention. Assess the delivery itself to determine whether the change helped.

## Choose an intake model

The operator can give the elicitor its own Ollama model while retaining the executor’s model and the planner’s existing classification endpoint. Set these chart values for the project, including through the Factory workload’s component values. Substitute the endpoint and the full manifest digest that your project authorizes.

```yaml
workflow:
  elicitationModel:
    url: https://ollama.example.internal
    model: project-intake:approved
    digest: "<64 lowercase hexadecimal characters from /api/tags>"
```

The chart adds a pinned Model entry and links it to the project’s elicitation profile. At intake the controller checks the enabled project catalog, the profile’s component versions and the model digest served by the endpoint before sending task text. The default uses the existing project Ollama binding. The lab’s separate intake endpoint uses a model served on the local machine. A corporate deployment must provision appropriate endpoint access, transport and data handling.

An intake turn cites passages from the owner’s conversation. Explicitly labeled owner criteria take precedence. When only acceptance is missing and the initial response omits a suggestion, the elicitor requests one focused follow-up from the same model. The owner can also enter a criterion directly. Inspect `status.acceptanceProposal`, `status.elicitor` and the confirmed `spec.brief.acceptance` to distinguish the suggestion, the serving revision and the wording used to build the plan.

## Four synthetic requests

Each model received the same four English requests through the actual elicitor, with the same prompt, schema and decoding settings. The checks look for the two renamed flags in the proposed CLI check, the local Helm catalog facts in the guide check, preservation of an explicit owner criterion, and a clarification question for an underspecified release request. The requests, manifest digests and returned text are available for inspection. [Trial inputs and outputs](examples/elicitation-trial.json)

| Ollama model | CLI migration | Offline guide | Explicit criterion | Vague request |
| --- | --- | --- | --- | --- |
| Qwen2.5-Coder 7B Instruct | Asked for supplied information | Asked for the guide | Preserved | Asked |
| Qwen3 4B Instruct 2507 | Named both flags and JSON | Included Helm and offline rendering | Preserved | Asked |
| IBM Granite 3.3 8B Instruct | Asked for more context | Checked only the text format | Preserved | Asked |

The Hack Week lab uses Qwen3 4B Instruct for intake. It met all four mechanical checks. On the offline example, its wording shifted from *review the guide* toward *deliver the guide*. The developer can correct that change in scope. A SUSE pilot should evaluate suggestions in the team’s languages and task mix, with internally cleared models, before selecting a default.
