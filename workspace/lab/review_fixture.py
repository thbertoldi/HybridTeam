"""Run Studio on loopback with synthetic receipts and a disposable downstream project."""

import os
from copy import deepcopy
from pathlib import Path

from fastapi import HTTPException
from source_fixture import FixtureRancher, main


def task(name, outcome, acceptance, caps, result, *, owner="fixture"):
    execution_id = "ht-" + name
    return {
        "metadata": {
            "uid": "synthetic-" + name,
            "name": name,
            "namespace": "engineering",
            "generation": 3,
            "resourceVersion": "7",
            "creationTimestamp": "2026-12-21T12:00:00Z",
        },
        "spec": {
            "requestedBy": owner,
            "request": outcome,
            "action": "run",
            "brief": {
                "outcome": outcome,
                "acceptance": acceptance,
                "constraints": "Return a proposal only.",
                "context": "Local review fixture with a synthetic issue.",
            },
            "requirements": {"source": "brief", "materials": "An issue changed after editing started."},
        },
        "status": {
            "phase": "Succeeded",
            "observedGeneration": 3,
            "executionId": execution_id,
            "classification": "engineering",
            "plan": {
                "source": "brief",
                "components": [],
                "requiredCapabilities": caps,
                "summary": "Local example. No external work.",
                "ready": True,
            },
            "run": {
                "agent": "fixture/engineer",
                "workerPool": "synthetic",
                "executionId": execution_id,
                "toolCalls": [],
                "result": result,
                "state": "TASK_STATE_COMPLETED",
                "checks": [
                    {
                        "label": "Artifact returned for owner review",
                        "passed": True,
                        "expected": acceptance,
                        "observed": "Requires owner evaluation",
                    }
                ],
            },
        },
    }


def decision_examples(store):
    """Two claims of success, one contrary observation and one untested requirement per task."""
    from hybridteam_workspace.evidence import (
        ATTACHMENTS,
        Attachment,
        review,
        stage_evidence,
    )

    guide = task(
        "migration",
        "Document the migration to Atlas CLI v2",
        "Show the next page of results.\nShow how to stop at the last page.",
        ["docs.write"],
        "# Page through Atlas results\nRun atlas list --page 2 for the next page.\n"
        "Author agent: Both examples work.\nReviewer agent: Verified the guide.",
    )
    guide["spec"]["requirements"]["materials"] = (
        "Atlas v2 help\n  atlas list [--cursor TOKEN]\nUse nextCursor until the value is empty."
    )
    guide["status"]["plan"]["deliveryContract"] = {
        "version": "1",
        "definitionVersion": "1",
        "family": "migration-guide",
        "objective": guide["spec"]["brief"]["outcome"],
        "constraints": guide["spec"]["brief"]["constraints"],
        "inputs": [{"source": "requirements.materials", "label": "Atlas v2 help"}],
        "requestedOperation": "Write a migration guide",
        "allowedOperations": ["Use the supplied information", "Return an artifact in this task"],
        "deliverable": "Migration guide with working examples",
        "acceptance": guide["spec"]["brief"]["acceptance"],
        "evidence": [{
            "kind": "source-comparison",
            "description": "Compare each example with Atlas v2 help.",
            "verifier": "owner-review",
        }],
        "gaps": [],
    }
    tests = task(
        "regression",
        "Check the retry limit validator",
        "Accept zero retries.\nReject Boolean retry counts.",
        ["tests.design"],
        "Author agent: Both tests passed.\nReviewer agent: All cases verified.\n"
        "```test-cases\nZero retries | 0 | Accepted\nBoolean count | True | Rejected\n```",
    )
    tests["spec"]["requirements"]["materials"] = "Retry limits must be nonnegative integers, excluding booleans."
    tests["status"]["run"]["evidence"] = [
        {"operation": "read_ci_report", "httpStatus": 200, "outcome": "Allowed", "toolCallId": "fixture-read",
         "namespace": "engineering", "resource": "report"}
    ]
    for delivery, criterion, title, expected, observed in [
        (guide, "C1", "Atlas v2 terminal", "Page 2 returned", "Unknown option --page (exit 2)"),
        (tests, "C2", "Retry validator replay", "True rejected", "True accepted as 1"),
    ]:
        body = Attachment(
            uid=delivery["metadata"]["uid"], revision=delivery["metadata"]["resourceVersion"],
            digest=review(delivery, store)["digest"], criterion=criterion, title=title,
            note="Owner replay on the proposed example. Synthetic build 17.",
            content={"kind": "test", "expected": expected, "observed": observed},
        )
        item_id = stage_evidence(delivery, store, "fixture", body)
        delivery["metadata"]["annotations"] = {ATTACHMENTS: item_id}
    return guide, tests


