---
name: "otel-collector-review"
description: "Review an OpenTelemetry Collector configuration or overlay for missing signals, duplicate exports, unsafe attributes and runtime compatibility."
metadata:
  version: "0.1.0"
---

# Review an OpenTelemetry Collector pipeline

Record the distribution, image digest or build revision, target signal, deployment mode and ordered config files. Ask for sanitized values or synthetic substitutes. Check the exact build manifest for available receivers, processors, connectors, extensions and exporters. A component present in another distribution may be missing here.

Trace each signal through service.pipelines from receiver to destination. Resolve component IDs including suffixes. Check processor order, required extensions and both sides of each connector. A declaration alone cannot prove traffic. Flag duplicate scrape ownership, repeated export paths and connector output mixed with native metrics for the same operation.

Review resource identity, units and cardinality. Keep request IDs and model input text out of metric labels. Check filtering before export. For GenAI usage distinguish cached input from extra consumption. Separate missing values from measured zeros.

In an authorized isolated environment, run the matching binary's validate command with the same config order and synthetic inputs. Verify one known event per intended signal, one excluded field and the expected export count. Report a minimal diff, validation output, before/after counts and any unverified route. A clean configuration check alone cannot prove delivery.

## Limits

Review only. Do not start a collector against a live endpoint, change a running pipeline, or copy sensitive payloads. A live probe needs its own approved destination and scope.

## Source

OpenTelemetry Collector configuration and sensitive data guidance. Use the selected distribution manifest and ordered configuration at the task revision.
