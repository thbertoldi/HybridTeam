#!/usr/bin/env bash
# Verify the asset service on a Kubernetes test cluster. The Rancher management UI is a separate acceptance test.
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
url="/api/v1/namespaces/$ns/services/http:hybridteam:http/proxy/plugin/hybridteam-$version"
"${k[@]}" get --raw "$url/package.json" | python3 -c 'import json,sys; assert json.load(sys.stdin)["name"] == "hybridteam"'
"${k[@]}" get --raw "$url/hybridteam-$version.umd.min.js" > "$out/browser.js"
"${k[@]}" get --raw "$url.tgz" > "$out/assets.tgz"
tar -xOzf "$out/assets.tgz" "./hybridteam-$version.umd.min.js" | cmp - "$out/browser.js"
node - "$out/browser.js" "$version" <<'JS'
const fs = require("node:fs");
const vm = require("node:vm");
const assert = require("node:assert/strict");
const context = { window: {} };
vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), context);
let registered = false;
context.window["hybridteam-" + process.argv[3]].default({
  addProduct(product, pages) {
    assert.equal(product.name, "hybridteam");
    assert.equal(product.resources.store, "cluster");
    assert.deepEqual(Array.from(pages, page => page.type), ["hybridteam.local.catalogentry", "api.kagent.dev.agent"]);
    registered = true;
  }
});
assert.ok(registered);
console.log("Served package, JavaScript registration and compressed archive passed.");
JS
