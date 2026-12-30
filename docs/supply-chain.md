# Build, verify and release

The [product workflow](../.github/workflows/product.yml) runs for pull requests, changes on main, version tags, weekly rebuilds and manual runs. The [dependency audit](dependency-audit.md) also runs daily. Configure the branch rules to require the build before merging and restrict who can create release tags.

## Publication policy

- Review dependency version, publisher, source, lifecycle scripts and lockfile changes. A known malicious package or published advisory blocks the build. A clean scan cannot rule out malicious code or unpublished vulnerabilities.
- The read-only build consumes locked Python and JavaScript dependencies. Before running browser tools it checks both installed npm trees for [registry signatures and available attestations](https://docs.npmjs.com/cli/v11/commands/npm-audit/). Valid signatures establish origin and integrity within the registry trust model. Review package behavior separately. It runs controller, Studio, API, chart and browser tests. It renders the four charts, builds a source archive, a Studio package and a retrieval image for Linux amd64, and checks the image without network or added capabilities. It scans the source for secrets and scans the two distributions and the chart runtime images for vulnerabilities.
- The [inventory gate](../tools/check_inventory.py) checks representative components in each inventory. The [chart check](../tools/chart_images.py) renders the packaged Catalog, Liz and Rancher charts, checks the shared Python and nginx digests and ties the scans to those references. The retrieval chart requires the operator to supply an image. CI scans the exported retrieval image directly. It rejects empty inventories and any listed vulnerability, including findings without a fix. Preserve the logs for failures. Update the root component or base image and rebuild. Do not remove metadata or suppress an advisory to pass.
- A successful trusted build retains its files as an Actions artifact for 30 days. A separate job with no repository checkout signs provenance for each file through [GitHub artifact attestations](https://docs.github.com/en/actions/concepts/security/artifact-attestations). Pull requests have no publishing or signing permissions.
- A new tag matching `vMAJOR.MINOR.PATCH` on main history triggers publication to GitHub Releases. The release job checks the source identity, verifies the attested checksum manifest and checks all file digests before upload. It does not rebuild, create a tag, update an existing release or deploy a cluster.

The distribution source archive omits historical catalog archives from Git. Use the [Factory migration instructions](../deploy/ai-factory/README.md) to serve a historical version after reviewing its dependencies separately. Scheduled checks cover the default branch and its current Linux amd64 runtimes. Assess older installations against their own inventories and refresh or withdraw affected versions.

The [external OBS controller](../packaging/obs/kagent-controller/README.md) belongs to its own build service. The [local browser evidence image](evidence-runner.md#prepare-the-local-image) contains workstation binaries. Neither is shipped by this pipeline. Consumer-provided images, credentials, browser installs and external model weights require separate assessment.

## Verify a download

Use the GitHub CLI on a host with access to this repository. Check that the attested revision corresponds to the expected release before opening the archives.

```sh
gh attestation verify SHA256SUMS --repo thbertoldi/HybridTeam --source-digest "$expected_commit"
sha256sum --check --strict SHA256SUMS
```

Review `studio.cdx.json`, `retrieval.cdx.json`, `python.cdx.json`, `nginx.cdx.json`, `CHART_IMAGES`, `SCANNER`, `COMPATIBILITY.json` and `REVISION`. Coverage depends on the package metadata recognized by the scanners. Statically linked or bundled libraries can lack this metadata. The separate lockfile audit includes development dependencies.

## Reproduce locally

Use Linux amd64 with Python 3.12, uv, Node 22, Docker, Bubblewrap and Chromium. Install the versions and dependencies from the workflow. Use a clean checkout of the revision to be evaluated. The package command reads committed files.

```sh
work=$(mktemp -d)
bash tools/ci-tools.sh "$work/tools"
export PATH="$work/tools:$PATH"
python3 -I -S tools/dependency_audit.py
bash tools/ci-test.sh
bash tools/ci-package.sh "$work/product"
```

These commands create local files and an image. They neither sign nor publish. Review the [GitHub Actions hardening guide](https://docs.github.com/en/actions/reference/security/secure-use) before changing job permissions or introducing new actions.
