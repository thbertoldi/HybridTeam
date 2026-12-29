# Clear to Humans Studio

The standalone client gives developers a place to describe a task, answer the elicitor, confirm the brief, inspect the proposed agent and evaluate a managed run. Open **Task studio** on the lab workstation and sign in with a local Rancher project account. The same task opens in the Rancher extension through **Open in Rancher**. The extension provides **Open in Task Studio** when its configured cluster and namespace match the selected project. [Task studio](http://127.0.0.1:18471/#/studio) · [Architecture and execution](../docs/architecture.md)

For a local package with the compiled UI and API, see [Run the Studio package](../docs/studio-package.md). The anonymous preview works offline. A configured Studio uses the same project settings as the source checkout.

## Walkthrough

1. Open **Task studio** to continue a project task or start a new one. The conversation and the editable outcome, context, constraints and acceptance criteria come from the project controller.
2. Confirm the outcome, materials, project constraints and acceptance criteria. You can request a compatible executor or additional skills and rebuild the proposal. Follow its component links to inspect their catalog records. **Planned revision** carries the component settings captured in the task. **Run in Substrate** submits the confirmed task to the existing controller. Inspect the checks, observed tool calls and original output before entering an owner assessment.
3. In **Connections**, select an approved activity source or an operator-provisioned local Git checkout. Choose **Sync now**. **Activity** lists commits, issues and change requests. **Draft task** opens an editable request with its source attached. Creating the task preserves that link.
4. In **Automations**, save a draft for one of your completed tasks or an enabled connection. **Authorize & enable** creates an expiring, cluster-scoped Rancher key for the signed-in owner. A timer occurrence appears in the history with a link to the resulting task. **Pause schedule** stops new occurrences and revokes the key. The saved lab example is paused after its timed run.

### Review a delivery

Open a completed task and select an acceptance criterion. **Result** shows the agent's work. **Criterion attachments** holds screenshots, flows, test observations or measurements from the owner. **Run checks** and **Sources** expose the runtime's observations and the original receipt. Read [Review a delivery in Task Studio](../docs/delivery-evidence.md) for the supported formats, a disposable local project and the review permissions.

## Components and trust boundaries

Vue 3 renders the task studio, catalog, access and integration views. FastAPI serves the built assets and a same-origin API. The browser carries an opaque HTTP-only session cookie. The backend checks Rancher TLS against the lab CA and uses the signed-in user's identity at the downstream Kubernetes API. This release supports Rancher local accounts. The server runs once per project and namespace. Its SQLite database holds connection metadata, imported activity, schedule contracts, occurrence history and owner attachments. Browser sessions and delegated credentials are encrypted with a locally protected key. A Kubernetes authorization review checks the virtual permission to manage connections in this namespace on each configuration change or scheduled sync. [Connection manager role](lab/connection-manager.yaml) · [Project API client](hybridteam_workspace/rancher.py)

A repeat captures the source task UID, confirmed brief, requirements and plan fingerprint. The scheduler submits a new task under its owner's delegated identity, in the existing project, and asks the project controller to replan. It dispatches only if the resulting fingerprint still matches. The controller rechecks the effective runtime and destination access. A changed configuration needs review. Kubernetes continues to own execution, runtime receipts and evaluation. A timer never evaluates the delivery or approves a Case. [Scheduler](hybridteam_workspace/automation.py) · [Task controller](../charts/hybridteam-catalog/files/workflow.py)

The timer runs inside one server process. SQLite preserves occurrences through a restart. A unique key per schedule and time slot and a deterministic task name make retries idempotent. Only one occurrence per rule can be in progress. After downtime, a rule processes the most recent due interval. Credentials last up to 14 days, subject to the server's TTL. The owner can renew by pausing and authorizing again. A paused occurrence can still link to a task already dispatched before the pause.

## Activity and attribution

**Open a draft directly.** In **Activity → Draft from a synced item**, paste a GitHub, GitLab, Gitea, Forgejo or Jira HTTPS link, a Jira key such as `ENG-17`, or at least seven characters of a Git commit SHA. Choose the connection if several imports match. Review the editable text and select **Start a task**. The task links back to its original activity, including records outside the latest 250.

The lookup searches this project's saved imports from active connections. It never fetches the pasted URL or triggers execution. If the item is missing, a connection manager can sync the source first. Opening a new task from an import checks the source binding again. Pausing a connection preserves existing history.

| Provider | What the connector reads | Project identifier |
| --- | --- | --- |
| Local Git | Commit subject, body, time, SHA and the revision's Git note under `refs/notes/hybridteam` | An operator-registered checkout alias and optional branch |
| GitHub | Commits, issues and pull requests | `owner/repository` |
| GitLab | Commits, issues and merge requests | `group/project` or a subgroup path |
| [Gitea and Forgejo](#gitea-and-forgejo) | Commits, issues and pull requests | An allowlisted `owner/repository` |
| Jira Cloud | Issue key, summary, description and updated time from JQL search | Public `tenant/KEY` or an allowlisted key on a registered site |

Each sync reads at most 50 records per provider endpoint. Repeated syncs update existing records. A schedule can run the sync while the browser is closed. Repository services supply commit messages and issue or change-request bodies. Local Git also reads notes. Activity is visible to project task readers. Connect a private source only within the intended project. [GitHub REST](https://docs.github.com/en/rest/issues/issues#list-repository-issues) · [GitLab commits](https://docs.gitlab.com/api/commits/) · [Jira enhanced JQL search](https://developer.atlassian.com/cloud/jira/platform/rest/v3/api-group-issue-search/)

A line such as `HybridTeam-Run: ht-…` supplies an explicit reference. A match requires the full execution ID on a task in the current project with a recorded Substrate task ID. The record links to the selected profile and names the runtime agent. An unmatched reference or an ordinary commit stays visible without an attribution. The reference associates two records. Establishing who produced a change would also require provenance for the commit itself. In the lab, a **synthetic** Git note links the demonstration commit to an actual attached-report execution.

### Connect a reviewed activity source

1. A deployment operator registers the trusted site alias and its permitted projects. The **Project provider** in the catalog editor lists the aliases available to this workspace. A private Jira connection can use the site configuration below.
2. In **Catalog → Register component**, choose **Activity source**. For the example below, choose site `engineering-jira`, project `ENG` and an empty branch. Save the versioned component and have an authorized human review the exact generation.
3. In **Connections**, choose the provider, select the approved source and give the connection a name. The site, project and branch come from the revision. Choose **Sync now**, open an issue in **Activity** and select **Draft task**. The developer can edit the imported title and description before submitting. If the item changes, compare both imports and select **Use current revision** to keep your edits. If the connection is paused, select **Refresh source** after it resumes. [Source review, retries and the local browser rehearsal](../docs/task-inputs-check.md)
4. If the integration changes, review its new generation. On the connection, select **Use** for that revision to authorize future syncs against the same destination. A schedule captures the revision authorized by its owner. To use a different revision on a timer, create a schedule for the newly bound connection.

The connection records the catalog name, UID, generation and version. Sync checks the enforcing review policy, human approval and destination scope before calling the provider and checks the revision again before storing results. Disabling, rejecting or replacing a bound entry blocks new imports. Already imported activities retain their identity. Existing connections created before catalog binding and operator-provisioned local Git checkouts remain usable. A manager can adopt a matching reviewed integration on an existing connection. New remote connections require a reviewed source. [Connector](hybridteam_workspace/sources.py) · [Jira source integration tests](tests/test_catalog_sources.py)

### Gitea and Forgejo

In managed Studio, add a site to the `sites` array in the server's `HT_SOURCES` file. Use `"kind": "gitea"` for [Gitea](https://docs.gitea.com/development/api-usage/) or `"kind": "forgejo"` for [Forgejo](https://forgejo.org/docs/latest/user/api/usage/). Both require an explicit repository allowlist, even for anonymous reads.

```json
{
  "id": "team-forge",
  "name": "Team Forgejo",
  "kind": "forgejo",
  "base": "https://forge.example.org/api/v1",
  "projects": {"team/library": {}}
}
```

Use the HTTPS origin or the API base ending in `/api/v1`, including any installation prefix. Keep credentials, queries and fragments out of the URL. If authentication is required, set `tokenEnv` to the **name** of a server environment variable holding a read-only token. Studio sends it only in the authorization header and refuses redirects. Give each installation a stable site ID.

Restart Studio to load the site. Register `team-forge` and `team/library` as an [activity source](#connect-a-reviewed-activity-source). After review, select the revision in **Connections**, sync and open **Activity**. The optional branch filters commits. Issues and pull requests cover the repository, including closed items. You can import an issue even before the first commit. For example, paste `https://forge.example.org/team/library/issues/7` to draft a request from issue 7.

Studio builds source links from the configured site, repository and item number or SHA. A resync updates the same item within that connection. The task keeps the item's ID, connection and [import revision](../docs/task-inputs-check.md), even when you edit the request. A source link or run reference alone cannot establish delivery. The connector never writes to a repository or runs work there. The local Codex pilot remains limited to its configured GitHub source.

Run the [synthetic HTTP tests](tests/test_forge_intake.py) without a cluster or provider account from `workspace/` with `PYTHONPATH=tests .venv/bin/python -B -m unittest test_forge_intake`.

## Run a Studio for an existing project

Use a checkout that includes `workspace/`, Python 3.12 or later, uv, Node.js 22.12 or later and npm. The target project needs the HybridTeam Blueprint, a reachable Rancher HTTPS endpoint, and a local Rancher account with access to its namespace. The Factory guide describes the cluster-side prerequisites. [Install the project](../deploy/ai-factory/README.md)

From the repository root, build the browser client and install the locked backend dependencies.

```sh
cd workspace
uv sync --frozen --no-install-project
npm --prefix ui ci
npm --prefix ui run build
```

Set your Rancher URL, downstream cluster ID and namespace. If Rancher uses a private CA, also export `HT_RANCHER_CA` with the path to its CA certificate. Choose a private directory for this project. Keep its key across restarts so existing sessions and schedule credentials can be decrypted.

```sh
export HT_RANCHER_API=https://rancher.example.org
export HT_CLUSTER=c-your-cluster HT_NAMESPACE=your-project
export HT_ORIGIN=http://127.0.0.1:18471
export HT_DATA="${XDG_DATA_HOME:-$HOME/.local/share}/hybridteam/$HT_CLUSTER/$HT_NAMESPACE"
umask 077
mkdir -p "$HT_DATA"
export HT_SOURCES="$HT_DATA/sources.json"
test -e "$HT_SOURCES" || printf '%s\n' '{"sites":[]}' > "$HT_SOURCES"
test -e "$HT_DATA/workspace.key" || .venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())' > "$HT_DATA/workspace.key"
read -r HT_WORKSPACE_KEY < "$HT_DATA/workspace.key"
export HT_WORKSPACE_KEY
.venv/bin/uvicorn hybridteam_workspace.app:create_app --factory --host 127.0.0.1 --port 18471 --no-access-log
```

Open the configured Studio origin and sign in. **Catalog** and **Task studio** read the project's cluster records. The new Studio starts with an empty activity inbox and schedule database. A connector can be provisioned later. Open **Project → Usage metrics** to explore retained executor runs and follow each one back to its task. [Usage metrics in the local lab](http://127.0.0.1:18471/#/usage) · [Project capabilities](../docs/capabilities.md) · [Read execution metrics](../docs/usage.md)

## Install or restart in this lab

Run `./workspace/lab/setup` from the project root after the Rancher/AI Factory lab is available. Setup uses Python 3.12+, uv, Node with npm, systemd user services, the lab kubeconfig and its existing presenter identity. It builds the Vue client, prepares an isolated Git fixture, binds the new project-scoped connection-manager permission to that presenter and starts the loopback user service. The workstation serves this client. The Blueprint and Substrate workloads stay on their existing clusters. To restart the client alone, run `systemctl --user restart hw26-hybridteam-workspace.service`.

By default the configuration, database, key and example checkout reside under `~/.local/share/hackweek-26-agents/workspace-demo/`. The lab setup preserves existing source settings and encryption keys. To register a private source, add an operator-approved entry to `sources.json`, allowlist the projects and supply the credential through the service environment, then restart the workspace. This entry registers one Jira project.

```json
{
  "id": "engineering-jira",
  "name": "Engineering Jira",
  "kind": "jira",
  "base": "https://your-tenant.atlassian.net",
  "projects": {"ENG": {}},
  "email": "integration-account@example.com",
  "tokenEnv": "ENGINEERING_JIRA_READ_TOKEN"
}
```

The example belongs inside the file's `sites` array. GitHub and GitLab use the same `projects` and `tokenEnv` fields with their respective HTTPS API base URLs. Provider credentials stay on the server. All connectors issue read requests. To run the regression suite, use `cd workspace && .venv/bin/python -m unittest discover -s tests`. [Connector implementations](hybridteam_workspace/sources.py)

## Find your next action

Select **Task studio → My actions**. Filter by the next action and open the task to make a decision. Opening the task sends no reply, execution request or evaluation. **Mine** and **All** include work without a pending action. The queue uses the signed-in owner's identity and project-wide task list, get and patch permissions at session load. A grant limited to a specific task may allow direct access without a project-wide queue. The destination checks the caller's permissions on each operation.

A pending update cannot enter the queue until the controller observes the current generation. A ready plan can be reviewed. A completed or failed task with a receipt and no assessment can be evaluated. Once the owner accepts an eligible engineering delivery, a project curator can [preview an unsigned Case](../docs/case-draft.md).

## Connect the Rancher extension

For a browser check without credentials, build the Studio and install the Playwright dependencies in `tests/rancher-ui`. Run `node --test workspace/lab/check-*.cjs` from the repository root. These synthetic exercises cover task discovery, a work item, an editable brief, Case suggestion and draft, elapsed time, usage, evidence and evaluation. The delivery review check starts the local API with `workspace/.venv/bin/python` or `STUDIO_PYTHON`. Set `CHROMIUM_EXECUTABLE_PATH` for an existing browser or `HT_STUDIO_DIST` for an alternate build directory.

Configure the extension chart with the studio origin, downstream Rancher cluster ID and project namespace. All three settings must match before the extension offers a task link. Use HTTPS for a hosted workspace. The development service accepts HTTP on loopback. Both clients authenticate the person independently.

```yaml
workspace:
  origin: http://127.0.0.1:18471
  cluster: c-42dx9
  namespace: hybridteam-demo
```

In the lab, the chart is rendered with Helm and applied to the existing management-cluster installation of `hybridteam` in `cattle-ui-plugin-system`. In Cluster Explorer, select exactly `hybridteam-demo` in the namespace menu. [Rancher chart](../charts/hybridteam-rancher)

The live browser rehearsal signs in to both interfaces and creates a **new task** from the Git example on each invocation. It checks the installed Factory workload, clarification, the confirmed brief, the Substrate receipt, matching task UIDs on both navigation paths and the paused timer. Run `node workspace/lab/rehearse.cjs` using the Playwright dependency from `tests/rancher-ui`. Set `PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH` to use an installed Chromium binary. The rehearsal uses the dedicated presenter, writes a receipt named after the new task under the private `workspace-demo/` directory and also updates `roundtrip-receipt.json`. It reads the paused CI timer example from the first walkthrough.
