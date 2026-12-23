---
name: generate-evidence
description: Prepare evidence for a human review of an engineering delivery. Map the confirmed criteria to reproducible checks, inputs and gaps when the task calls for a verification plan or supporting artifacts.
---

# Generate delivery evidence

Deliver the requested work first. Respect strict output contracts. For each confirmed criterion, identify what the reviewer needs to see to accept it or request a correction. Use the supplied criterion IDs. When there are none, number the nonempty acceptance lines C1, C2 and so on.

Name the material, revision or example that supports the change. Distinguish inputs given to you, observations from an authorized operation and conclusions you inferred. A listed tool or an approved Case alone proves no operation. Avoid credentials, personal information and unrelated task history.

When the requested format permits, append a fenced `evidence-plan` block. Each row has a criterion ID, a kind and a short reproducible check with the expected behavior. Use one line per row, omit headers and avoid vertical bars inside cells.

```evidence-plan
C1 | screenshots | Compare the edited draft before and after a source update at the same viewport. The text should survive.
C2 | test | Submit an obsolete revision. Expect HTTP 409 and no new task.
```

Use `screenshots` for an interaction, `test` for an observable behavior, `measurement` for a baseline and candidate under equal conditions, or `flow` for boundaries and decisions. Select the smallest useful set. For a design you can also include a `flow` fence with steps separated by `->`.

Keep the plan separate from actual observations. Report failures and gaps, including which access or environment would be needed. Only use explicitly available, authorized tools. Never claim an unperformed test, invent captures or measurements, provision an environment from a proposal, accept a delivery or approve a Case.
