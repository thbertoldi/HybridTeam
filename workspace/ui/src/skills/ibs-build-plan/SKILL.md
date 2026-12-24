---
name: "ibs-build-plan"
description: "Prepare an internal SUSE Build Service build plan or review sanitized IBS results for a specific product, code stream, repository and architecture."
metadata:
  version: "0.1.0"
---

# Prepare a SUSE IBS build

Confirm that the intended target is IBS. Record the approved internal destination alias, project, package, code stream, source revision, supported repository and architecture. Request the project-specific procedure for source changes, testing and release. If the destination, approved executor or allowed data boundary is unknown, return a list of missing prerequisites.

Distinguish planning, reading a result, starting a build and publishing an artifact. State which operation the project permits. Use only evidence cleared for the selected model and destination. Do not transfer source archives, log contents or internal links to a public service. If the supplied input came from a public search, require independent confirmation of the internal target.

For each allowed target, correlate package revision, build identifier, repository and architecture. Separate a queued or outdated result from a build of the intended revision. Record the first relevant failure, test coverage, lint outcome and artifact identifiers in the permitted environment. Return only the allowed summary, missing evidence and the proposed next action.

## Limits

An OBS grant, a local build or a visible cross-instance project cannot authorize an IBS operation. This planning skill has no build, publication or approval authority. Do not guess an internal release policy.

## Source

HybridTeam target separation proposal. The OBS and IBS distinction is documented in openSUSE/openSUSE-packaging-skill at f24258e2c9494f75f1e878cd9b8f53aa83c5ddaf. Internal procedures must be supplied per project.
