# Current capabilities and limits

Use this page to choose a workflow available in this checkout. The linked guides identify the required configuration, the record to inspect and how to reproduce the checks. [Product goals](roadmap.md) describe changes that still need validation.

## Choose a workflow

| Workflow | What runs | Where to check it |
| --- | --- | --- |
| [Local Studio](studio-codex.md) | A private operator can request a document from supplied material or propose changes to selected Python files from a pinned GitHub source. The operator confirms each model call. | [Document tests](../workspace/tests/test_direct_studio.py) and [dispatch tests](../workspace/tests/test_studio_dispatch.py) use fixtures. The operator's CLI session authorizes real calls. The requested model label cannot establish provider routing. |
| [Local batch](codex-work.md) | An operator plans up to two independent code proposals from a batch file. Each task covers one Python file and one criterion. Authorized calls can run concurrently. | Inspect the saved plan, patches and test receipts. Integration stays with the operator. The [batch tests](../tests/test_codex_work.py) exercise offline checks. |
| [Managed Studio and Rancher](product.md) | The project controller selects eligible components from the namespace and dispatches a confirmed plan through kagent and Substrate. The general engineering profile works from supplied material. | Compare the [confirmed task](../charts/hybridteam-catalog/crds/engineeringtasks.yaml), [catalog entries](../charts/hybridteam-catalog/crds/catalogentries.yaml) and [execution receipt](architecture.md). A returned patch gives the agent no repository write access. |
| [Packaged preview](studio-package.md) | The compiled UI and API can run offline with a matching interpreter. | Smoke mode checks anonymous access restrictions. Configured project access requires the [workspace configuration](../workspace/README.md). |

The [scoped code profile](../tools/codex_delivery.py) separates editable files from dependencies reserved for checks. Their contents stay out of the test designer's prompt. Sending them to a [Kubernetes destination](../deploy/followup/README.md) for an additional test requires an operator grant for those paths and a separate owner decision. The agent proposes a structured diagram for one criterion, explains the change and identifies limits for each criterion. A [local runner](../tools/codex_check.py) checks the original and candidate in isolated processes for criteria matched to configured tests. Review unmatched criteria independently. The diagram describes the agent's proposal. It cannot establish what executed. The single-file profile remains available.

## Follow a task

| Decision | Current behavior and verification |
| --- | --- |
| What work was requested? | [Imported activity](task-inputs-check.md) pins the local import revision. [Source adapters](../workspace/README.md#activity-and-attribution) have different scopes. Syncing an issue gives no executor access to its provider. [Liz](../deploy/rancher-ai/README.md) can hand off a draft for confirmation. |
| What did the owner confirm? | [Elicitation](elicitation.md) records the proposed checks and the owner's wording. A managed [delivery contract](task-contract.md) can describe several outputs in one execution. Inspect the [decision rights](task-governance.md) and [component analysis](composition.md) before dispatch. |
| What was permitted? | The [catalog](catalog.md) and project reviews determine eligibility. The owner can request a different profile or require a specific skill and inspect the revised plan. The managed CI reader can use a bound operation on one report. The [public OBS read](obs-studio.md) runs in Studio on a person's confirmation, under a separate [grant](operation-grants.md) and [handler](obs-mcp.md). [Engineering templates](engineering-skills.md) and [packaging checks](packaging-skill-review.md) grant no tool access. |
| What happened? | [Task history](task-history.md) joins the source, plan, inputs, execution and assessment. [Delivery review](delivery-evidence.md) distinguishes agent claims, observed checks, attachments and missing evidence. An optional [second opinion](second-opinion.md) on a local code proposal requires a separate call. Check that the owner assessed the evidence revision and that [captures remain available](artifact-storage.md). [Recovery](execution-recovery.md) explains how to handle uncertain effects. |
| What does the evidence establish? | In the local pilot the owner can [ask the delivery guide](delivery-conversation.md) about code or document evidence, inspect its sources and [request a test](delivery-conversation.md#request-an-additional-test). An owner-authorized test adds a separate observation to the review. The owner decides whether the delivery satisfies the criteria. |
| What can be reused? | [Search](project-retrieval.md) can surface related work. [Local memory](project-memory.md) supports selected reviewed references, optional [learning proposals](codex-learning.md) and [unsigned export](codex-lesson.md). A [managed Case draft](case-draft.md) needs human review of the stored generation. Its [check and component pins](case-reuse-check.md) can contribute independently. |

## Verify the limits

| Question | Reproducible check | What remains unknown |
| --- | --- | --- |
| Can I install a second project? | [Release and Blueprint isolation](release-isolation.md) compares rendered resource identities. | Overlapping identities block independent releases on a common target. A render cannot certify live permissions or recovery. |
| Can I collect independent observations? | A [browser lab](evidence-lab.md) or an operator-authorized [Evidence Runner](evidence-runner.md) exercises fixed Studio scenarios with synthetic data. The [temporary Job](temporary-environments.md) checks runtime restrictions and cleanup. | These checks cannot attest arbitrary project code, a production build or isolation from hostile workloads. |
| Does reuse improve delivery? | Compare [Case offers](intake-evaluation.md), [retrieval and patch checks](retrieval-trial.md) and [fixed executor configurations](profile-trial.md). | Finding, selecting and sending a reference are distinct observations. A benefit to quality or supervision remains unproven. |
| What did the run cost? | [Usage](usage.md) reports retained observations. The [delivery calculator](delivery-cost.md) can reconcile attempts and active review time when supplied. | An absent reading is unknown. There is no enforced project-wide spending cap or automatic invoice reconciliation. |
