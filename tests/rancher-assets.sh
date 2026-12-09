#!/usr/bin/env bash
# Verify the served and compressed Dashboard assets on a Kubernetes test cluster.
set -euo pipefail
: "${1:?usage: bash tests/rancher-assets.sh CONTEXT}"
k=(kubectl --context "$1")
ns=$(printf 'apiVersion: v1\nkind: Namespace\nmetadata:\n  generateName: hybridteam-ui-smoke-\n' |
  "${k[@]}" create -f - -o jsonpath='{.metadata.name}')
out=$(mktemp -d)
cleanup() {
  "${k[@]}" delete namespace "$ns" --wait=false >/dev/null
  rm -f "$out/browser.js" "$out/assets.tgz"
  rmdir "$out"
}
trap cleanup EXIT
chart=charts/hybridteam-rancher
version=$(helm show chart "$chart" | awk '/^appVersion:/{ gsub(/"/, "", $2); print $2 }')
helm template hybridteam "$chart" -n "$ns" --show-only templates/assets.yaml --show-only templates/server.yaml |
  "${k[@]}" apply -n "$ns" -f -
"${k[@]}" -n "$ns" rollout status deployment/hybridteam --timeout=120s
url="/api/v1/namespaces/$ns/services/http:hybridteam:http/proxy/plugin/hybridteam/$version"
files=$(printf 'plugin/hybridteam-%s.umd.min.js\nplugin/package.json' "$version")
test "$("${k[@]}" get --raw "$url/files.txt")" = "$files"
"${k[@]}" get --raw "$url/plugin/package.json" | python3 -c 'import json,sys; assert json.load(sys.stdin)["name"] == "hybridteam"'
"${k[@]}" get --raw "$url/plugin/hybridteam-$version.umd.min.js" > "$out/browser.js"
"${k[@]}" get --raw "$url.tgz" > "$out/assets.tgz"
test "$(tar -xOzf "$out/assets.tgz" "$version/files.txt")" = "$files"
tar -xOzf "$out/assets.tgz" "$version/plugin/hybridteam-$version.umd.min.js" | cmp - "$out/browser.js"
tar -xOzf "$out/assets.tgz" "$version/plugin/package.json" | cmp - <("${k[@]}" get --raw "$url/plugin/package.json")
node - "$out/browser.js" "$version" <<'JS'
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const context = { window: { Vue: {} } };
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), context);
assert.equal(typeof context.window["hybridteam-" + process.argv[3]].default, "function");
console.log("Served package, versioned plugin entry point and compressed archive passed.");
JS
