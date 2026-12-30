# Ask for a second opinion on a code delivery

A reviewer can help examine one acceptance criterion before you decide whether a proposed patch meets it. For example, if a check covers zero counts, ask “Could a missing sample be reported as zero?” The reviewer cites a changed line, explains an observation and a limitation, and suggests an additional test case. You decide which claims to verify and whether to accept the delivery.

## Enable the reviewer

Follow the [local Studio code pilot](studio-codex.md). Set `HT_CODEX_OPINION=1` when starting the pilot with the same private state and code scope as the delivery. The reviewer is off by default. The setting is independent of the patch author's run allowance, elicitation and project memory. A document-only profile has no code reviewer.

Only the signed-in local operator can use this action on a completed code delivery in the current scope. The agent, skill, model, CLI and read permission appear in the local catalog. The reviewer uses a fresh, ephemeral Codex session with the model and effort requested by the plan. The author and reviewer can share model biases. Studio cannot confirm provider routing.

## Review one criterion

1. Open the delivery, select an acceptance criterion and choose **Second opinion**. Opening the dialog checks the receipt locally. It makes no model call.
2. Expand **Data for this criterion**. Inspect the original files, patch and recorded check. A missing comparison means no linked check for this criterion. The absence of a failure does not establish coverage.
3. Optionally enter a question, such as “How would an empty input affect the result?” Leave it empty for a general review of this criterion. Keep private details out of the question and check the code for credentials.
4. Authorize one additional call using the local account and select **Ask for a second opinion**. Charges may apply. Closing the window does not cancel a running call. Reopen it and select **Check status** to retrieve the result.
5. Compare the cited line with the patch. Studio checks that the line appears in the changed file's diff. The interpretation and suggested test require human review. The reviewer has no tools to execute tests, edit files or submit a decision. Use the separate delivery review action to record your assessment.

## What crosses the boundary

| Supplied to Codex after confirmation | Kept out of the review prompt |
| --- | --- |
| Criterion ID and text, reply language and optional question | Remaining brief, source activity, prior conversations, previous reviews and owner assessment |
| Original contents and paths of the changed modules from the pinned commit and the verified patch | Unchanged modules, local check dependencies, working tree and test source |
| Linked test module name and recorded original and candidate results, or an explicit missing comparison | Raw logs, uploaded evidence, source credentials, author explanation and project memory |

Studio sends those fields with the review skill and response schema. Review the full material before sharing. A code comment or a criterion can itself contain sensitive information. The reviewer receives no account credentials as prompt data. Codex uses the operator's existing local CLI login.

## Receipts and cost

Studio verifies the operator, local scope, synchronized source revision, connection, code hashes, saved patch, execution and current evidence receipt. Changes can invalidate the preview. The check uses local records and does not refresh the upstream issue. A new attachment changes the receipt even though attachments stay out of the prompt. Only opinions for the current receipt and selected criterion appear.

Each distinct execution, evidence receipt, criterion and question has a separate record. The same question with surrounding whitespace removed returns its existing status. Concurrent confirmation, a lost response or restart cannot resubmit that request. A different question or criterion requires a separate confirmation. A failed call may still have been billed. The dialog reports available input, cached input and output token counts for each call separately. Cached tokens are included in input. Missing counts remain unknown. These counts do not establish the price charged.

The private SQLite database retains the review prompt including source text, the component snapshots and schema, the request state, verified answer and available usage. Keep the state directory private. A failed verification discards the answer and retains the claim against repeats. Reviews leave the delivery, attachments, owner decision, project memory and original executor usage unchanged.

This pilot supports a Codex reviewer only. It grants no other person access to the task and does not commission further tests.
