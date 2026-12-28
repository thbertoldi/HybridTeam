# Review a public OBS build from Task Studio

Use this optional project API to inspect a finished build of one pinned openSUSE Factory package. The signed-in user first sees the target, then explicitly requests a read. The [OBS handler](obs-mcp.md) runs inside Studio. It sends only an anonymous request to `https://api.opensuse.org`. No Rancher credentials go to OBS. No cluster deployment, build, publication, IBS operation or agent dispatch is part of this read.

## Enable one project

Set `HT_OBS_MCP_GATEWAY` before starting a Studio project instance. Give it the exact trusted HTTPS endpoint recorded in the approved MCP gateway entry, such as `https://gateway.example/mcp`. Use an endpoint without credentials, a query or a fragment. Studio treats the endpoint as a binding to check. It never connects to that URL. The gateway and the public OBS origin must be distinct. Leave the variable unset to disable the feature. The local Codex pilot always disables it.

Follow the [operation grant procedure](operation-grants.md) for three enabled, reviewed components in the same project. Set the Tool reference to the digest of the local descriptor. Generate proposed permission settings for one explicit subject, workspace namespace and source revision. This example prints draft values without contacting any service or making a decision.

```sh
cd workspace
.venv/bin/python -B - <<'PY'
import json
from hybridteam_workspace.obs_mcp import tools_list
from hybridteam_workspace.operation_grants import permission_settings, tool_reference

target = {
    "project": "openSUSE:Factory",
    "package": "coreutils",
    "repository": "standard",
    "architecture": "x86_64",
    "sourceRevision": "97080145501f45fc8ba97c4b9d9a6a5d",
}
print(tool_reference(tools_list()["tools"][0]))
print(json.dumps(permission_settings("engineer", "engineering", target), indent=2))
PY
```

Replace the example with the authenticated downstream username, project namespace and intended build input. A display name may differ from the account identity. The sample revision may no longer match the latest finished job.

## Inspect before reading

`GET /api/catalog/registration` includes `obsReadEnabled`. This flag reports server configuration. Each request still needs an active session and current authorization. The two POSTs require the usual same-origin Studio request with its session cookie and `X-HybridTeam-Workspace: 1`. Use the selected Tool entry name in both paths.

1. Send `POST /api/catalog/{name}/obs-plan` with only the selected Tool's `uid`, `revision` and `generation`. Here `revision` is its Kubernetes resource version. Studio checks the live Rancher identity, the project component review guard and the caller's catalog. It derives the five target fields from the reviewed Permission. The response contains `planId`, `operation`, `destination` and `target`. There is no OBS request.
2. Inspect the exact package, repository, architecture, OBS project and input `sourceRevision`. To proceed, send `POST /api/catalog/{name}/obs-read` with the same three snapshot fields plus `planId`. Studio revalidates the current project state and the approved descriptor. The handler repeats the grant check immediately before one public GET. Neither endpoint accepts a caller-provided URL, operation, subject or build target.
3. On a matching job, inspect `status`, `target`, `finishedAtUnix` and `evidence` (`finished_job`). An unknown result contains only `status` and `reason`. Treat `revision_mismatch`, `unavailable` or `unverified_history` as missing evidence. A previous finished job cannot establish the current build state or prove publication.

A disabled route returns 404. Sign in again after 401. Check project permissions and current reviews after 403. On 409, reload the catalog and inspect a new preview. A malformed request returns 422. Failure at the final authorization check blocks OBS access.

## Scope and verification

The server binds each preview to its application instance, the session, the Tool name and the exact three reviewed records using a process-local [HMAC](https://docs.python.org/3.12/library/hmac.html). The plan ID grants no access on its own. It can be reused in the same session while those inputs stay current. Each read rechecks them. Restarting the process requires a new preview. Keep both requests on the same Studio instance for this pilot. A revocation cannot cancel an HTTP request already in flight.

Run the [isolated checks](../workspace/tests/test_obs_studio.py) from the repository root with `(cd workspace && .venv/bin/python -B -m unittest discover -s tests -p test_obs_studio.py -v)`. They exercise the application login, session cookie, origin checks, catalog review, changed grants, target mismatch and the last authorization check. Rancher and OBS respond through in-memory transports. A live gateway, remote identity provider and production tenancy remain separate integration work.
