#!/usr/bin/env bash
# Rebuild the two OBS source tarballs for kagent-controller from public upstream.
# Usage: prepare-sources.sh OUTDIR   (OUTDIR is typically an osc checkout)
set -euo pipefail

TAG=v1.0.1
COMMIT=558e3d761d8ed2b0d23bfef1867a9d1915210121
GO_VERSION=go1.27.3
OUT=$(realpath "${1:?usage: $0 OUTDIR}")
WORK=$(mktemp -d "${TMPDIR:-/tmp}/kagent-src.XXXXXX")
trap 'chmod -R u+w "$WORK" 2>/dev/null; rm -rf "$WORK"' EXIT

# The tag must still point at the reviewed commit.
remote=$(git ls-remote https://github.com/kagent-dev/kagent "refs/tags/$TAG" | cut -f1)
[ "$remote" = "$COMMIT" ] || { echo "tag $TAG is $remote, expected $COMMIT" >&2; exit 1; }

curl -sSfL -o "$OUT/kagent-1.0.1.tar.gz" "https://github.com/kagent-dev/kagent/archive/$COMMIT.tar.gz"
tar -xzf "$OUT/kagent-1.0.1.tar.gz" -C "$WORK"

cd "$WORK/kagent-$COMMIT/go"
export GOPATH="$WORK/gopath" GOMODCACHE="$WORK/gopath/pkg/mod" GOCACHE="$WORK/gocache" \
       GOTOOLCHAIN="$GO_VERSION" GOFLAGS=-modcacherw GOMAXPROCS=2
go mod verify
go mod vendor

cd "$WORK/kagent-$COMMIT"
tar --sort=name --mtime='2026-11-11 00:00Z' --owner=0 --group=0 --numeric-owner \
    --pax-option=exthdr.name=%d/PaxHeaders/%f,delete=atime,delete=ctime \
    -cf - go/vendor | xz -T2 -6 > "$OUT/kagent-1.0.1-vendor.tar.xz"

sha256sum "$OUT/kagent-1.0.1.tar.gz" "$OUT/kagent-1.0.1-vendor.tar.xz"
