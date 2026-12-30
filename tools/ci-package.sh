#!/usr/bin/env bash
# Everything scanned and shipped comes from the same committed tree.
set -euo pipefail
# The unprivileged container user must be able to read public files from git archive.
umask 022
out=$(realpath -m "${1:?choose a new output directory}")
revision=$(git rev-parse --verify 'HEAD^{commit}')
[[ "$revision" == "${GITHUB_SHA:-$revision}" && ! -e "$out" && ! -L "$out" ]]
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir "$tmp/source" "$tmp/studio"
git archive "$revision" | tar -x -C "$tmp/source"
tools/package-preview.sh --distribution "$tmp/release"
stage="$tmp/release"
tar -xzf "$stage"/hybridteam-studio-*.tar.gz -C "$tmp/studio"
python=${STUDIO_PYTHON:-"$PWD/workspace/.venv/bin/python"}
"$python" -IB tools/chart_images.py "$stage" > "$stage/CHART_IMAGES"
image="clear-to-humans/retrieval:$revision"
docker build --tag "$image" --file "$tmp/source/deploy/retrieval/Containerfile" "$tmp/source"
docker run --rm --read-only --network none --cap-drop ALL --security-opt no-new-privileges \
    --entrypoint /usr/bin/python "$image" -c 'import onnxruntime, hybridteam_workspace.retrieval_service'
docker save -o "$tmp/image.tar" "$image"
docker image inspect --format '{{.Id}}' "$image" >"$stage/RETRIEVAL_IMAGE_ID"
trivy image --download-db-only --no-progress
trivy --version >"$stage/SCANNER"
common=(--no-progress --skip-db-update --ignorefile /dev/null --offline-scan --scanners vuln --format cyclonedx)
trivy fs --scanners secret --ignorefile /dev/null --exit-code 1 --format json --output "$tmp/secrets.json" "$tmp/source"
trivy fs "${common[@]}" --output "$stage/studio.cdx.json" "$tmp/studio"
trivy image "${common[@]}" --input "$tmp/image.tar" --output "$stage/retrieval.cdx.json"
while read -r role reference; do
    trivy image "${common[@]}" --platform linux/amd64 --image-src remote --output "$stage/$role.cdx.json" "$reference"
done < "$stage/CHART_IMAGES"
python3 -I -S tools/check_inventory.py "$stage"
# Run recovery checks on the actual controller interpreter as well as the build host.
controller=$(awk '$1 == "python" {print $2}' "$stage/CHART_IMAGES")
docker run --rm --read-only --network none --cap-drop ALL --security-opt no-new-privileges \
    --user 65532:65532 --tmpfs /tmp:rw,noexec,nosuid,nodev,size=24m \
    --mount "type=bind,src=$tmp/source,dst=/source,readonly" --workdir /source/tests \
    "$controller" -B -X dev -W error::ResourceWarning -m unittest \
    test_execution_recovery
gzip -n -c "$tmp/image.tar" > "$stage/clear-to-humans-retrieval-linux-amd64.tar.gz"
(
    cd "$stage"
    rm SHA256SUMS
    sha256sum -- * >"$tmp/hashes"
    mv "$tmp/hashes" SHA256SUMS
    sha256sum --check --strict SHA256SUMS
)
mv "$stage" "$out"
