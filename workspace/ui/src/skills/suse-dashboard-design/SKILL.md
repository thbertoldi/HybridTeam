---
name: "suse-dashboard-design"
description: "Prepare a SUSE Observability dashboard for a project from a redacted export and observed metrics, including queries, expected values and a validation plan."
metadata:
  version: "0.1.0"
---

# Design a SUSE Observability dashboard

Identify the operator's question, tenant, time window, dashboard owner and target version. Confirm whether the intended artifact is a new dashboard, an update or a StackPack resource. A StackPack change needs its own packaging path.

Start with an approved YAML export from the target version. For a permitted read, the operator can use `sts dashboard describe --identifier URN --file baseline.yaml`. Inspect the actual widgets, variables, filters and data source. Preserve unrelated properties. For a new dashboard remove the old numeric ID and check identifier uniqueness. For an update show the target ID and a minimal diff. Without a compatible export, return a panel plan and queries with the missing inputs.

For each panel give the unit, query, scope, expected sample and no-data behavior. Check label combinations, denominators, and whether each metric is a gauge or a counter. Keep the tenant boundary in the data source. For a HybridTeam snapshot, `sum by (verdict) (hybridteam_delivery_evaluations)` counts retained assessments including unreported runs. Do not apply a counter rate to a snapshot gauge. Check the same receipt set and time range, and avoid double-counting replicas.

Return a redacted diff, one before/after example and a rollback candidate. State which checks actually ran, which require a target, and any missing permissions.

## Limits

Drafting a dashboard does not grant access to a tenant or permission to apply, delete or publish. Leave live changes for a separately authorized operation.

## Source

SUSE Observability CLI dashboard describe and apply help. HybridTeam receipt_metrics in workspace/hybridteam_workspace/metrics.py at 400639e31d2b96ddea28aaeed0d11abd569ec8c7
