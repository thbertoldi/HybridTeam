# Project catalog and agent packages

## Read a skill and trace its use

For a new skill, start with an [engineering template](engineering-skills.md) for SUSE Observability, OpenTelemetry, OBS or IBS. Read its limits, edit the draft and choose when to submit it for review.

In **Catalog**, select **Skill** and open an entry. **Skill instructions** shows the text the executor receives when that revision is selected. The project stores the active record as a namespaced Kubernetes `CatalogEntry` with category `Skill`. Its `spec.settings.instructions` contains the instructions, `spec.capabilities` describes what they support, and `spec.version` identifies the catalog version. The Blueprint installs initial entries from Helm. Registrations made in the Studio are persisted through the project API. [Catalog schema](../charts/hybridteam-catalog/crds/catalogentries.yaml) · [Shipped entries](../charts/hybridteam-catalog/templates/project-components.yaml)

For a `Skill`, `spec.settings.instructions` and `spec.settings.guidance` each accept up to 262,144 UTF-8 bytes inline. The API rejects longer values. Other settings retain the 4,096-character limit. The [execution adapter](../charts/hybridteam-catalog/files/run_substrate.py) preserves the exact instructions, including indentation and final newlines, in the prompt and its record of the skill. The combined prompt must still fit the [runtime and model limits](architecture.md#delivery-checks-for-general-engineering-work).

**Register component** is available to a project curator. A reviewer opens the record and chooses **Approve generation** or **Reject revision**. Each spec change requires a new review. The planner accepts the exact definitions shipped by the installed Blueprint and enabled registrations with current human approval. An executor profile pins named component versions. The plan also records the resolved Kubernetes UID and generation, the skill instructions and the physical runtime revision. The run receipt records the instruction digest and actual tool calls. [Component review](../charts/hybridteam-catalog/files/component_review.py) · [Project access](product.md#what-the-project-controls)

For a profile that always prepares verification steps, pin a reviewed skill with `evidence.prepare` and set **Evidence skill name**. The [evidence lab guide](evidence-lab.md) covers the optional skill and profile, the test scenarios and how to attach observations.

## Inspect one build result

In a project with the [public OBS pilot](obs-studio.md) enabled, open the reviewed Tool under **Catalog**. **Preview OBS read** shows the package, source revision, repository, architecture and destination. **Read build history** checks the project identity and [operation grant](operation-grants.md) again. The read returns a matching historical job or explains why it could not verify one. It does not start a build or confer any permission on an agent.

## Trace a selected tool

In a managed project's CI reader, the plan shows the selected operation, record, permission and MCP server. Current plans and receipts bind the resolved RemoteMCPServer by namespace, name, UID, generation and operation. A configuration check before dispatch establishes the server revision. A confirmed read also needs a matching observed operation and destination receipt. The available check covers `read_ci_report`. An older receipt can lack a server revision.

## Compose an executor from a prior Case

New managed Case drafts from an execution include `settings.componentRevisionDigest` for the executor and every selected component. Each entry contributes its version, UID and generation. A mismatch removes the Case preference while leaving the current catalog available. Older Cases that only record names and versions still use version matching. Studio distinguishes the two bases. Project review applies to the full Case, including these settings.

After an upgrade, recomputing a pending plan can expose a previously unrecorded server revision, Case match basis or additional deliverable. If the fingerprint changes, review the new configuration before dispatch. Historical receipts remain intact.

A Case may also supply a [reviewed check during elicitation](elicitation.md#offer-an-acceptance-check-from-a-reviewed-case). A project can share a lesson even if the original executor is unavailable.

The controller checks that the Case review policy covers updates to both catalog entries and their status. If it cannot establish that coverage, it skips Case suggestions and builds new plans from the project catalog alone. If a confirmed plan loses that coverage before dispatch, review the changed plan and rebuild it before running. [Controller regression test](../tests/test_case_intake.py)

When organizational memory is enabled, an approved Case can offer a baseline by listing the executor profile and component names in `spec.components` and their catalog versions in `spec.componentVersions`. It must match the [confirmed scope](#scope-for-engineering-work) and share a required skill with a viable profile in the same namespace. The planner checks the admission guard, Case UID, reviewed generation, reviewer, component availability and physical bindings. Among equally sufficient configurations it prefers applicable Case skills. The task records which pins it retained, added or omitted. The developer can choose another compatible profile or require a particular skill and rebuild before dispatch. Cases with only narrative evidence remain available for inspection. [Adaptation rules](../charts/hybridteam-catalog/files/adaptation.py)

## File-based sharing

Share the versioned agent definition and skill instructions. The receiving project must check the task fit, provide its own model and harness and review any catalog registration. Credentials, tool grants and Case approvals stay with the originating project.

Store each package at `catalog/<name>/<version>/package.yaml`. The [manifest schema](../schemas/agent-package-v1alpha1.json) defines the owner, stage, task types, agent definition and skills. Each asset has a SHA-256 digest.

The file-package CLI uses PyYAML and jsonschema. Point it at a directory containing your own packages. A clean checkout ships the project components as Helm manifests. With the default empty package directory, `verify` reports `0 packages`. To inspect the installed catalog, use **Catalog** in the Studio or query `catalogentries.hybridteam.local` in the project namespace. [Preview the shipped components locally](../README.md#try-it)

```sh
uv run tools/catalog.py --catalog "$PACKAGE_DIRECTORY" list
uv run tools/catalog.py --catalog "$PACKAGE_DIRECTORY" verify
uv run tools/catalog.py --catalog "$PACKAGE_DIRECTORY" render-kagent NAME@VERSION --namespace PROJECT --model-config MODEL --harness HARNESS
```

The [renderer](../tools/catalog.py) supports Agent Spec `25.4.1` with the `team-model` component reference and an empty tool list. It appends the skill bodies to the system prompt and emits a kagent `AgentTemplate` and `Agent` using the supplied model configuration and harness names. It neither deploys the resources nor registers a catalog entry. A package stage confers no project approval.

## Install the catalog and upgrade its schema

Case review uses the stable Kubernetes admission policy API available from Kubernetes 1.30. Install the cluster-wide catalog once and bind its roles in each project namespace. On older Kubernetes versions the chart still installs the catalog and its namespace roles. Keep Case approval and reuse disabled there. [Kubernetes admission policies](https://kubernetes.io/docs/reference/access-authn-authz/validating-admission-policy/)

The original CRD discarded `status.approvedBy`. Existing unsigned Case decisions retain their recorded generation and decision. A person with review permission must review the current revision before it can be reused. If a previous deployment accepted attributed Case decisions without this policy, clear the unverified `status.approvedBy` fields on those Cases before installing the binding.

```sh
helm upgrade --install hybridteam-catalog charts/hybridteam-catalog \
  --namespace hybridteam-system --create-namespace
```

For an existing release on Kubernetes 1.30 or newer, run the Helm upgrade before adding the reviewer field to the CRD. Wait for the policy controller to observe this revision and check that the binding enforces it. Helm installs files in `crds/` during initial installation and leaves schema upgrades to the operator. [Helm CRD management](https://helm.sh/docs/chart_best_practices/custom_resource_definitions/)

```sh
guard=case-reviews.hybridteam.local
generation=$(kubectl get validatingadmissionpolicy "$guard" -o jsonpath='{.metadata.generation}')
kubectl wait --for="jsonpath={.status.observedGeneration}=$generation" \
  --timeout=60s "validatingadmissionpolicy/$guard"
kubectl get validatingadmissionpolicybinding "$guard" -o json |
  jq -e --arg name "$guard" '.spec.policyName == $name and (.spec.validationActions | index("Deny") != null)'
kubectl apply -f charts/hybridteam-catalog/crds/catalogentries.yaml
```

Apply the task schema on the target before upgrading the controller and clients. The optional `spec.caseDecision` records a choice and `spec.caseDecision.editedCheck` keeps the text from the additional check editor. Older tasks remain readable. The confirmed brief is always the source of execution criteria.

```sh
kubectl apply -f charts/hybridteam-catalog/crds/engineeringtasks.yaml
```

## Approve a Case revision

Grant the reviewer ClusterRole with a RoleBinding in the project or tenant's namespace. Use the Kubernetes username from the downstream Rancher session. Bind the people who may approve Cases, including the activity owner when authorized.

```sh
kubectl -n "$project" create rolebinding case-approvers \
  --clusterrole=hybridteam-catalog-reviewer --user="$reviewer"
```

Reviewers write `status.decision`, `status.observedGeneration` and `status.approvedBy` through `catalogentries/status`. The admission policy checks the generation against the stored object and the reviewer against the authenticated Kubernetes request. Kubernetes system identities, including service accounts, cannot approve Cases. The status records the most recent decision. Other catalog categories keep their existing review behavior.

A client may reuse a Case from the selected namespace when the admission policy and its enforcing binding are active, the decision is `Approved`, the recorded generation equals `metadata.generation`, and the entry identifies its human reviewer. Each spec change increments the generation and requires a new review. Include the selected entry's `metadata.resourceVersion` in the status patch so that a concurrent update or replacement requires the reviewer to read the entry again.

On a test cluster, run `bash tests/catalog-rbac.sh CONTEXT` with kubectl, jq and administrator access. The test creates a temporary namespace, exercises namespace grants and admission using synthetic people and a service account, and removes its fixtures.

## Scope for engineering work

**Upgrade checks.** Follow the [schema and admission procedure](#install-the-catalog-and-upgrade-its-schema) before relying on new fields. Keep one active controller per project. Check the target runtime limits before dispatching large instructions. Native Ollama requests use provider capacity defaults unless overridden by the binding.

The plan binds a [delivery contract](task-contract.md), a [component analysis](composition.md) and the effect of Case selection. Rebuild pending plans with changed fingerprints before dispatch. Existing receipts remain readable. Pause submissions and review outstanding tasks before a rollback because it can restore earlier matching rules.

A reviewed Case needs a matching scope to influence a configuration. Older Cases with only narrative applicability and component pins stay available for inspection. Add a matching rule and have the resulting revision reviewed before expecting reuse. A general skill can omit the rule. For a specialist use the two optional fields in **Register a component → Skill**, or set the following public values in its catalog spec.

```yaml
settings:
  scopeRequiredTerms: "API contract, review"
  scopeExcludedTerms: "mock, preview"
```

Use up to 20 comma-separated literal phrases per field, each with 1–5 words, and at most 512 characters per field. Supply at least two different required phrases with three distinct words overall, and one or more exclusions. The first required phrase must occur in the outcome. Additional phrases must occur in the outcome or context. Exclusions apply to those fields, constraints, acceptance and materials. Matching ignores case and treats punctuation as a word separator. No embeddings or model calls run in this filter. Required phrases must occur within affirmative clauses. The filter recognizes common English and Portuguese negations but can miss nuanced wording or suppress an unrelated phrase in the same clause. It cannot infer synonyms. Test a positive example and a counterexample when curating a rule.

The Case editor offers the same fields under **When may this Case influence agent selection?** A Case with existing [intake rules](elicitation.md) can use those rules as its scope. When both rules are present both must match. Missing, incomplete or overly broad scope prevents a Case from contributing pins. A requested skill outside its scope blocks the profile. When coverage is otherwise equivalent a matching specialist outranks a general skill. Conflicting instructions tied within a profile need a more specific request or an explicit choice. Other sufficient profiles remain eligible. If equally ranked candidates across profiles or Case preferences still disagree on instructions, the planner asks for a choice before binding. Renaming a skill cannot resolve that disagreement.

Each search for a skill set examines at most 20,000 combinations per profile and preference group. If the next group size would exceed that budget, the planner stops searching that profile and preference group before comparing any partial results. Pin required skills or narrow the requested capabilities and rebuild the plan.

A matched Case may confirm the existing selection. Inspect `plan.adaptation.catalogComparison` to see how the pins and the serialized prompt differ from the first catalog candidate before binding. An ambiguous or insufficient catalog baseline is marked unavailable. This comparison uses the same confirmed brief, including any checks adopted earlier. It does not predict the outcome of an alternative execution. Current bindings and the plan fingerprint are checked again at dispatch.
