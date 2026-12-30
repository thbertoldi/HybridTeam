# Audit Python and npm dependencies

The [build workflow](../.github/workflows/product.yml) calls the [dependency audit](../.github/workflows/dependency-audit.yml) before installing packages on pull requests, pushes to main and release tags. A daily run at 05:37 UTC checks the default branch for newly published advisories. The audit also supports manual runs. It needs read access to repository contents. Configure branch protection to require the dependency check before merging.

## Run locally

From the checkout root on Linux x86-64, use Git and Python 3.12 or newer. The tests run offline with the standard library.

```bash
python3 -I -S tests/test_dependency_audit.py
python3 -I -S tools/dependency_audit.py
```

The default run downloads the pinned [OSV-Scanner release](https://github.com/google/osv-scanner/releases/tag/v2.8.1) and two [OSV database archives](https://google.github.io/osv-scanner/usage/offline-mode/). Allow roughly 330 MB per run, which grows with the feeds. Only those public resources are requested. Package matching runs offline on isolated copies of the locks without installing packages, running install hooks or sending dependency names to a query service.

To reuse a verified download locally, keep it in a private directory outside the repository and preserve file timestamps. Use a fresh directory when refreshing it.

```bash
private=$(mktemp -d)
python3 -I -S tools/dependency_audit.py --save-cache "$private/osv"
python3 -I -S tools/dependency_audit.py --offline "$private/osv"
```

## Interpret the result

| Exit | Meaning | Response |
| --- | --- | --- |
| 0 | The scanner checked every expected package against its ecosystem's OSV archive and reported no known findings. | Continue with the build checks. |
| 1 | At least one affected version, including any [OpenSSF malicious package report](https://github.com/ossf/malicious-packages). All severities block. | Use the advisory link and source lock in the Actions summary. Remove or update the package, regenerate the lock and rerun. |
| 2 | A policy check failed or coverage was incomplete. | Inspect the failing step. Restore missing inputs or refresh the scanner and feeds before retrying. |

For a malware alert, stop using the affected version and investigate previous installations, build jobs and released artifacts. If it ran with access to credentials, follow the incident response process for those credentials. A clean result only covers published records. A new compromise, a forged script flag or harmful code inside a dependency can escape metadata checks. Build and test jobs still execute code.

## Review changes

The [policy](../tools/dependency_audit.py) checks these five lockfiles, including optional, development, test and platform-specific packages present in them. It counts each ecosystem, package and version once per lock. A package shared across two locks counts twice.

| Input | Required checks |
| --- | --- |
| [Studio](../workspace/uv.lock) | Match project declarations and development groups to lock metadata. Require PyPI registry sources, wheel records and SHA-256 hashes. The build uses uv to check resolution. |
| [Retrieval service](../deploy/retrieval/requirements.lock) and [retrieval lab](../workspace/lab/retrieval/requirements.txt) | Match exact direct pins in each adjacent `requirements.in` to its compiled file, including the lab binary extra. Require SHA-256 hashes on every resolved pin. |
| [Studio UI](../workspace/ui/package-lock.json) and [Rancher tests](../tests/rancher-ui/package-lock.json) | Match exact direct pins, npm registry URLs and SHA-512 integrity. Review root scripts and the full set of [install-script flags](https://docs.npmjs.com/cli/v11/configuring-npm/package-lock-json/), versions and digests. Keep `npm ci --ignore-scripts` in builds. |

When a script changes, inspect the package source and release provenance before changing `SCRIPTS` or `INSTALL_SCRIPTS`. Review changes to audit code, workflow pins and lockfiles together. The scanner SHA-256 is pinned in code. Check upstream [release provenance](https://google.github.io/osv-scanner/installation/) before replacing it.

The check rejects unregistered tracked manifests matching its filename rules, missing or linked inputs, stale archives older than 48 hours, invalid ZIP checksums and missing MAL or GHSA records. It compares every expected package coordinate with the scanner report for that lock. A scanner error blocks the build even if a partial report exists. CI always fetches fresh data.

[Dependabot](../.github/dependabot.yml) checks GitHub Actions, uv, pip and npm weekly. Review each update and regenerate compiled requirements when inputs change. Check the [repository security settings](https://docs.github.com/en/code-security/reference/supply-chain-security/supported-ecosystems-and-repositories) for Dependabot alerts and security updates separately. The audit reads the service's custom `requirements.lock` directly, independently of Dependabot support for that filename.

To refresh compiled files for Python 3.12, constrain the lab to Studio's exported versions. Review transitive changes and run the audit again.

```bash
set -eu
tmp=$(mktemp -d)
uv export --locked --no-dev --no-emit-project --directory workspace --format requirements.txt > "$tmp/studio.txt"
uv pip compile --python-version 3.12 --only-binary :all: --generate-hashes --no-header --no-annotate \
  deploy/retrieval/requirements.in -o deploy/retrieval/requirements.lock
uv pip compile --python-version 3.12 --only-binary :all: --generate-hashes --no-header --no-annotate \
  -c "$tmp/studio.txt" workspace/lab/retrieval/requirements.in -o workspace/lab/retrieval/requirements.txt
python3 -I -S tools/dependency_audit.py
```
