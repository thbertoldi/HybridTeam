# Regression exercise for Studio

A developer opened two drafts from the same imported item and submitted one. The tracker then changed its description without advancing the timestamp. Studio accepted the other draft as a new task even though the developer had never reviewed the update.

Use the supplied `design-tests` candidate to write one regression test for `POST /api/tasks`. Show how a new submission differs from recovery of the successful request after a lost response. Keep owner edits intact and demonstrate that reviewing the new import unblocks creation.

Return a test-only patch for `resync_regression.py`. The verifier will place it beside the supplied `test_task_inputs.py` fixture and the Studio package. Use its in-process `TaskInputs` setup and run only your new test. The verifier runs the same file against both revisions. Identify the assertion that should fail and explain which observations would rule out a setup or schema error.

Use the provided files only. Leave the fixture and application unchanged. Do not contact a tracker, project, provider or repository service. Distinguish predictions from any results the operator has authorized you to measure.