class ReviewProject(FixtureRancher):
    def __init__(self, *args):
        from hybridteam_workspace.delivery_inputs import digest
        from hybridteam_workspace.store import Store

        super().__init__(*args)
        ui = task(
            "draft",
            "Protect drafts when an issue changes",
            "Compare UI screenshots before and after the change.\nShow the regression check for retaining edits after a pause.\nMeasure p95 latency for a changed issue.",
            ["engineering.deliver", "evidence.prepare"],
            "Keep the edited draft. Ask the author to review the newer issue before submitting.\n"
            "```evidence-plan\n"
            "C1 | screenshots | Compare the draft before and after the issue changes. The warning should keep the edits visible.\n"
            "C2 | test | Submit while the connection is paused. Expect HTTP 409 and zero tasks created.\n"
            "C3 | measurement | Compare p95 response times under the same load.\n```",
        )
        # Synthetic receipt for the exact packaged instructions. No real review or model call.
        skill = (
            Path(__file__).resolve().parents[2]
            / "charts/hybridteam-catalog/skills/generate-evidence/SKILL.md"
        )
        instructions = skill.read_text().strip()
        self.skill = {
            "metadata": {
                "name": "generate-evidence",
                "namespace": "engineering",
                "uid": "demo-skill",
                "resourceVersion": "1",
                "generation": 1,
            },
            "spec": {
                "category": "Skill",
                "displayName": "Generate delivery evidence",
                "version": "1.0.0",
                "reference": "hybridteam://skills/generate-evidence/1.0.0",
                "enabled": True,
                "reviewRequired": True,
                "capabilities": ["evidence.prepare"],
                "settings": {"instructions": instructions},
            },
            "status": {"observedGeneration": 1, "decision": "Approved", "approvedBy": "synthetic-reviewer"},
        }
        ui["status"]["plan"]["components"] = [{**self.skill["spec"], **self.skill["metadata"]}]
        ui["status"]["run"]["skills"] = [
            {
                "name": "generate-evidence",
                "version": "1.0.0",
                "instructions": instructions,
                "sha256": digest(instructions),
            }
        ]
        ui["status"]["run"]["inputDigests"] = {
            "brief": digest(ui["spec"]["brief"]),
            "materials": digest(ui["spec"]["requirements"]["materials"]),
        }
        design = task(
            "design",
            "Design a safer issue import",
            "Show the decision flow and propose a regression test.",
            ["tests.design", "design.compare"],
            "Check the source before submission.\n```flow\nDraft -> Compare revisions -> Ask for review\n```\n"
            "```test-cases\nStale draft | Changed body | HTTP 409\nRetry | Same key | Same task\n```",
        )
        speed = task(
            "speed",
            "Review API performance",
            "Compare p95 latency under equal load.",
            ["code.review"],
            "Measure both versions with the same client and dataset.",
        )
        guide = task(
            "guide",
            "Write an integration guide",
            "Explain how to handle a conflict.",
            ["docs.write"],
            "# Recover a draft\nAfter HTTP 409, compare the current issue to your draft.\n"
            "- Refresh the issue.\n- Confirm the new revision.\n- Submit your edits.\n"
            "```flow\nRefresh -> Compare -> Confirm\n```",
            owner="another-author",
        )
        change = task(
            "change",
            "Reject a stale issue before saving the draft",
            "Return a patch that refuses an outdated source revision.",
            ["code.revise"],
            "```diff\n@@ -1,2 +1,4 @@\n def submit(draft, issue):\n-    return save(draft)\n"
            "+    if draft.revision != issue.revision:\n+        raise Conflict()\n+    return save(draft)\n```",
        )
        change["spec"]["requirements"]["materials"] = "def submit(draft, issue):\n    return save(draft)"
        planned = task(
            "plan",
            "Diagram the Kubernetes deployment",
            "Explain the trust boundary between the API and the worker.",
            ["design.compare"],
            "",
            owner="another-author",
        )
        planned["spec"]["action"] = "plan"
        planned["status"]["phase"] = "Planned"
        del planned["status"]["run"], planned["status"]["executionId"]
        ci = task(
            "ci",
            "Read the project CI report",
            "Identify the failed job.",
            [],
            '{"check":"unit","outcome":"failed"}',
        )
        ci["status"].update(classification="ci-report", phase="Failed")
        ci["status"]["plan"]["source"] = "project"
        ci["status"]["run"].update(
            checks=[{"label": "Check name", "expected": "build", "observed": "unit", "passed": False}],
            evidence=[
                {
                    "operation": "PATCH dry-run",
                    "httpStatus": 403,
                    "outcome": "Denied",
                    "namespace": "engineering",
                    "resource": "report",
                    "toolCallId": "fixture-read",
                }
            ],
        )
        store = Store(
            os.environ["HT_DATA"], os.environ["HT_WORKSPACE_KEY"],
            f"{os.environ['HT_RANCHER_PUBLIC']}/{self.cluster}/{self.namespace}",
        )
        examples = decision_examples(store)
        planned["status"]["plan"]["deliveryContract"] = {
            "version": "1",
            "definitionVersion": "1",
            "family": "architecture-decision",
            "objective": planned["spec"]["brief"]["outcome"],
            "acceptance": planned["spec"]["brief"]["acceptance"],
            "constraints": planned["spec"]["brief"]["constraints"],
            "inputs": [],
            "requestedOperation": "Compare designs",
            "allowedOperations": [],
            "deliverable": "Deployment diagram",
            "evidence": [{
                "kind": "decision-rationale", "description": "Identify the trust boundary.", "verifier": "owner-review",
            }],
            "gaps": ["Worker identity is unspecified."],
        }
        interrupted = task("interrupted", "Review the API contract", "Explain the change.", ["code.review"], "")
        interrupted["status"].update(phase="Failed", effectStatus="unknown", executionId="ht-example-uncertain")
        del interrupted["status"]["run"]
        self.tasks = {
            t["metadata"]["name"]: t for t in (ui, design, speed, guide, change, planned, ci, interrupted, *examples)
        }

    def permitted(self, token, verb, resource, *args, **kwargs):
        if verb == "patch" and resource == "engineeringtasks":
            return True
        return super().permitted(token, verb, resource, *args, **kwargs)

    def call(self, method, path, token=None, data=None, patch=False):
        if method == "GET" and path == self.project + "/catalogentries":
            entries = super().call(method, path, token, data, patch)
            entries["items"].append(deepcopy(self.skill))
            return entries
        if method == "GET" and path == self.project + "/catalogentries/generate-evidence":
            return deepcopy(self.skill)
        if method != "PATCH":
            return super().call(method, path, token, data, patch)
        with self.lock:
            task = self.tasks[path.rsplit("/", 1)[-1]]
            meta = task["metadata"]
            if not patch or any(meta[k] != data["metadata"][k] for k in ("uid", "resourceVersion")):
                raise HTTPException(409, "Conflicting project revision.")
            meta["resourceVersion"] = str(int(meta["resourceVersion"]) + 1)
            meta.setdefault("annotations", {}).update(data["metadata"].get("annotations", {}))
            if evaluation := data["spec"].get("evaluation"):
                task["spec"]["evaluation"] = evaluation
                meta["generation"] += 1
                task["status"]["observedGeneration"] = meta["generation"]
                task["status"]["evaluation"] = {**evaluation, "by": "fixture", "at": "2026-12-21T12:01:00Z"}
            return deepcopy(task)


if __name__ == "__main__":
    main(ReviewProject)
