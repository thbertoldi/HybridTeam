# Export a lesson from the local Codex pilot

The [local Studio pilot](../workspace/lab/codex_pilot.py) can turn a reviewed proposal into a disabled, unsigned Case. The temporary `operator` account speaks only for this local exercise. A project owner and a catalog reviewer make their own decisions.

1. Enable lesson export with `--lessons` before confirming the plan. The setting is off by default and does not authorize a model call. Plans made with memory disabled stay ineligible.
2. Inspect the successful delivery, including the selected source revision, proposed diff, original assertion failure and passing candidate check. Only an **accepted** evaluation by the local operator on that exact evidence permits a draft.
3. In **Curation → Deliveries**, open the accepted task and choose **Share a lesson → Prepare a Case draft**. Supply a new name, version and three short public statements covering the lesson, applicability and a counterexample. Opt in for this draft and select **Preview Case**.
4. Inspect the JSON before choosing **Download draft**. Each public statement can contain up to 240 characters on one line. Keep private details out of these fields.

The [exporter](../workspace/lab/pilot_lesson.py) compares the plan fingerprint, execution ID, input digests, skill instructions, checks and displayed patch with the recorded delivery. In Studio, the exporter verifies the original execution and the owner's acceptance of the complete evidence revision, including attachments. The standalone file exporter rejects attachment references because it cannot check the private evidence database. Draft creation makes no network request, runs no code from the proposal and writes nothing to the catalog.

The Case includes the task UID and generation, execution ID, imported activity revision, Git base commit, patch and candidate hashes, evidence digest and local review identity. The component pins include the requested model and a portable CLI version such as `0.179.0`. The provider's actual model routing remains unverified. The exporter omits attachments, task text, source URLs, file contents, instructions, model output and assessment comments.

The checks establish consistency with the operator's records. They cannot authenticate a copied record or demonstrate that the change was integrated. The draft has `enabled: false`, `reviewRequired: true` and no approval status. Any later reuse requires the [project's catalog process](case-draft.md#review-before-reuse), including compatible components and independent approval of the stored revision.
