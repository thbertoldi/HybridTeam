# Agent packages

Store each package at `catalog/<name>/<version>/package.yaml`. The [manifest schema](../schemas/agent-package-v1alpha1.json) defines the owner, stage, task types, agent definition and skills. Each asset has a SHA-256 digest.

The Python CLI requires PyYAML and jsonschema. Run it from the repository root.

```sh
uv run tools/catalog.py list
uv run tools/catalog.py verify
uv run tools/catalog.py render-kagent NAME@VERSION --namespace PROJECT --model-config MODEL --harness HARNESS
```

The renderer outputs an AgentTemplate and an Agent. Model credentials stay in the target cluster. A package's stage is metadata. Kubernetes roles govern the catalog entry and its approval.
