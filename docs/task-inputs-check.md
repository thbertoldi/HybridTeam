# What a Studio task keeps after a tracker edit

Run the [in-process test](../workspace/tests/test_task_inputs.py) from the repository root with the locked Studio dependencies installed.

```sh
cd workspace
KUBECONFIG=/dev/null PYTHONPATH=tests python -B -m unittest -v test_task_inputs
```

The test exercises Studio API routes, the Jira reader, SQLite and the Rancher task creation client. It supplies synthetic tracker responses and project records, simulates permissions and source review, and blocks socket connections.

| Operation | Observed behavior |
| --- | --- |
| Sync ENG-7 twice, then edit and resync | One activity ID survives. Title, body and timestamp update in place. The linked task keeps its submitted request. |
| Submit a draft prepared before the edit | A new task key still accepts the old wording with the same source ID. The link carries no issue revision. |
| Pause the connection | Sync and new linked starts return 409. Key lookup returns 404. The stored item and existing task remain readable. |
| Try to add a source after creation | Replaying the task key with a different source returns 409. An action with a source field returns 422. |
| Add a matching run reference to the issue | Activity shows the recorded execution while the reference is present. Removing it clears the association. The task's origin remains empty. |

The [activity record](../workspace/hybridteam_workspace/sources.py) represents the latest import. A reviewer should use the task's submitted text to reconstruct its scope. Detecting drift would require capturing the source revision separately from owner edits. These checks cover the [Studio API](../workspace/hybridteam_workspace/app.py) through task creation, without a browser, live permissions or dispatch.
