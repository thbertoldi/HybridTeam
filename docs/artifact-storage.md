# Store and expire delivery captures

[Studio](delivery-evidence.md) can keep the before and after PNGs from screenshots and lab reports in the project database or a private S3-compatible bucket. The same setting applies to the [Evidence Runner](evidence-runner.md) and the [local pilot](studio-codex.md). Give each project a separate database and a dedicated bucket or equivalent access boundary. Keep both private.

| Mode | Where new PNG bytes go | Retention |
| --- | --- | --- |
| Default, `HT_ARTIFACT_STORE=sqlite` | SQLite alongside the receipt | Indefinite unless you set `HT_ARTIFACT_RETENTION_DAYS` |
| `HT_ARTIFACT_STORE=s3` | Two private objects. Both SQLite PNG columns stay NULL. | Set `HT_ARTIFACT_RETENTION_DAYS` and a bucket lifecycle rule |

SQLite keeps the titles, observations, actor, image dimensions, SHA-256 hashes and review references in both modes. The policy covers captured images only. Task text, document results, test observations, local execution files, logs and backups have separate retention requirements.

## Configure S3

1. Use a dedicated **unversioned** bucket with public access disabled, encryption at rest, a storage quota and the lifecycle rule below. Use a restricted service identity for Studio and the runner with `GetObject` and `PutObject` under `hybridteam/v1/`. Give the cleanup identity `DeleteObject` there. Studio needs no bucket administration privileges.
2. From the checkout run `uv sync --locked --extra s3 --directory workspace`. Keep the extra enabled on subsequent syncs. The Studio preview package includes these dependencies.
3. Configure the same settings for every writer and reader. For example, for Garage over TLS set the following non-secret values.

```sh
export HT_ARTIFACT_STORE=s3
export HT_ARTIFACT_RETENTION_DAYS=30
export HT_ARTIFACT_S3_ENDPOINT=https://objects.example.org
export HT_ARTIFACT_S3_BUCKET=studio-project-captures
export HT_ARTIFACT_S3_REGION=garage
```

4. Inject `HT_ARTIFACT_S3_ACCESS_KEY_ID` and `HT_ARTIFACT_S3_SECRET_ACCESS_KEY` from your secret manager. For temporary credentials also supply `HT_ARTIFACT_S3_SESSION_TOKEN`. Restart the process when rotating these values. Keep them out of the repository, browser, task, worker environment and command line. Use `HT_ARTIFACT_S3_CA_BUNDLE` for a private certificate authority.
5. Restart Studio and run the smoke test on an isolated bucket before enabling project traffic.

Use the regional S3 API origin and the signing region configured on your server. Supply only the scheme, hostname and optional port. Studio uses Boto3, Signature V4, path-style requests, direct connections and certificate verification. Plain HTTP is limited to `127.0.0.1` and `[::1]` for isolated testing. For example, set the endpoint to `http://127.0.0.1:3900` for a local Garage node or `http://127.0.0.1:9000` for a local MinIO S3 listener. Check the actual region and port of your installation.

## Expiration and cleanup

Choose a positive integer from 1 to 3650 days. Each new pair gets an absolute deadline at ingestion in UTC epoch seconds. This deadline and the S3 destination fingerprint are covered by the item ID. Changing the setting affects future pairs only. Legacy inline images retain their original lifetime. Switching to S3 keeps those inline images readable without copying them.

At the deadline Studio marks the item `expired`, keeps `expiresAt`, disables the current review digest and returns HTTP 410 for the PNG. A recorded decision and its digest stay in the history. Evaluation, further attachments and pilot operations that require a verified delivery are blocked. Plan a fresh delivery when new evidence is required. Synchronize server clocks and set a retention window long enough for assessment and any intended reuse.

Schedule the cleanup command with the project's settings and cleanup identity. Run it once without `--apply` to inspect the count. For example, run the second command hourly from `workspace/` with `HT_DATA` pointing to the existing project or pilot state directory.

```sh
.venv/bin/python -m hybridteam_workspace.artifact_gc --data "$HT_DATA"
.venv/bin/python -m hybridteam_workspace.artifact_gc --data "$HT_DATA" --apply
```

The command rechecks each due receipt and its target. It clears the SQLite BLOBs or deletes the two exact object keys and retains the receipt. It never lists the bucket. Monitor the counts in `due`, `removed` and `failed`. A failed pair remains eligible for retry and produces a nonzero exit. Check the original endpoint, bucket, project scope, permissions and receipt integrity before retrying. Account separately for database journals, deleted pages, snapshots and backup copies.

Configure a bucket lifecycle rule **before** accepting uploads. A failed second upload or a rolled-back transaction can leave objects without a committed database row. Lifecycle covers these cases even if the database is lost. Merge a rule like this one into the bucket's existing policy with an administrator identity.

```json
{
  "ID": "studio-captures",
  "Status": "Enabled",
  "Filter": {"Prefix": "hybridteam/v1/"},
  "Expiration": {"Days": 30}
}
```

Use a lifecycle age at least as long as the longest outstanding deadline measured from ingestion. Extend it before increasing retention. Keep it long enough for older objects when reducing retention. Provider cleanup runs asynchronously. A versioned bucket can retain older bytes behind a delete marker. Check [S3 expiration semantics](https://docs.aws.amazon.com/AmazonS3/latest/userguide/lifecycle-expire-general-considerations.html), [Garage compatibility](https://garagehq.deuxfleurs.fr/documentation/reference-manual/s3-compatibility/) and [MinIO lifecycle settings](https://docs.min.io/aistor/administration/object-lifecycle-management/) for your installed service.

## Verify a disposable bucket

Use a separate test environment with the S3 settings above, a test bucket and permission to put, read and delete test objects. The smoke test uses a temporary SQLite project, a synthetic task with a random UID and a simulated Rancher adapter. It writes a real pair, checks both reads and empty SQLite BLOBs, simulates crossing the deadline, verifies assessment refusal, and deletes the test pair through the real cleanup path. It checks that both reads then report missing objects. Providers that return access denied for missing objects may require list permission on this test bucket for that last assertion.

```sh
cd workspace
HT_ARTIFACT_SMOKE=1 .venv/bin/python -B -m unittest discover -s tests -p test_artifact_storage.py -v
```

The smoke test does not wait for bucket lifecycle. Verify that rule independently in the provider and monitor actual expiration. The local pilot holds a SQLite transaction during attachment publication. Measure object-store latency and concurrent access before sizing a deployment.

## Access and recovery

Object keys use `hybridteam/v1/<project hash>/<item ID>/<before|after>.png`. The project hash covers the full Studio project scope. Use a dedicated bucket per independent local pilot because local instances share the same synthetic scope. The browser receives only the authenticated Studio route. The API checks current task access, the execution binding and ordered references before returning an image. It checks the bounded bytes against the receipt on each read and again before assessment.

- HTTP 404 can indicate an unreferenced, missing or changed image. HTTP 409 blocks assessment of incomplete or expired material. For HTTP 503, verify store connectivity, credentials, TLS and the original destination.
- A failed upload or failed read-back cannot publish the pair. Studio never falls back to inline copies of S3 images. Restore both the database and the original bucket from a consistent recovery point. Preserve the scope and endpoint when moving the service.
- A conditional task update can fail after storage. Those unpublished rows count toward the existing per-execution cap and follow their original image deadlines. An image hash establishes integrity against the stored receipt. It cannot establish who produced the depicted result.
