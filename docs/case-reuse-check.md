# Trace one lesson from capture to planning

From the repository root with Python, PyYAML and Helm installed, run

```sh
KUBECONFIG=/dev/null PYTHONPATH=tests python3 -B -m unittest -v test_draft_case.LessonReuseTest
```

The [fixture](../tests/test_draft_case.py) captures an unsigned draft from a synthetic accepted token reader. It keeps the selected component versions and adds the [retry-count rule](examples/intake-cases.yaml) before simulating review in memory. The [offline harness](../tools/evaluate_intake.py) runs the controller with scripted model replies. No follow-up task executes.

| Follow-up | Confirmed acceptance and check attribution | Planner attribution |
| --- | --- | --- |
| Retry count, memory off or unsigned | Original check, no offer | Project catalog |
| Accept | Append the reviewed zero and Boolean check, credited | Case retains `revise-code` |
| Edit | Keeping the sentence and adding an example earns credit. Replacing it with unrelated text earns none. | Same retained skill |
| Dismiss or ignore | Original check. Dismissal records unused. Ignoring produces no decision. | Same retained skill |
| Review withdrawn after offer | Owner keeps the appended text without credit | Project catalog |
| Fractional timeout | No offer or decision | Project catalog |
| Migration guide | No offer or decision | Project catalog |

The timeout shares a capability with the earlier delivery. The [planner](../charts/hybridteam-catalog/files/adaptation.py) now checks the same scope before using the pins, so the fractional exception keeps its catalog plan. The retry task selects the same executor and components with memory off. Count the changed check separately from the recorded pin match. These fixtures establish neither a configuration improvement nor a human quality judgment.
