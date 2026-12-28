# Limit a public OBS read to one reviewed target

The [authorization callback](../workspace/hybridteam_workspace/operation_grants.py) answers a narrow question. May this signed-in project user still use this MCP tool for the exact build input in the plan? The pilot supports `read_obs_build_result` for `openSUSE:Factory`. It does not grant access to IBS or allow starting a build, submitting a change or publishing a package.

## Review the proposed access

Use the existing [project catalog](catalog.md) to represent three components. The examples use synthetic names. The catalog identifiers and human decisions belong to the same project namespace.

| Entry | Fields for this pilot |
| --- | --- |
| MCP gateway · `Integration` | Record the trusted MCP application's HTTPS endpoint and Streamable HTTP transport. This in-process trial uses no credential reference or runtime binding. |
| Destination permission · `Permission` | `permission_settings(principal, namespace, arguments)` scopes `get` on `obs-build-result` to one identity, workspace namespace and exact selection. Review the compact JSON in `resourceName`. It contains the OBS project, package, repository, architecture and source revision. |
| MCP operation · `Tool` | Select the gateway and permission and pin their catalog versions. Use operation `read_obs_build_result` and destination `https://api.opensuse.org`. Set the artifact reference to `tool_reference(tool)` from the reviewed descriptor. |

The MCP endpoint identifies the application that offers the tool. The public OBS host identifies the service it reads. A trusted caller obtains the descriptor from [MCP tool discovery](https://modelcontextprotocol.io/specification/2025-11-25/server/tools). Review the entire descriptor, including the schema, before approving its digest. The pin uses SHA-256 over sorted, compact JSON from Python with ASCII escaping. Changing even a description requires a new pin. The OBS `sourceRevision` is a build input identifier. It has a separate purpose from the descriptor digest.

## Plan and check again

The trusted provider must obtain a fresh authenticated principal, project membership, the configured gateway endpoint, current [review policy status](../workspace/hybridteam_workspace/review.py) and raw namespaced `CatalogEntry` objects keyed by name. Return `OperationContext` on each call. Raise if the session expires, the project cannot be verified or the catalog listing is incomplete. Keep the provider and the descriptor under the adapter's control. A caller-supplied catalog, cached claim or identity embedded in tool arguments cannot establish authority.

```python
from hybridteam_workspace.operation_grants import make_authorizer

authorize = make_authorizer(
    read_current, tool_entry="result", arguments=planned_arguments, tool=reviewed_tool
)
# The adapter must invoke this immediately before each read.
if authorize(name, actual_arguments, current_tool) is not True:
    raise PermissionError("Review this operation again.")
```

Planning raises `PermissionError` when the provider fails or any review, link or scope is invalid. The callback returns `False` on a dispatch failure. It reuses the project's [component eligibility checks](../charts/hybridteam-catalog/files/component_review.py). Each record must be enabled and approved for its own current generation. The callback compares a digest of the three full records to the planned digest. A same-name replacement, a new review, a resource version change or a changed specification requires a fresh plan. Unrelated catalog entries stay out of that digest.

## Verify locally

From the repository root with the locked workspace environment installed, run

```sh
(cd workspace && .venv/bin/python -B -m unittest discover -s tests -p test_operation_grants.py -v)
```

The [fixture](../workspace/tests/test_operation_grants.py) builds all three records through Studio registration code and supplies synthetic decisions. The tests cover a valid read, missing records, revoked grants, disabled components, changed identities, replacements, changed targets and descriptor drift. They use no network connection or real project approval.

This is an in-process check, scoped to one trusted provider. It does not authenticate a user, issue a token, verify a live gateway, check remote OBS credentials or lock a record during the subsequent HTTP read. A deployment still needs [transport authorization](https://modelcontextprotocol.io/specification/2025-11-25/basic/authorization), enforcement at the destination and a trusted live context source. Revoking a grant blocks the next successfully refreshed check. A read already in flight may complete.
