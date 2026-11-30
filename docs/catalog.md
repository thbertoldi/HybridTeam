# Author and share an agent configuration

A HybridTeam package is a directory under `catalog/<name>/<version>/`. Its `package.yaml` binds an owner, lifecycle stage, task categories, an Open Agent Specification definition and zero or more Agent Skills. Each file reference carries a SHA-256 digest. The model slot in the portable definition is resolved in the target environment. [Example package](../catalog/ci-summary/0.1.0/package.yaml) · [Manifest schema](../schemas/agent-package-v1alpha1.json)

## Inspect or deploy the example

Run these commands at the repository root. The script needs Python 3.10+, PyYAML and jsonschema. Alternatively use `uv run tools/catalog.py` in place of `python3 tools/catalog.py` to resolve its inline dependencies.

```sh
python3 tools/catalog.py list --task ci-report-summary
python3 tools/catalog.py verify
python3 tools/catalog.py render-kagent ci-summary@0.1.0
python3 tools/catalog.py render-kagent ci-summary@0.1.0 | ./lab/sandbox kubectl apply -f -
```

The lab adapter maps the description and system prompt to an AgentTemplate, appends the pinned skill body, and uses `--model-config`, `--harness` and `--namespace` for deployment bindings. A versioned Agent references the template and harness. Both Kubernetes resources carry the package and definition digests as annotations. The example requests zero external tools. The adapter rejects unimplemented Agent Spec fields, model bindings and tool lists before printing manifests. Model authentication and endpoints stay in the deployment environment. This renderer targets the development sandbox. A production core must authorize imports and promotions server-side.

## Create a revision or exchange it

1. Copy the example directory under a new name and version, or copy an existing revision to its next version. Keep the manifest name and Agent Spec `id` aligned. Record the owning team, stage and searchable tasks.
2. Edit the definition and procedures. Each skill has a name, description and Markdown body. For this adapter, `delivery: system-prompt` includes its instructions at session creation. Record a separate behavioral check to establish whether the model followed those instructions.
3. Run `sha256sum` on each asset and update its manifest reference. Run `verify` and inspect the rendered manifests. A digest establishes content integrity relative to the manifest. Author identity and release approval require a trusted, signed or reviewed manifest.
4. Share the complete version directory through the channel your team uses. To try an export locally, copy the directory with its name and version hierarchy and verify the copy independently.

```sh
destination=$(mktemp -d)
mkdir -p "$destination/ci-summary"
cp -R catalog/ci-summary/0.1.0 "$destination/ci-summary/"
python3 tools/catalog.py --catalog "$destination" verify
python3 tools/catalog.py --catalog "$destination" list
```

The artifact travels as ordinary files. A shared application can import the same bytes, index the components and provide reverse lookups by skill or tool revision. The schema accepts draft, in-review, approved and retired as curation labels. The reference CLI treats those labels as metadata. Stage transitions, reviewer identity and permission enforcement belong to the proposed core. [Control-plane design](architecture.md)
