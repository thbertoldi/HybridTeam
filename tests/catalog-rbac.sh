#!/usr/bin/env bash
set -euo pipefail
: "${1:?usage: bash tests/catalog-rbac.sh CONTEXT [catalog release name]}"
k=(kubectl --context "$1")
release=${2:-hybridteam-catalog}
ns=$(printf 'apiVersion: v1\nkind: Namespace\nmetadata:\n  generateName: hybridteam-rbac-test-\n' |
  "${k[@]}" create -f - -o jsonpath='{.metadata.name}')
trap '"${k[@]}" delete namespace "$ns" --wait=false >/dev/null' EXIT
resource=catalogentries.hybridteam.local
for role in reader curator reviewer; do
  "${k[@]}" -n "$ns" create rolebinding "test-$role" --clusterrole="$release-$role" --user="$ns-$role" >/dev/null
done
"${k[@]}" -n "$ns" create rolebinding test-planner --clusterrole="$release-reader" --user="$ns-planner" >/dev/null
as_user() {
  local role=$1
  shift
  "${k[@]}" --as="$ns-$role" -n "$ns" "$@"
}
denied() {
  local msg
  if msg=$("$@" 2>&1); then
    echo 'Expected the Kubernetes API to reject this operation' >&2
    return 1
  fi
  [[ $msg == *Forbidden* ]] || { printf '%s\n' "$msg" >&2; return 1; }
}
cat <<'YAML' | as_user curator create -f - >/dev/null
apiVersion: hybridteam.local/v1alpha1
kind: CatalogEntry
metadata: {name: test-tool}
spec: {displayName: Fixture tool, category: Tool, version: "1", reference: "fixture-v1"}
YAML
test "$(as_user reader get "$resource" test-tool -o jsonpath='{.spec.version}')" = 1
denied as_user reader patch "$resource" test-tool --type=merge -p '{"spec":{"version":"2"}}'
review='{"status":{"decision":"Approved","observedGeneration":1}}'
denied as_user curator patch "$resource" test-tool --subresource=status --type=merge -p "$review"
as_user reviewer patch "$resource" test-tool --subresource=status --type=merge -p "$review" >/dev/null
as_user curator patch "$resource" test-tool --type=merge -p '{"spec":{"version":"2"}}' >/dev/null
test "$(as_user reader get "$resource" test-tool -o jsonpath='{.metadata.generation}/{.status.observedGeneration}')" = 2/1
denied "${k[@]}" --as="$ns-reader" get "$resource" --all-namespaces
cat <<'YAML' | as_user curator create -f - >/dev/null
apiVersion: hybridteam.local/v1alpha1
kind: CatalogEntry
metadata: {name: elicitation-planner}
spec: {displayName: Elicitation planner, category: Agent, version: "1", reference: "fixture-planner-revision-1"}
YAML
as_user planner get "$resource" elicitation-planner >/dev/null
denied as_user planner patch "$resource" elicitation-planner --type=merge -p '{"spec":{"version":"2"}}'
denied as_user planner patch "$resource" elicitation-planner --subresource=status --type=merge -p "$review"
as_user reviewer patch "$resource" elicitation-planner --subresource=status --type=merge -p "$review" >/dev/null
echo 'Verified catalog access, independent planner review, revision tracking and namespace scope.'
