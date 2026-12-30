# Clear to Humans

Clear to Humans helps a person delegate work to an agent and judge the result. The owner confirms the outcome and acceptance criteria, inspects the proposed agent and decides whether to run it. Studio connects each criterion to the delivery, the available evidence and the owner's assessment.

**[Current capabilities and limits](docs/capabilities.md)** · **[Decisions and permissions](docs/task-governance.md)** · **[Product goals](docs/roadmap.md)**

For example, a developer asks for a function that preserves a reported count of zero and ignores Boolean values. The [recorded delivery](docs/examples/usage-reader-receipt.json) completed successfully but accepted `True` as a count. [Compare the returned code with the regression check](docs/usage.md#check-a-delivery-against-its-brief). A passing execution and an accepted delivery answer different questions.

## Try it

| Starting point | What to do |
| --- | --- |
| A document and its source material | [Start a local Studio task](docs/studio-codex.md#start-a-document-task-without-a-repository). Specify the intended reader and a check for each claim. Inspect the brief before authorizing a potentially billable Codex turn. Compare the cited passages with the original material. |
| A code change to this repository | [Plan from a GitHub activity](docs/studio-codex.md#start-github-planning-only). Review the allowed Python files, local dependencies and checks. With the scoped delivery profile, inspect the agent's proposed diagram and compare original and candidate results for each covered criterion. Review any remaining criteria independently. The operator controls integration. |
| An existing managed project | [Sign in to Studio](workspace/README.md#run-a-studio-for-an-existing-project) with a Rancher local account. Paste a function and a failing example or [draft a task from an issue](docs/task-inputs-check.md). Confirm the brief, inspect **Agent configuration** and choose **Run in Substrate**. |
| A local preview | [Build the Studio package](docs/studio-package.md) and use `./studio smoke` or `./studio preview`. The anonymous preview checks the API and sign-in page. For a working example with synthetic data, [open an isolated delivery](docs/delivery-evidence.md#run-an-isolated-example). |

With just Helm and a checkout, preview the managed catalog from the repository root. Find `engineering-executor`, its pinned components and the instructions for `revise-code`. Rendering starts no workloads.

```sh
helm template preview charts/hybridteam-catalog \
  --kube-version 1.30.0 --set workflow.enabled=true \
  --show-only templates/project-components.yaml
```

## Review the work

1. **Before dispatch**, compare the [delivery contract](docs/task-contract.md) with the owner's request. Check [why each component was selected](docs/composition.md) and which operations the destination allows. Using a configuration for one task leaves publication under separate review.
2. **After execution**, open [History](docs/task-history.md) and choose a criterion. [Inspect missing evidence and conflicting observations](docs/delivery-evidence.md#start-with-exceptions) before recording the verdict. If a run was interrupted, [check the recorded execution](docs/execution-recovery.md) before retrying.
3. **For another task**, [look up related work](docs/project-retrieval.md). The owner can decline a suggestion. A [local lesson](docs/codex-learning.md) and a [shared project Case](docs/case-draft.md) have separate approval processes.

Use [project usage](docs/usage.md) to trace a model or tool total back to a task and identify missing readings.

## Operate a project

[Build and release verified artifacts](docs/supply-chain.md) · [Audit dependencies](docs/dependency-audit.md)

[Install with SUSE AI Factory](deploy/ai-factory/README.md) and check [release isolation](docs/release-isolation.md) before selecting a target. Managed Studio and the Rancher extension use the same namespaced Kubernetes records. The controller plans the work, kagent prepares the agent and Substrate runs it. The local Codex pilot keeps separate state and has no project authority.

[Product walkthrough](docs/product.md) · [Architecture and runtime](docs/architecture.md) · [Catalog and package format](docs/catalog.md) · [Lab walkthrough](lab/README.md#final-hack-week-demonstration)

The repository, API group, charts and existing installations retain their HybridTeam identifiers.

## Maintain the guides

When behavior changes, update the [capability guide](docs/capabilities.md) and the affected instructions. Link the implementation or a repeatable check. Keep unimplemented outcomes in [product goals](docs/roadmap.md) and session notes outside the repository. Run `python3 -B tools/check_docs.py` to check local links, guide coverage and documented Prometheus metric names.

## License

Clear to Humans is licensed under the [Apache License 2.0](LICENSE). Third-party software, model weights and organizational content retain their own terms.
