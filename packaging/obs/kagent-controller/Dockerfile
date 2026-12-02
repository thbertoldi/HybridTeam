# SPDX-License-Identifier: Apache-2.0
# kagent controller v1.0.1 built from the upstream tag on SUSE BCI.
#!BuildTag: hybridteam/kagent-controller:1.0.1
#!BuildTag: hybridteam/kagent-controller:latest

### Stage 1: compile with SUSE Go 1.27 and the vendored modules, no network.
FROM registry.suse.com/bci/bci-base:15.7 AS builder
RUN zypper -n install --no-recommends go1.27 && zypper -n clean -a

# Upstream source archive for tag v1.0.1 (commit 558e3d761d8ed2b0d23bfef1867a9d1915210121)
# and the matching `go mod vendor` tree. ADD unpacks both into one checkout.
ADD kagent-1.0.1.tar.gz /src/
ADD kagent-1.0.1-vendor.tar.xz /src/kagent-558e3d761d8ed2b0d23bfef1867a9d1915210121/

WORKDIR /src/kagent-558e3d761d8ed2b0d23bfef1867a9d1915210121/go
ENV CGO_ENABLED=0 GOOS=linux GOFLAGS=-mod=vendor GOPROXY=off GOTOOLCHAIN=local \
    GOPATH=/tmp/gopath GOCACHE=/tmp/gocache
# Same -X flags as upstream go/Makefile; BuildDate is the tag commit date
# so rebuilds are reproducible.
RUN go version && \
    go build -trimpath -ldflags "\
      -X github.com/kagent-dev/kagent/go/core/internal/version.Version=v1.0.1 \
      -X github.com/kagent-dev/kagent/go/core/internal/version.GitCommit=558e3d7 \
      -X github.com/kagent-dev/kagent/go/core/internal/version.BuildDate=2026-11-11 \
      -X github.com/kagent-dev/kagent/go/core/internal/version.SubstrateVersion=1.0.0" \
      -o /app ./core/cmd/controller

### Stage 2: runtime, same layout, user and entrypoint as upstream go/Dockerfile.
FROM registry.suse.com/bci/bci-base:15.7
# bash, ca-certificates and git mirror upstream's runtime packages.
RUN zypper -n install --no-recommends bash ca-certificates git-core shadow && \
    groupadd -r -g 65532 kagent && \
    useradd -r -u 65532 -g kagent -d /home/kagent -m -s /sbin/nologin kagent && \
    mkdir -p /config /skills /plugins /data/plugins && \
    chown -R 65532:65532 /config /skills /plugins /data && \
    zypper -n clean -a && rm -rf /var/log/zypp* /var/cache/zypp

WORKDIR /
COPY --from=builder /app /app
USER 65532:65532
ENV HOME=/home/kagent

LABEL org.opencontainers.image.title="kagent controller"
LABEL org.opencontainers.image.description="kagent controller v1.0.1 built from upstream sources on SUSE BCI 15.7"
LABEL org.opencontainers.image.version="v1.0.1"
LABEL org.opencontainers.image.revision="558e3d761d8ed2b0d23bfef1867a9d1915210121"
LABEL org.opencontainers.image.source="https://github.com/kagent-dev/kagent"
LABEL org.opencontainers.image.licenses="Apache-2.0"
LABEL org.opensuse.reference="registry.opensuse.org/home/thbertoldi/hybridteam/containers/hybridteam/kagent-controller:1.0.1"

ENTRYPOINT ["/app"]
