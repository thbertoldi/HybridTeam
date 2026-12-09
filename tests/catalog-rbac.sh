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

has_policy_api=$("${k[@]}" get --raw /apis/admissionregistration.k8s.io/v1 |
  jq 'any(.resources[]; .name == "validatingadmissionpolicies")')
if [[ $has_policy_api == false ]]; then
  echo 'Case approval requires admissionregistration.k8s.io/v1 ValidatingAdmissionPolicy.'
  exit 0
fi

guard=case-reviews.hybridteam.local
for kind in validatingadmissionpolicy validatingadmissionpolicybinding; do
  as_user reader get "$kind" "$guard" >/dev/null
  denied as_user reader get "$kind"
  denied as_user reader get "$kind" unrelated-policy
done
as_user reader get validatingadmissionpolicybinding "$guard" -o json |
  jq -e --arg guard "$guard" '.spec.policyName == $guard and (.spec.validationActions | index("Deny") != null)' >/dev/null

case_patch() {
  local role=$1 generation=$2 username=$3
  local payload
  payload=$(jq -nc --arg username "$username" --argjson gen "$generation" \
    '{status:{decision:"Approved", observedGeneration:$gen, approvedBy:$username}}')
  as_user "$role" patch "$resource" test-case --subresource=status --type=merge -p "$payload"
}
policy_denied() {
  local expected=$1 msg
  shift
  if msg=$("$@" 2>&1); then
    echo "Expected $guard to deny the request: $expected" >&2
    return 1
  fi
  [[ $msg == *"$guard"* && $msg == *"$expected"* ]] || { printf '%s\n' "$msg" >&2; return 1; }
}
current_case() {
  as_user reader get "$resource" test-case -o json |
    jq -r '[.metadata.generation, .status.observedGeneration, .status.approvedBy, .status.decision] | @tsv'
}

cat <<'YAML' | as_user curator create -f - >/dev/null
apiVersion: hybridteam.local/v1alpha1
kind: CatalogEntry
metadata: {name: test-case}
spec: {displayName: Synthetic Case, category: Case, version: "1", reference: synthetic-case-v1}
status: {decision: Approved, observedGeneration: 1, approvedBy: fabricated}
YAML
as_user curator patch "$resource" test-case --type=merge -p "$review" >/dev/null
test "$(current_case)" = $'1\t\t\t'
denied case_patch curator 1 "$ns-curator"
denied case_patch reader 1 "$ns-reader"
denied "${k[@]}" --as="$ns-reviewer" -n default patch "$resource" "$ns-outside" \
  --subresource=status --type=merge --dry-run=server -p "$review"
policy_denied 'authenticated human reviewer' as_user reviewer patch "$resource" test-case --subresource=status --type=merge -p "$review"
policy_denied 'authenticated human reviewer' case_patch reviewer 1 "$ns-curator"
policy_denied 'current generation' case_patch reviewer 2 "$ns-reviewer"

"${k[@]}" -n "$ns" create serviceaccount review-bot >/dev/null
"${k[@]}" -n "$ns" create rolebinding test-review-bot --clusterrole="$release-reviewer" --serviceaccount="$ns:review-bot" >/dev/null
bot="system:serviceaccount:$ns:review-bot"
"${k[@]}" --as="$bot" -n "$ns" auth can-i patch "$resource" --subresource=status >/dev/null
bot_review=$(jq -nc --arg username "$bot" '{status:{decision:"Approved", observedGeneration:1, approvedBy:$username}}')
policy_denied 'authenticated human reviewer' "${k[@]}" --as="$bot" -n "$ns" patch "$resource" test-case --subresource=status --type=merge -p "$bot_review"

# The synthetic activity owner created the entry and now receives approval permission in this project.
"${k[@]}" -n "$ns" create rolebinding test-owner-review --clusterrole="$release-reviewer" --user="$ns-curator" >/dev/null
case_patch curator 1 "$ns-curator" >/dev/null
test "$(current_case)" = "$(printf '1\t1\t%s\tApproved' "$ns-curator")"
as_user curator patch "$resource" test-case --type=merge -p '{"spec":{"reference":"synthetic-case-v2"}}' >/dev/null
test "$(current_case)" = "$(printf '2\t1\t%s\tApproved' "$ns-curator")"
policy_denied 'current generation' case_patch reviewer 1 "$ns-reviewer"
case_patch reviewer 2 "$ns-reviewer" >/dev/null
test "$(current_case)" = "$(printf '2\t2\t%s\tApproved' "$ns-reviewer")"
as_user reviewer patch "$resource" test-case --subresource=status --type=merge -p '{"status":{"decision":"Rejected"}}' >/dev/null
test "$(current_case)" = "$(printf '2\t2\t%s\tRejected' "$ns-reviewer")"

# Changing a different category into a Case cannot import a decision for the new revision.
as_user reviewer patch "$resource" test-tool --subresource=status --type=merge \
  -p '{"status":{"decision":"Approved","observedGeneration":3,"approvedBy":"synthetic-other-person"}}' >/dev/null
policy_denied 'newer generation' as_user curator patch "$resource" test-tool --type=merge -p '{"spec":{"category":"Case"}}'
as_user reviewer patch "$resource" test-tool --subresource=status --type=merge -p '{"status":{"observedGeneration":2}}' >/dev/null
as_user curator patch "$resource" test-tool --type=merge -p '{"spec":{"category":"Case"}}' >/dev/null
test "$(as_user reader get "$resource" test-tool -o jsonpath='{.metadata.generation}/{.status.observedGeneration}')" = 3/2
echo 'Verified Case admission, owner and reviewer attribution, scope, and invalidation after a revision or category change.'
