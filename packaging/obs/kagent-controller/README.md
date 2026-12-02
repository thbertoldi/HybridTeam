# kagent-controller (OBS)

Container image of the kagent controller v1.0.1, built on Open Build Service
from public upstream sources on SUSE BCI 15.7.

- OBS package: `home:thbertoldi:HybridTeam/kagent-controller`, repository `containers`, x86_64
- Upstream: https://github.com/kagent-dev/kagent tag `v1.0.1`, commit `558e3d761d8ed2b0d23bfef1867a9d1915210121`
- Go: `go1.27` from SUSE:SLE-15:Update (go.mod requires 1.27.3)
- Dependencies: `go mod vendor` output shipped as a tarball; the build runs with
  `GOFLAGS=-mod=vendor GOPROXY=off GOTOOLCHAIN=local` and no network

## Files sent to OBS

| File | Origin | sha256 |
|---|---|---|
| `Dockerfile` | this directory | |
| `kagent-1.0.1.tar.gz` | `https://github.com/kagent-dev/kagent/archive/558e3d761d8ed2b0d23bfef1867a9d1915210121.tar.gz` | `59bd27fb56eb25f98e20674921d521f072db90a07051122c5cc56e572ee28b67` |
| `kagent-1.0.1-vendor.tar.xz` | `prepare-sources.sh` | `74664d26a92ae2402636429f55e58ed68d2c8d2f80409ef28be45c4b7161ff0e` |

The tarballs are not kept in git. Regenerate them with
`./prepare-sources.sh <osc-checkout>`; it checks that the tag still points at
the reviewed commit and runs `go mod verify` before vendoring.

## Differences from upstream `go/Dockerfile`

Same binary (`./core/cmd/controller`, `CGO_ENABLED=0`, upstream `-X` version
flags), same runtime contract: `ENTRYPOINT ["/app"]`, `USER 65532:65532`,
`HOME=/home/kagent`, user and group `kagent` (65532), and `/config`, `/skills`,
`/plugins`, `/data/plugins` owned by 65532.

- Base images: `registry.suse.com/bci/bci-base:15.7` for both stages instead
  of Chainguard Go and Alpine.
- Runtime packages: `bash`, `ca-certificates`, `git-core` (Alpine `git`
  equivalent without Perl helpers) and `shadow` for user creation.
- `-trimpath` and a fixed `BuildDate=2026-11-11` (tag commit date) for
  reproducible rebuilds.

## Published image

`registry.opensuse.org/home/thbertoldi/hybridteam/containers/hybridteam/kagent-controller:1.0.1`
