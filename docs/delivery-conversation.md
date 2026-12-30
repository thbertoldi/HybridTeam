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

## Request an additional test

Start the local pilot on Linux with both `HT_CODEX_CONVERSATION=1` and `HT_CODEX_FOLLOWUP=1`. The separate [test designer](../workspace/lab/pilot_followup.py) appears in the catalog as `codex-test-designer` with skill `design-delivery-test`, a model, CLI and read permission. It can propose a Python test for the owner to inspect. The owner authorizes execution separately for a specific destination. The designer has no execution tools.

1. Before assessing the delivery, select **Request a test** on a completed answer. Choose the acceptance criterion. For example, ask to check the order of attempts when only the second option is authorized. Checking only the selected option could miss a skipped first attempt.
2. Check **What goes to the specialist?**. The preview contains the chosen exchange, the guide's sources, the names of the available modules and, for code, the screened originals of changed modules. The selected criterion and optional scenario go with these inputs. The specialist receives only the names of check dependencies. Sending those files to an execution environment requires a separate decision. **Generate proposal** authorizes one potentially billable call. An abstention leaves the reason available for review.
3. Read the expected behavior, limits and **Test code**. Check that the assertions exercise the requested behavior. Inspect simulations and the inputs they replace. Closing the proposal leaves it unexecuted. Reopen it from **Additional tests**. To check a different scenario, make another request from the answer.
4. Check **Test environment**, the destination and the complete file list. **Authorize and run** executes the saved proposal once. It makes no additional model call. Compare the pass counts and expand **Scenario results** to inspect each outcome, including errors and skips. Reopen the result from the answer, **Result** or the criterion's evidence in **History**.
5. Ask the guide what the comparison establishes. **What is shared?** now includes each completed check from this conversation for the current evidence revision. It includes the proposed expectation, limitations and observed outcomes, excluding the test code. A citation opens the corresponding result. If you request another test, the designer receives only the additional checks cited in the selected answer alongside the original delivery sources.

### Choose where the test runs

* **Local** is the default. The [runner](../tools/codex_followup.py) requires Bubblewrap and `/usr/bin/python3`. It reconstructs the pinned inputs and runs the same unittest module against the original code and the proposal in separate networkless processes with read-only files and resource limits.
* **Kubernetes** requires the [project operator to configure the destination](../deploy/followup/README.md). Each version gets its own Job and temporary identity. The cluster receives the test and the complete contents of the listed files, including any separately authorized check dependencies. Review the namespace and payload before confirming. If the destination or policy cannot be verified, the run stops. Studio never switches to a local run automatically.

A document test imports the delivered text as data and runs once. It can check properties of the text. Verifying external claims requires independent sources. Test code and the module under test share an interpreter, so the owner should inspect what the proposed test actually asserts.

Open a saved proposal or a previous result and choose **Test on Kubernetes** to preview a new execution of the same test. This also works for earlier local proposals if the verified delivery, designer, criterion and files still match. Confirm the new destination explicitly. Studio records a separate attempt linked to the proposal, keeps the old result and makes no model call. The cluster consumes compute resources. Expand **Jobs and execution details** for timing, image, identity and cleanup status. After an interruption an unconfirmed Job may need an operator check. A partial run never contributes a verified comparison.

### Interpret the observations

| Observation | What to check before deciding |
| --- | --- |
| Original failed and delivery passed | Confirm the scenario reproduces the problem and that the assertion checks the intended change. |
| Both passed | The behavior held in both versions. Look for a check that distinguishes them if a change is expected. |
| Delivery failed | Compare the expectation with the criterion. Check for a regression or a mistaken test. |
| Error, skipped or interrupted | Inspect the inputs and proposal. A missing observation cannot establish success or failure of the delivery. |

Each request preserves its question, answer, criterion, proposal, usage and observations in the private pilot database. A [separate record](../workspace/lab/followup_review.py) binds the assessment to the set of requests visible for that evidence revision. The original receipt stays intact. While a request is in progress the decision must wait. A concurrent change requires selecting the verdict again. A new attachment separates earlier test summaries from the current decision. Completed assessments close test creation and execution. Disabling the feature preserves access to the existing observations for the owner.

Check status after an interruption. The server does not automatically regenerate or rerun a test. The [decision checks](../workspace/tests/test_followup_decision.py), [service checks](../workspace/tests/test_pilot_followup.py) [isolated runner checks](../tests/test_codex_followup.py) and [Kubernetes authorization checks](../workspace/tests/test_pilot_kubernetes.py) cover these boundaries.

## Data and recovery

The [source builder](../workspace/lab/conversation_context.py) supplies the summary, criteria, proposed changes or document, relevant checks and textual evidence. It describes diagrams in text. Attached images, external link targets, private assessment notes and independent opinions stay out of the prompt. Screening catches some private values and links. Inspect the preview and avoid entering sensitive information.

The [conversation service](../workspace/lab/pilot_conversation.py) stores submitted questions and results in the pilot's private SQLite database. Protect the database and its backups like the delivery. Disabling the feature removes access and retains the data. A different execution, evidence revision, source representation or guide profile starts a separate conversation. A human assessment alone preserves the discussion.

After a connection failure use **Check status** before sending again. The server reserves a request ID before calling the model, verifies the evidence again before saving and never automatically repeats an interrupted call. A failed call can still incur a charge. An unsent draft stays in memory while navigating sections of the same review. Reloading the page discards it.

The [API checks](../workspace/tests/test_pilot_conversation.py) and [browser checks](../workspace/lab/check-delivery-conversation.cjs) run offline in the [product build](supply-chain.md).
