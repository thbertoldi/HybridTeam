# Why a component is in the plan

For a ready engineering brief, `status.plan.composition.removals` explains what each component contributes. The [explanation](../charts/hybridteam-catalog/files/composition.py) removes one component at a time while keeping every other selection fixed. It reads the [planner's](../charts/hybridteam-catalog/files/planner.py) required settings and capability matches. It makes no calls to the model, catalog or destination.

For example, an API review may need only `code.review` from the selected skills. If the owner also requests a test design skill, removing it leaves review coverage intact but drops an explicit requirement. A profile can likewise require a named evidence skill even if another selected skill offers `evidence.prepare`.

| Field on a removal | How to read it |
| --- | --- |
| `name` | Look up the component in `plan.components` for its revision, reference and settings. |
| `necessary` | Removing it would break at least one declared requirement in this selection. |
| `missingCapabilities` | Capabilities lost from that category. A skill advertising text generation cannot replace the model binding. |
| `requiredSettings` | Names of mandatory settings for the component category. The values remain in the manifest. |
| `reasons` | The lost binding, uncovered capability, explicit owner request or profile requirement. |

The model supplies text generation for the template. The harness runs the agent on the bound worker pool. The runtime isolates the worker. The [runtime adapter](../charts/hybridteam-catalog/files/run_substrate.py) checks actual bindings and enforces a tool-free template for this mode. Supplied knowledge stays in the [delivery contract's input references](task-contract.md). Project CI connectors and destination grants use a separate planning path.

`redundant` lists components individually removable under these checks. Two overlapping skills can each appear in that list even though removing both would lose coverage. Review a proposed removal by rebuilding the plan. Shared capability labels alone cannot establish that two sets of instructions have the same effect.

The explanation is part of the plan fingerprint. `evaluation` stays `candidate` even when a reviewed Case contributed pins. This check describes structural requirements. It does not compare delivery quality or establish the cheapest configuration. The brief plan carries no bound prices or projected usage, so `estimatedCost` is null and `costReason` explains why. Runtime observations and owner acceptance remain separate.

Run `python3 tests/test_composition.py` with Helm and PyYAML available. The offline tests hold a rendered executor profile fixed, disable each selected component and clear each required parameter in turn. They also exercise a mismatched worker pool, explicit skill choices, an evidence requirement, overlapping skills and out-of-scope plans.
