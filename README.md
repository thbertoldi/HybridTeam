# Clear to Humans

Start with the work you need done. Studio helps you clarify the request, decide what an agent may do and check the delivery against your own criteria. The person responsible for the task decides whether to accept it. A separate review controls what future tasks can reuse.

**[Walk through a task](docs/product.md)** · **[Capabilities and limits](docs/capabilities.md)** · **[Who decides what](docs/task-governance.md)**

## From request to decision

1. **Describe the outcome.** Start with a request or [imported activity](docs/task-inputs-check.md). During [elicitation](docs/elicitation.md), supply the relevant material, constraints and a check for each criterion. Edit the brief before confirming it.
2. **Inspect the proposed agent.** In a managed project, compare the [delivery contract](docs/task-contract.md) with the request. Inspect [why each component was selected](docs/composition.md), how a reviewed Case influenced the plan and which operations the destination allows. The local pilot uses an operator-defined scope.
3. **Authorize execution.** Review what will be sent and which checks will run. The Codex pilot can run a document or code agent in a [dedicated Kubernetes namespace](deploy/agents/README.md). Follow the [execution receipt](docs/task-history.md) and [usage](docs/usage.md). If a run is interrupted, [check for effects](docs/execution-recovery.md) before retrying.
4. **Judge the delivery.** For each criterion, compare the result with [observed checks, source material and attachments](docs/delivery-evidence.md#start-with-exceptions). In the local pilot you can [ask about the evidence](docs/delivery-conversation.md) and [request a test](docs/delivery-conversation.md#request-an-additional-test) before recording a verdict. Run that test locally or in a [project Kubernetes namespace](deploy/followup/README.md).
5. **Choose what to reuse.** A [local reference](docs/project-memory.md) or [shared Case](docs/case-draft.md) needs its own review. On a new task, inspect the scope and exceptions of [related work](docs/project-retrieval.md).

For example, a developer asks for a function that preserves a count of zero and ignores Boolean values. The [execution receipt](docs/examples/usage-reader-receipt.json) says `Succeeded`, yet the returned function accepts `True`. [Compare the code with the regression check](docs/usage.md#check-a-delivery-against-its-brief) to see why the owner would request a correction.

## Try it

| Starting point | What to do |
| --- | --- |
| A request and source material | [Start a local document task](docs/studio-codex.md#start-a-document-task-without-a-repository). Specify the reader and claims to check. Review the plan before authorizing a potentially billable Codex call. |
| A project with several code tasks | [Start from an internal request, issue or commit](docs/project-work.md). Choose files, review tests, authorize execution on Kubernetes and download the change. Recheck the behavior on local main after integration. |
| A fixed GitHub activity with a prepared test | [Plan from a GitHub activity](docs/studio-codex.md#start-github-planning-only). Check editable files, local dependencies and test coverage. For a scoped delivery, compare the original and proposed results for each linked criterion. Integration stays with the operator. |
| A managed project | [Sign in to Studio](workspace/README.md#run-a-studio-for-an-existing-project) with a Rancher local account. Try the [migration guide example](docs/product.md) or [compare two CI report sources](lab/README.md#compare-two-ci-report-sources) in the dedicated lab. |
| A local preview | [Build the Studio package](docs/studio-package.md) and use `./studio smoke` or `./studio preview` to check the API and sign-in page. To explore a delivery with synthetic data, [run an isolated example](docs/delivery-evidence.md#run-an-isolated-example). |

With Helm and a checkout, preview the managed catalog from the repository root. Find `engineering-executor`, its pinned components and the instructions for `revise-code`. Rendering starts no workloads.

```sh
helm template preview charts/hybridteam-catalog \
  --kube-version 1.30.0 --set workflow.enabled=true \
  --show-only templates/project-components.yaml
```

## Operate a project

[Install with SUSE AI Factory](deploy/ai-factory/README.md) and check [release isolation](docs/release-isolation.md) before selecting a target. Managed Studio and the Rancher extension share namespaced Kubernetes records. The controller plans the work, kagent prepares the agent and Substrate runs it. The local Codex pilot keeps separate state and has no project authority.

[Architecture and runtime](docs/architecture.md) · [Catalog and package format](docs/catalog.md) · [Build and release](docs/supply-chain.md) · [Audit dependencies](docs/dependency-audit.md)

The repository, API group, charts and Rancher integrations use the HybridTeam identifiers.

## Maintain the guides

When behavior changes, update the [capability guide](docs/capabilities.md) and the affected instructions. Link the implementation or a repeatable check. Keep unimplemented outcomes in [product goals](docs/roadmap.md) and session notes outside the repository. Run `python3 -B tools/check_docs.py` to check local links, guide coverage and documented Prometheus metric names.

## License

Clear to Humans is licensed under the [Apache License 2.0](LICENSE). Third-party software, model weights and organizational content retain their own terms.
