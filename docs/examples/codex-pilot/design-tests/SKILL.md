---
name: design-tests
description: Design a regression test for a draft or request based on mutable imported data. Use when a refresh can change content behind a stable ID and the contract distinguishes new work from an exact retry.
---

# Test the reviewed input

Identify three separate facts before writing the test. Which ID survives a refresh? Which fields capture what the user reviewed? Which key identifies a submission that already succeeded?

Use an in-process source and a project fixture that stores created objects. Capture the draft **before** changing the source. Preserve user edits and any revision returned at that time. Never rebuild a pending draft from the latest import to test staleness.

For a Studio task, exercise all three cases against the same creation endpoint.

| Case | Change one thing | Verify |
| --- | --- | --- |
| Normal | Resync identical content, then submit the reviewed draft | HTTP 201 with one stored task and the edited request |
| Boundary | Change only the imported body. Keep the ID and timestamp fixed. Submit the earlier draft with an unused key. | HTTP 409 for a source change and no additional task. Confirm the new revision explicitly and verify the key is still usable. |
| Counterexample | After the change, retry the exact successful request with its original key | Recover the original UID and content. Rejecting every retry would hide a different regression. |

Keep the test and fixture identical across revisions. Include a source revision only if the original import supplied one. A missing dependency, an unsupported field, a paused connection or a duplicate key can all produce misleading failures. Check the response **and** stored state. On the affected revision, prove a second UID holds the stale request.

Use only the supplied snapshots, synthetic data and permitted local test commands. Report the precise failing assertion, passing controls, revision IDs and remaining uncertainty. Mark unexecuted checks as proposed. A test run grants no permission to edit the product or publish a change.
