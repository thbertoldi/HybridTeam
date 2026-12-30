# What happens when an imported item changes?

Studio lets the developer keep the request they wrote while checking the source it refers to. A task links to the exact imported revision the developer chose. The activity page shows the latest import and can change later.

## Follow a draft through a source update

1. In **Activity**, use **Draft task** or enter a synced key such as `ENG-7` and choose **Open draft**. Studio seeds the editor once. Edit the request.
2. If a connection manager syncs a different issue while the draft is open, **Start a task** stops at **Source changed**. Inspect **Draft source** and **Current source** together. **Review source** opens Activity in another tab. The editor stays open.
3. Adjust the draft if needed. **Use current revision** updates the reference and returns focus to the editor. It preserves your wording, including indentation, and makes no submission. Select **Start a task** separately.
4. If you see **Source paused**, wait for a connection manager to resume the connection. Select **Refresh source**, review the import, then use the current revision. A paused, missing or unverified import cannot start a new linked task.
5. In the created task, compare **Source revision used** with the latest record behind **Imported activity (Current import)**. Older linked tasks with no recorded revision show **Not recorded**.

**Freshness boundary.** Refresh reads the latest item stored in Studio. **Sync now** in Connections or a scheduled sync updates that copy. A provider edit, deletion or permission change cannot be inferred from an unchanged copy. Draft edits stay in the open editor. Reloading or closing that tab can discard them.

## API and retry contract

1. Use `POST /api/activity/resolve` for a lookup or open an item directly. Read `GET /api/activity?item=<id>` as a task reader. Check the returned ID and `sourceEnabled`, then retain `sourceRevision` alongside the editable text.
2. Send `key` (UUID), `request`, `source` (item ID) and `sourceRevision` to `POST /api/tasks`. For a manual task omit both source fields. The same key belongs to one submission.
3. A changed or missing revision or paused connection blocks new creation with HTTP 409. Read the exact item again. Compare the imports and confirm the revision before retrying. A malformed revision or revision without an item returns 422. An unknown item returns 404. An unchanged active import can still have a catalog or task-key conflict. Resolve the reported reason before retrying.
4. The [creation path](../workspace/hybridteam_workspace/app.py) checks the current catalog binding and reads the item and connection together again immediately before submission. An exact retry returns the existing task with its original UID. The stale or paused path can only recover an existing task through the caller's read access. Matching requires the same owner, request, item, connection and revision. Dropping the source, changing its revision or reusing a manual task key to add a source fails.
5. The task stores `hybridteam.local/source`, `hybridteam.local/connection` and `hybridteam.local/source-revision` as annotations. The list exposes `origin` and `originRevision`. A later run reference in a tracker can change links in Activity without changing task origin.

The [revision](../workspace/hybridteam_workspace/sources.py) is a SHA-256 fingerprint of the stored import. It covers the activity and connection IDs, kind, source key, title, body, URL, recorded timestamp and imported run references. It excludes owner edits and live execution results. An identical resync is stable. Different imported content changes the fingerprint even with the same timestamp. Existing activity rows work without a database migration. A legacy request can recover an exactly matching legacy task without inventing an earlier revision. Upgrade the Studio client and API together to create new linked tasks.

An import fingerprint identifies the normalized, bounded fields that Studio retained. A separate [origin record](task-history.md#what-the-links-establish) can preserve the imported title, timestamp and link. It omits the body. Admission and the downstream task write span separate systems. An update after the final local check cannot retract an in-flight submission. A saved origin provides no live provider freshness guarantee.

## GitHub ownership and code revisions

The [GitHub intake check](../workspace/tests/test_github_intake.py) separates the person signed in to Studio from the reporter and assignee on GitHub. Studio records the signed-in task owner. A GitHub assignment currently carries no project permission and is absent from the imported record.

The fingerprint identifies the issue as imported. A commit mentioned in the request is still text. Before executing code, verify the repository and commit against the actual checkout independently.

## Repeat the browser and API checks offline

Use the locked Studio Python environment, installed UI dependencies, and the project's local Playwright and Chromium. From the repository root run the following.

```sh
export KUBECONFIG=/dev/null
trial=$(mktemp -d)
export HT_STUDIO_DIST="$trial/dist"
npm --offline --prefix workspace/ui run build -- --outDir "$HT_STUDIO_DIST"
node workspace/lab/rehearse-source.cjs "$trial/evidence"
node --test workspace/lab/check-intake.cjs
(cd workspace && PYTHONPATH=tests .venv/bin/python -B -m unittest -v test_task_inputs test_catalog_sources test_github_intake)
```

Set `STUDIO_PYTHON` or `CHROMIUM_EXECUTABLE_PATH` when using alternate local executables. The [rehearsal](../workspace/lab/rehearse-source.cjs) starts the [fixture](../workspace/lab/source_fixture.py) on a temporary loopback port and closes it at the end. Two tabs share the real Studio session. One edits the task and the other syncs, pauses and resumes the connection. The browser writes five screenshots and `evidence.json` inside the new evidence directory.

The compiled client, API, SQLite store, Jira reader and task creation client run locally. Jira responses and the downstream project are synthetic. The check expects two blocked submissions, then a single task and the same UID on replay after another sync and pause. No controller executes the task and no human evaluation is recorded. [API regression cases](../workspace/tests/test_task_inputs.py) · [Catalog and legacy item checks](../workspace/tests/test_catalog_sources.py)

## Replay a stale submission against two revisions

With a full local Git checkout and a Python 3.12 Studio environment, run the [replay](../tools/codex_trial.py) from the repository root. It exercises the [same regression](examples/codex-pilot/resync_regression.py) on two disposable snapshots using synthetic data. It makes no model call or checkout change.

```sh
KUBECONFIG=/dev/null TMPDIR=/tmp "${STUDIO_PYTHON:-workspace/.venv/bin/python}" -I -B tools/codex_trial.py
sha256sum docs/examples/codex-pilot/design-tests/SKILL.md docs/examples/codex-pilot/resync_regression.py
```

The runner expects a stale **new** submission to return 201 and create a second task on `645ebef`, then 409 and keep one task on `47b5025`. An exact retry recovers the original UID in both snapshots. The runner exits zero only for the expected pair. The [exercise brief](examples/codex-pilot/task.md) and [candidate test design skill](examples/codex-pilot/design-tests/SKILL.md) supply example inputs outside the active catalog.
