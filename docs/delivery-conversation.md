# Discuss a delivery

Use **Result → Discuss delivery** to ask a follow-up while reading a document or proposed code change in the [local Codex pilot](studio-codex.md). For example, “The preferred configuration is unavailable. Which check shows that the next permitted configuration will be tried?” The guide can point to a test, explain a diagram or identify a gap. The owner still decides what the observations justify.

## Enable the guide

Set `HT_CODEX_CONVERSATION=1` in the pilot process environment before starting it. The operator needs a successful, verifiable delivery in the current scope. The guide remains available after evaluation. It is an optional local profile. Managed projects have their own runtime and permissions.

In **What is shared?**, follow **Agent in catalog** to inspect `codex-delivery-guide`, the skill `explain-delivery-evidence`, the requested model and effort, the CLI and the read permission. The model identifier records the operator's request. The guide has no shell, browsing or external tools. It cannot run a new check, record an assessment or propose a reusable lesson. A [second opinion](second-opinion.md) is a separate review of a code proposal.

## Ask and check

1. Choose a criterion or the whole delivery. Inspect **What is shared?** before sending. The focus steers the answer. Each send includes **all** listed sources and completed exchanges for this conversation.
2. Write a question or edit a suggestion. Only **Send question** or Ctrl/Command + Enter requests a potentially billable Codex call. The guide follows the question's language when clear.
3. Open a cited source. Compare the answer with the test result, changed file, diagram, passage or attachment. Studio checks that each citation exists and at least one cited source belongs to the selected criterion when specified. A valid citation alone cannot establish that the answer is right.
4. Ask about what remains unclear. A diagram describes a proposed flow. A passing check establishes only the cases it exercises. Look for missing conditions before choosing **Review delivery**.

**What is shared?** also shows reported usage per call. A dash means the provider omitted the value. Cached input is included in the input total.

## Data and recovery

The [source builder](../workspace/lab/conversation_context.py) supplies the summary, criteria, proposed changes or document, relevant checks and textual evidence. It describes diagrams in text. Attached images, external link targets, private assessment notes and independent opinions stay out of the prompt. Screening catches some private values and links. Inspect the preview and avoid entering sensitive information.

The [conversation service](../workspace/lab/pilot_conversation.py) stores submitted questions and results in the pilot's private SQLite database. Protect the database and its backups like the delivery. Disabling the feature removes access and retains the data. A different execution, evidence revision, source representation or guide profile starts a separate conversation. A human assessment alone preserves the discussion.

After a connection failure use **Check status** before sending again. The server reserves a request ID before calling the model, verifies the evidence again before saving and never automatically repeats an interrupted call. A failed call can still incur a charge. An unsent draft stays in memory while navigating sections of the same review. Reloading the page discards it.

The [API checks](../workspace/tests/test_pilot_conversation.py) and [browser checks](../workspace/lab/check-delivery-conversation.cjs) run offline in the [product build](supply-chain.md).
