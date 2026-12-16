# Can Task Studio reach the same project without Rancher?

**Proposal for an interactive pilot.** Keep the [Factory Blueprint](../deploy/ai-factory/README.md), controller, admission policies and runtime fixed. Separate credential issuance and the project endpoint from the existing Kubernetes calls. Keep Rancher as the reference path. Direct access is an offline experiment only.

```text
Browser ── opaque session ── Studio API
                              │
                 configured access adapter
                 ├─ current    Rancher local login + cluster proxy
                 └─ proposed   independent user sign-in + direct API
                              │
                   one Kubernetes client
                   acting as the signed-in person
                              │
                identity → RBAC → project resources + admission
                              │
                    same controller and receipts
```

At startup, [app.py](../workspace/hybridteam_workspace/app.py) would receive a project target (HTTPS origin, CA, API prefix, namespace, storage scope, optional console URL) and a credential adapter (`login`, `logout`, optional `delegate` and `revoke`). Share the [client's](../workspace/hybridteam_workspace/rancher.py) bearer transport, cookie stripping, `who`, `permitted` and resource operations. Select one path per deployment. A denial must never trigger fallback to the other path.

| Area | Current Rancher path | Direct Kubernetes proposal |
| --- | --- | --- |
| Identity | Local login at `/v3-public/localProviders/local?action=login`. The backend stores an encrypted bearer behind an eight-hour HttpOnly session. Logout removes the session and attempts `/v3/tokens?action=logout`. | **Change.** Require a per-person credential accepted by the target API. Bound the session by credential expiry. Recheck identity on renewal and invalidate changed subjects. **Human decision** on issuer, subject/group mapping and revocation guarantees. |
| Project | `HT_CLUSTER` and `HT_NAMESPACE` fix the destination under `/k8s/clusters/{cluster}/apis`. [SQLite](../workspace/hybridteam_workspace/store.py) checks public Rancher URL, cluster and namespace on open. | **Change.** Use the configured API server's `/apis` with its own trust root. Isolate state per cluster, namespace and identity authority. **Human decision** on persistence and migration. Never reuse an old session or scheduled key across targets. |
| Access | `SelfSubjectReview` supplies the authenticated, non-`system:` username. Login requires `list` on tasks or catalog via `SelfSubjectAccessReview`. | **Keep.** The API server authorizes each request. [Access](../workspace/hybridteam_workspace/permissions.py) edits only named project RoleBindings with matching role references and individual users. Check the separate virtual `manage` verb on `workspace.hybridteam.local/connections`. |
| Tasks and catalog | The caller reads and writes namespaced EngineeringTasks and CatalogEntries. Studio checks ownership and revision. Kubernetes enforces [owner admission](../charts/hybridteam-catalog/templates/workflow.yaml). | **Keep.** Use the same UID and resource version checks, source pins and receipt views. Preserve named [runtime binding reads](../workspace/hybridteam_workspace/catalog_runtime.py) in the referenced namespace and [policy and binding reads](../workspace/hybridteam_workspace/review.py) for component review. |
| Links | [Studio](../workspace/ui/src/App.vue) and [task detail](../workspace/ui/src/TaskDetail.vue) use `session.rancher` for `/dashboard/c/{cluster}/hybridteam/tasks?task=…`. The [extension](../workspace/README.md#connect-the-rancher-extension) links back for its configured project. | **Keep** `#/task/{name}`. Omit console links when unavailable. Adapt sign-in, access, binding and error messages. |
| Case review | Studio previews unsigned Cases. Rancher hosts Case approval. Studio's [component review](../workspace/hybridteam_workspace/catalog.py) checks a separate policy. | **Blocked in Studio.** A reviewer needs separate `catalogentries/status` rights and a way to record [human review of the current Case generation](../charts/hybridteam-catalog/templates/case-reviews.yaml). |
| [Schedules](../workspace/hybridteam_workspace/automation.py) | `POST /v3/tokens` issues a separate cluster key with a checked lifetime of up to 14 days. Each tick checks expiry and owner. A 401/403 disables the rule and clears the credential. Pause attempts `DELETE /v3/tokens/{id}`. Logout alone leaves schedules enabled. | **Blocked.** Disable authorization, manual runs and background ticks until delegation supports a bounded lifetime, owner and target checks, permission changes and verifiable revocation. **Human decision** on unattended access and its lifetime. |

An identical display name cannot establish continuity. If a new issuer changes the Kubernetes username, existing task owners, role assignments and reviewer attribution need explicit reconciliation. Reject identity headers, shared accounts and broad impersonation grants.

## Reproduce the offline comparison

With the workspace Python dependencies available, run from the repository root.

```sh
cd workspace
KUBECONFIG=/dev/null TMPDIR=/tmp python -m unittest discover -s tests -p 'test_standalone_trial.py' -v
```

The [trial](../workspace/tests/test_standalone_trial.py) substitutes distinct pre-issued credentials and an in-memory HTTP transport. Real Studio routes create the same task in two fresh synthetic projects. The test compares access, catalog, ownership and a supplied receipt. Permission to edit one skill leaves review denied. Both paths reject another namespace, a system identity, revoked rights (403) and an invalidated credential (401). A queued proxy sync loses its connection right before the tick and stops without contacting a source.

**Still to prove.** The fixture supplies the same effective username and fills the current Rancher configuration fields. Independent startup and sign-in, TLS, live RBAC and admission, execution and Case approval remain untested. After the human decisions above, repeat the comparison in isolation with Rancher unreachable on the direct path. Verify ownership, review, revocation latency and actual receipts before claiming parity.
