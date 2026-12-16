# Rehearse a HybridTeam regression from a GitHub issue

**Can a developer keep an edited request, review a changed issue and recover the same task after losing the response?** The [offline trial](../workspace/tests/test_github_intake.py) runs the [GitHub reader](../workspace/hybridteam_workspace/sources.py), Studio API, SQLite store and task creation client. GitHub responses come from `httpx.MockTransport`. The [project fixture](../workspace/lab/source_fixture.py) supplies synthetic source review, permissions and task records. The trial blocks socket connections and checks that every provider request is an unauthenticated GET.

## Run locally

Use an existing Studio Python environment. From the repository root, run the four tests below. Set `STUDIO_PYTHON` to an absolute interpreter path if the environment is elsewhere.

```sh
cd workspace
KUBECONFIG=/dev/null TMPDIR=/tmp PYTHONPATH=tests \
  "${STUDIO_PYTHON:-.venv/bin/python}" -B -m unittest -v test_github_intake
```

## Follow the issue

The synthetic repository is `fixture-org/HybridTeam` in the `engineering` project namespace. Issue #41 reports a stale draft starting after a sync. PR #42 describes a revision check. The commit uses the SHA, subject and timestamp of an existing local HybridTeam change, `33f495eccfa014122457b583d343696c7b8b072a`. The repository owner, issue, PR and their associations are invented for this test. To inspect the code reference in a checkout with history, use `git show -s --format='%H%n%s%n%cI' 33f495e`.

1. Connect the reviewed source and sync twice. Three activity rows remain. The reader requests commits on `main` and repository-wide issues, including PR descriptions. Another repository, a changed branch and a catalog entry from another project fail their respective scope checks.
2. Resolve the issue, PR and commit by URL. A commit prefix also works. Lookup reads the local import. Fetch the selected item with `GET /api/activity?item=<id>` to obtain its revision.
3. Edit the request, then change the issue body and sync with the timestamp held constant. The issue ID stays stable and the fingerprint changes. Submission returns 409. After simulated review, retry the unused key with the new fingerprint and the owner's wording. Studio creates one task.
4. Sync a further change and pause the connection. Sync and new linked submissions stop. An exact retry recovers the original UID and recorded revision. Changing text, origin or owner cannot repurpose the key. Resume to look up the latest import.

## Interpret the evidence

| Evidence | What Studio retains |
| --- | --- |
| Code revision | The commit row's `source_key` holds the Git SHA. The test explicitly adds it to the issue task's request as text. Studio does not verify a checkout or bind the issue to that commit. |
| Issue revision | `sourceRevision` fingerprints the normalized import, including the connection and item IDs. The Git SHA fails validation with 422. The commit row's valid fingerprint fails on the issue with 409. The task retains its original fingerprint even as Activity changes. |
| Responsibility | The connection records `connection-manager`. A different signed-in identity, `studio-author`, becomes `spec.requestedBy` and the task list's `owner`. The GitHub reporter and assignee logins are absent. Clearing only the assignment at a fixed timestamp leaves the imported revision unchanged. |

This covers [admission and retries](task-inputs-check.md) through task creation. Dispatch-time freshness, actual GitHub permissions, code execution and owner acceptance remain untested.
