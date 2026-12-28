# Read a finished public OBS build

A developer reviewing a package change can ask whether a returned **finished job** matches the expected source. The [Python handlers](../workspace/hybridteam_workspace/obs_mcp.py) supply one [MCP tool](https://modelcontextprotocol.io/specification/2025-11-25/server/tools), `read_obs_build_result`. A host supplies the MCP session, caller identity and current permission check. The handlers run in process. Installing Studio does not start a new MCP server or change an agent's grants.

## Request and scope

`tools_list()` returns the `tools/list` result. Pass the following `tools/call` parameters to `call_tool(params, authorize=check)`. Only the tool name and arguments belong in this object. Keep transport metadata and authentication in the host.

```json
{
  "name": "read_obs_build_result",
  "arguments": {
    "project": "openSUSE:Factory",
    "package": "coreutils",
    "repository": "standard",
    "architecture": "x86_64",
    "sourceRevision": "97080145501f45fc8ba97c4b9d9a6a5d"
  }
}
```

Use the OBS build input `srcmd5` for `sourceRevision`. The package's numerical `rev`, a Git commit and the digest of an unexpanded link can describe different inputs. Treat the OBS value as an identifier. A separate supply-chain check is needed for artifact integrity. [OBS source and link revisions](https://github.com/SUSE/open-build-service-api/blob/main/obs_links.org)

- The handler checks all five fields and calls `check(name, arguments, descriptor)` before any OBS request. The host must match the authenticated caller, operation, descriptor, fixed destination and exact arguments against an active reviewed grant every time. Missing, failed or non-`True` decisions stop the read. The discovery hint alone grants nothing.
- With permission, the client makes one anonymous HTTPS GET to `api.opensuse.org/public/build/openSUSE:Factory/{repository}/{architecture}/_jobhistory` with `package` and `limit=2`. It ignores proxy environment settings, sends no caller credentials and follows no redirects. The caller cannot change the host or project. IBS, alternate projects, multi-flavor names and build or publication actions are outside the pilot.
- The [OBS job history API](https://github.com/openSUSE/open-build-service/blob/master/src/api/public/apidocs/paths/build_project_name_repository_name_architecture_name_jobhistory.yaml) filters by package. The handler compares the source locally. It accepts at most two flat [job records](https://github.com/openSUSE/open-build-service/blob/master/src/api/public/apidocs/components/schemas/job_history_list.yaml) in a 16 KiB XML response. It uses the greatest returned `endtime`, rejects ties and requires an exact source match. It never falls back to an older matching success.

## Read the receipt

One text block contains JSON. For example, the public sample above yielded the following observation. An updated history may yield a different job or `unknown`.

```json
{
  "evidence": "finished_job",
  "finishedAtUnix": 1796661331,
  "status": "succeeded",
  "target": {
    "architecture": "x86_64",
    "package": "coreutils",
    "project": "openSUSE:Factory",
    "repository": "standard",
    "sourceRevision": "97080145501f45fc8ba97c4b9d9a6a5d"
  }
}
```

The finished code is `succeeded`, `failed` or `unchanged`. All three are valid observations with `isError=false`. The receipt omits worker details, free text, response bodies and credentials. A job can have finished while a new one is queued. A historical observation cannot establish the current state, a published binary or human acceptance.

An unsuccessful read yields `isError=true` with `status=unknown` and a bounded reason. Check the request for `invalid_request`, the active grant for `denied`, transport and service health for `unavailable`, or the evidence for `unverified_history`. For `revision_mismatch`, confirm the intended revision before making a new plan. Never silently switch to the observed revision.

## Offline rehearsal

From the repository root with the existing Studio dependencies, run the following command.

```sh
cd workspace
python -B -m unittest discover -s tests -p test_obs_mcp.py -v
```

The [tests](../workspace/tests/test_obs_mcp.py) use `httpx.MockTransport` with synthetic history. They check the exact destination, denial without a request, revocation on reuse, error handling, stale and ambiguous records, and omission of worker details.
