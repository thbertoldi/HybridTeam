# Product goals

The goal is to let an owner delegate more work while spending less time supervising it and missing no more defects. These are desired outcomes and acceptance tests. For supported workflows and operational limits, use [current capabilities](capabilities.md).

## Make a delivery easier to judge

Start from an issue or a direct request. Ask a reviewer to identify what changed, which observation supports each criterion and where a decision is still needed. Include a missing observation, a contradiction and a source that changed after intake. Verify that the reviewer can reach the exact source and recover after interruption, including with a keyboard and on a narrow screen.

Compare equivalent tasks with and without Studio. Alternate the order and keep the reviewer independent of the generation method. Record active supervision, corrections, overlooked errors, elapsed time and [cost per accepted delivery](delivery-cost.md). A shorter review that misses more defects fails the comparison.

## Make experience useful on a second task

Compare a task without memory, with a reviewed reference available to the owner and with a suggested reference. Hold the source, profile, harness and independent check constant. Include a relevant task, a similar but excluded task and a revoked revision. A retry count can require an integer while a timeout can allow fractions.

Trace any change to the question, criterion, agent composition or action. Measure quality and rework separately from [retrieval accuracy](retrieval-trial.md). Before sharing a procedure across projects, verify its reviewed contents and resolve its permissions and components in the receiving project.

## Delegate work within explicit authority

| Desired outcome | Acceptance test |
| --- | --- |
| Separate work that needs different roles, permissions or checks | For an API review and migration guide, identify dependencies, assign each part a suitable configuration and collect evidence per part. Verify partial failure, cancellation and one integrated owner decision. |
| Delegate a bounded operation | Use the [operator-confirmed OBS read](obs-studio.md) as a reference. A managed executor should make one authorized read, make zero calls when supplied evidence suffices and stop on a changed target or withdrawn grant. Correlate the observed call with its destination receipt. |
| Run project integration checks in isolation | Bind the source, image, checks, quota and expiry to the task. Demonstrate cleanup after success, failure, interruption and restart without touching another project's resources. |
| Extend decision authority safely | Compare a proposed automated decision with independent human judgments before granting any authority. Test expiry, revocation, overrides and queued work. Keep task execution, owner assessment and publication independently authorized and attributable. |

## Operate beyond a single installation

- **Installation and access.** Rehearse installation, upgrade, rollback and restore in a second project. Check [resource ownership](release-isolation.md), human review, identity changes and scheduled access after revocation. An independent sign-in path or additional client must preserve those controls.
- **Concurrency and recovery.** Measure queue, planning, worker and inference time separately. Verify cancellation, fair access and recovery across competing workers before adding replicas. Reconcile uncertain effects before retrying.
- **Spend and monitoring.** Test two simultaneous requests for the final allowance, a missing receipt and a replayed charge. Reconcile retries against versioned prices. Correlate the task, model, tool and infrastructure records under project access controls before adding a cross-stack observability view.
