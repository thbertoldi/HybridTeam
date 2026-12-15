#!/usr/bin/env bash
# Build an unpublished source and Helm snapshot from the committed tree.
set -euo pipefail

if [[ $# != 1 || -z $1 ]]; then
    echo "Usage: $0 NEW_OUTPUT_DIRECTORY" >&2
    exit 2
fi
out=$1
if [[ -e $out || -L $out ]]; then
    echo "Choose a new output directory. Refusing to overwrite $out" >&2
    exit 2
fi
helm=${HELM:-helm}
if command -v sha256sum >/dev/null; then
    checksum=(sha256sum)
else
    checksum=(shasum -a 256)
fi

root=$(git -C "$(dirname "$0")" rev-parse --show-toplevel)
revision=$(git -C "$root" rev-parse --verify 'HEAD^{commit}')
name=HybridTeam-${revision:0:12}
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
stage=$tmp/packages
mkdir "$stage"
git -C "$root" archive --format=tar.gz --prefix="$name/" \
    --output="$stage/$name.tar.gz" "$revision"
tar -xzf "$stage/$name.tar.gz" -C "$tmp"
src=$tmp/$name
cp "$src/LICENSE" "$stage/"
printf '%s\n' "$revision" > "$stage/REVISION"
for component in catalog rancher liz; do
    chart=$src/charts/hybridteam-$component
    if [[ $component == liz ]]; then
        # Only the linter sees these example values.
        "$helm" lint --strict "$chart" --set project.cluster=preview \
            --set studio.origin=https://studio.example.com --set tls.secretName=preview-tls
    else
        "$helm" lint --strict "$chart"
    fi
    "$helm" package "$chart" --destination "$stage"
done
for archive in "$stage"/*.tgz; do
    "$helm" show chart "$archive" >/dev/null
done
(
    cd "$stage"
    "${checksum[@]}" LICENSE REVISION ./*.tar.gz ./*.tgz > SHA256SUMS
    "${checksum[@]}" -c SHA256SUMS
)
mkdir -- "$out"
cp "$stage"/* "$out/"
printf 'Local preview of %s in %s\n' "$revision" "$out"
