# Trace a delivery in Studio

Start with the question you need to answer.

- **What supports this criterion?** On a completed local pilot task, choose **Trace this criterion** beside the result. In a managed project, open the task, choose **Task history** and select **Evidence**. Pick another criterion to compare the supporting material without leaving the step.
- **What happened to an imported issue?** Open **Activity → With tasks** and follow **History** on the task. A reference to a run in an issue body has a different meaning. **Linked to a run** searches those references.
- **Why should I trust a proposed lesson?** In local **Curation**, choose **Trace evidence** on a delivery or a saved revision with a source. Review the task before deciding whether the lesson applies elsewhere.

**Link to this step** selects an address you can copy. It preserves the task, step and selected criterion. The address opens the current view for an authorized reader. It contains no access grant, frozen copy of an attachment or guarantee that the evidence is unchanged.

## Follow the work

For a verified delivery with several criteria, **Evidence** shows one shortcut per criterion. A discrepancy points to a reported difference between expected and observed values or an unexpected lab result. Follow the comparison button to inspect that observation, even if someone attached another result later. **Links only** and **No attachment or passage** describe the material linked to that criterion. The whole delivery may still contain relevant work. None of these labels decides acceptance.

| Step | What to check |
| --- | --- |
| Source | Compare the intake title with the request. Open the provider page or the current Studio import. A warning identifies an import that changed after intake. A direct request begins in Studio. |
| Task definition | Check the requested outcome and the criterion. Where available, compare the original proposal, conversation, elicitor composition and synchronized issue titles submitted at each turn. |
| Agent and inputs | Examine the planned versions, prior Case or reviewed reference, and the inputs the receipt can corroborate. Catalog links open the current entry. Managed plans can include [tool access](task-governance.md), the MCP server and destination permissions. |
| Execution | Check the recorded model, time, tool calls and runtime observations. A requested model identifies a setting. The provider's internal routing may be unknown. The managed MCP panel distinguishes planned access from a confirmed read. |
| Evidence | Inspect a criterion's [attachments](delivery-evidence.md), linked passage or local regression check. A whole-task result remains labeled as such. Open a capture pair to compare it at actual size. |
| Owner review | Check whether the assessment covers the current evidence. A previous comment can remain useful when the evidence revision has changed. The delivery decision and publication for reuse are separate actions. |

For example, a change request can start from a GitHub issue, use a particular Git commit for the original file and result in a different commit. The **Source** step takes you to the issue. **Original file** uses the Git revision supplied to the executor. An owner can [attach a commit link](delivery-evidence.md#link-an-external-result) to identify where the result landed. Confirm that last association yourself.

## What the links establish

Studio records the origin of a newly created import-based task in the project database. The record includes the resource UID, connection scope, activity identity, revision, title, source timestamp and a validated link when available. It omits the body. A retried creation cannot replace or backfill this record. Keep this database with its project.

For a task with activity access, Studio compares the recorded revision with the latest synchronization. A missing or paused connection limits the current view. A matching historical local plan can supply a link without an old title. A task with only legacy annotations can declare an association but cannot establish an observed intake. Studio labels these limitations. The managed task creation and origin snapshot are separate writes. If the second fails, the task still exists and Studio cannot certify that observation.

Provider links require a recognized HTTPS page for the configured GitHub, GitLab, Jira, Gitea or Forgejo item. A current provider page can change. Studio does not embed provider credentials or fetch the page during review. The browser uses your own provider access. Local Git sources can have no web URL.

Original file links require a GitHub or GitLab origin, matching project and imported revision, a recorded execution and an exact match between the plan and the file path, base commit and content digest in the receipt. Studio omits the link when it cannot resolve this match. These links do not indicate that a proposed change has been merged or deployed.

Pilot attachments are stored separately from the original execution. A new attachment changes the evidence revision the owner must assess. Raw attachments are excluded from the [learning turn](codex-learning.md). An [exported Case draft](codex-lesson.md) includes the reviewed evidence digest and excludes private attachments.
