// Run npm ci, npx playwright install chromium and npm test in this directory. Helm must be on PATH.
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { before, after, test } = require("node:test");
const { chromium } = require("playwright");
const yaml = require("yaml");
const { openDashboard, scoped, chart, rendered, manifest, ns, cluster } = require("./dashboard.cjs");
const guardName = "case-reviews.hybridteam.local";
const api = `/k8s/clusters/${cluster}/apis`;
const collection = `${api}/hybridteam.local/v1alpha1/namespaces/${ns}/catalogentries`;
let browser;
const open = (t, data = server()) => openDashboard(browser, t, data);

before(async () => { browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH }); });
after(async () => { await browser?.close(); });

function entry(name, status = {}) {
  return {
    metadata: { name, namespace: ns, uid: `${name}-uid`, resourceVersion: "14", generation: 3 },
    spec: { displayName: name, category: "Case", version: "2.0.0", description: "Inspect the unit test log.\nRecord the result.", reference: "https://example.test/runs/23" },
    status
  };
}

function server() {
  const approved = { decision: "Approved", observedGeneration: 3, approvedBy: "previous-reviewer" };
  const candidate = entry("Candidate");
  const guardMetadata = { name: guardName, generation: 1, resourceVersion: "83", uid: "policy-uid" };
  const state = {
    calls: [], user: { username: "project-reviewer", groups: ["system:authenticated"] }, allowed: true,
    policy: { metadata: guardMetadata, spec: { failurePolicy: "Fail" }, status: { observedGeneration: 1 } },
    binding: { metadata: { ...guardMetadata, uid: "binding-uid" }, spec: { policyName: guardName, validationActions: ["Deny"] } },
    entries: [candidate, entry("Retained", approved), entry("Previous generation", { ...approved, observedGeneration: 2 }),
      entry("Unsigned", { ...approved, approvedBy: undefined }), entry("System actor", { ...approved, approvedBy: "system:serviceaccount:demo:runner" }),
      entry("Rejected case", { ...approved, decision: "Rejected" }),
      { ...entry("Another project"), metadata: { name: "other", namespace: "project-b" } },
      { ...entry("Tool"), spec: { category: "Tool" } }]
  };
  state.request = async ({ url, method = "get", data, headers }) => {
    state.calls.push({ url, method, data, headers });
    if (url === `${api}/authentication.k8s.io/v1/selfsubjectreviews` && method === "post") return { status: { userInfo: state.user } };
    if (url === `${api}/authorization.k8s.io/v1/selfsubjectaccessreviews` && method === "post") return { status: { allowed: state.allowed } };
    if (url === `${api}/admissionregistration.k8s.io/v1/validatingadmissionpolicies/${guardName}`) return state.policy;
    if (url === `${api}/admissionregistration.k8s.io/v1/validatingadmissionpolicybindings/${guardName}`) return state.binding;
    if (url === collection && method === "get") return { items: state.entries };
    if (url === `${collection}/Candidate/status` && method === "patch") {
      if (state.patchError) return { error: { _status: state.patchError } };
      if (state.patchReply) return state.patchReply;
      if (candidate.metadata.uid !== data.metadata.uid || candidate.metadata.resourceVersion !== data.metadata.resourceVersion) {
        return { error: { _status: 409 } };
      }
      candidate.status = data.status;
      candidate.metadata.resourceVersion = "15";
      return candidate;
    }
    throw new Error(`Unexpected ${method} ${url}`);
  };
  return state;
}

const row = (page, name) => page.getByRole("row").filter({ has: page.getByRole("button", { name, exact: true }) });
const writes = data => data.calls.filter(call => call.method === "patch");
const approve = page => page.getByRole("button", { name: "Approve exact revision", exact: true });
async function showCases(page) {
  await page.getByRole("link", { name: "Cases", exact: true }).click();
  await scoped(page);
  await page.getByRole("button", { name: "Candidate", exact: true }).waitFor();
}
async function selectCandidate(page) {
  await page.getByRole("button", { name: "Candidate", exact: true }).click();
  await page.getByText("Reviewer: project-reviewer", { exact: true }).waitFor();
}

test("reviewers can inspect the offered check and pinned components before approval", async t => {
  const data = server();
  Object.assign(data.entries[0].spec, {
    components: ["review-change"], componentVersions: { "review-change": "1.1.0" },
    settings: { intakeRequiredTerms: "retry count, python, validate", intakeExcludedTerms: "timeout",
      intakeQuestion: "Should zero be valid?", intakeReason: "A retry count can be zero.",
      intakeAcceptance: "Accept zero and reject True." }
  });
  const { page } = await open(t, data);
  await showCases(page);
  await selectCandidate(page);
  for (const text of ["review-change · 1.1.0", ...Object.values(data.entries[0].spec.settings)]) {
    await page.getByText(text, { exact: true }).waitFor();
  }
  assert.equal(data.calls.filter(c => c.method === "patch").length, 0);
});

test("the UIPlugin declares the chart's extension API compatibility for Dashboard's loader", () => {
  const chartInfo = yaml.parse(execFileSync("helm", ["show", "chart", chart], { encoding: "utf8" }));
  const { plugin } = rendered.find(resource => resource.kind === "UIPlugin").spec;
  const key = "catalog.cattle.io/ui-extensions-version";
  assert.equal(plugin.metadata[key], chartInfo.annotations[key]);
  assert.equal(plugin.metadata[key], ">= 3.0.9 < 4.0.0");
  assert.equal(plugin.metadata.main, manifest.main);
  assert.equal(plugin.version, manifest.version);
});

test("menu, route and API follow an explicit namespace in the selected cluster", async t => {
  const { page, data } = await open(t);
  const link = page.getByRole("link", { name: "Cases", exact: true });
  assert.equal(await link.getAttribute("href"), `/dashboard/c/${cluster}/hybridteam/cases`);
  await link.click();
  for (const filters of [[], ["all://user"], ["project://project-a"], ["ns://project-a", "ns://project-b"]]) {
    await scoped(page, filters);
    await page.getByText("Select one namespace", { exact: false }).waitFor();
    assert.equal(data.calls.length, 0);
  }
  await scoped(page);
  await row(page, "Candidate").waitFor();
  assert.equal(await page.getByText("Another project", { exact: true }).count(), 0);
  assert.equal(await page.getByText("Tool", { exact: true }).count(), 0);
  const calls = data.calls.length;
  await page.evaluate(() => window.visitCluster("c-m-different"));
  await page.getByText("Select one namespace", { exact: false }).waitFor();
  assert.equal(data.calls.length, calls);
  assert.equal(await page.getByText("Candidate", { exact: true }).count(), 0);
  for (const [label, resource] of [["Catalog", "Component catalog"], ["Agents", "Agents"]]) {
    await page.getByRole("link", { name: label, exact: true }).click();
    await page.getByRole("heading", { name: resource, exact: true }).waitFor();
  }
});

test("only a confirmed, named revision writes status and the server must return the approval", async t => {
  const { page, data } = await open(t);
  await showCases(page);
  for (const [name, state] of [["Retained", "Reusable"], ["Candidate", "Pending review"], ["Previous generation", "Pending review"],
    ["Unsigned", "Pending review"], ["System actor", "Pending review"], ["Rejected case", "Rejected"]]) {
    assert.equal(await row(page, name).getByRole("cell").last().textContent(), state);
  }
  await selectCandidate(page);
  assert.equal(await page.getByText("Inspect the unit test log.", { exact: false }).count(), 1);
  assert.equal(await page.getByRole("link", { name: "https://example.test/runs/23" }).getAttribute("href"), "https://example.test/runs/23");
  const access = data.calls.find(call => call.data?.kind === "SelfSubjectAccessReview");
  assert.deepEqual(access.data.spec.resourceAttributes, {
    namespace: ns, verb: "patch", group: "hybridteam.local", version: "v1alpha1", resource: "catalogentries", subresource: "status", name: "Candidate"
  });
  page.once("dialog", dialog => dialog.dismiss());
  await approve(page).click();
  assert.equal(writes(data).length, 0);
  let confirmation;
  page.once("dialog", async dialog => { confirmation = dialog.message(); await dialog.accept(); });
  await approve(page).click();
  await page.getByText("Approval recorded for version 2.0.0, generation 3.").waitFor();
  for (const text of [ns, cluster, "Candidate-uid", "Version: 2.0.0", "Generation: 3", "project-reviewer"]) assert.ok(confirmation.includes(text));
  assert.deepEqual(writes(data), [{ url: `${collection}/Candidate/status`, method: "patch", headers: { "Content-Type": "application/merge-patch+json" },
    data: { metadata: { uid: "Candidate-uid", resourceVersion: "14" }, status: { decision: "Approved", observedGeneration: 3, approvedBy: "project-reviewer" } } }]);
  assert.equal(await row(page, "Candidate").getByRole("cell").last().textContent(), "Reusable");
  assert.equal(await page.getByText("Approved by", { exact: true }).count(), 1);
  assert.equal(await approve(page).count(), 0);
});

test("unavailable policy, stale generation, inactive binding and anonymous sessions fail closed", async t => {
  const { page, data } = await open(t);
  await showCases(page);
  const valid = { policy: data.policy, binding: data.binding, user: data.user };
  const invalid = [
    { policy: { error: { _status: 403 } } }, { binding: { error: { _status: 404 } } },
    { policy: { ...valid.policy, status: { observedGeneration: 0 } } },
    { binding: { ...valid.binding, spec: { policyName: guardName, validationActions: ["Audit"] } } },
    { binding: { ...valid.binding, spec: { policyName: "different-policy", validationActions: ["Deny"] } } },
    { binding: { ...valid.binding, metadata: { ...valid.binding.metadata, deletionTimestamp: "2026-01-01T00:00:00Z" } } },
    { user: { username: "system:anonymous", groups: ["system:unauthenticated"] } }
  ];
  for (const change of invalid) {
    Object.assign(data, valid, change);
    await page.getByRole("button", { name: "Reload Cases" }).click();
    await row(page, "Retained").getByText("Approval unverified").waitFor();
    await page.getByRole("button", { name: "Candidate", exact: true }).click();
    assert.equal(await approve(page).isDisabled(), true);
    assert.equal(await page.getByText("Reusable", { exact: true }).count(), 0);
  }
  assert.equal(writes(data).length, 0);
});

test("a permission denial, Kubernetes conflict and Forbidden are visible without any automatic retry", async t => {
  const { page, data } = await open(t);
  await showCases(page);
  data.allowed = false;
  await page.getByRole("button", { name: "Candidate", exact: true }).click();
  await page.getByRole("alert").filter({ hasText: "lacks permission" }).waitFor();
  assert.equal(await approve(page).isDisabled(), true);
  assert.equal(writes(data).length, 0);
  data.allowed = true;
  for (const code of [409, 403]) {
    await page.getByRole("button", { name: "Reload Cases" }).click();
    await selectCandidate(page);
    data.patchError = code;
    page.once("dialog", dialog => dialog.accept());
    await approve(page).click();
    await page.getByRole("alert").filter({ hasText: String(code) }).waitFor();
    assert.equal(await approve(page).isDisabled(), true);
    assert.equal(await row(page, "Candidate").getByRole("cell").last().textContent(), "Pending review");
  }
  assert.equal(writes(data).length, 2);
});

test("a changed guard or identity after confirmation prevents the write", async t => {
  const { page, data } = await open(t);
  await showCases(page);
  for (const field of ["binding", "user"]) {
    await selectCandidate(page);
    const original = data[field];
    data[field] = field === "user" ? { ...original, username: "another-reviewer" } : { ...original, metadata: { ...original.metadata, resourceVersion: "84" } };
    page.once("dialog", dialog => dialog.accept());
    await approve(page).click();
    await page.getByRole("alert").filter({ hasText: "changed" }).waitFor();
    await row(page, "Retained").getByText("Approval unverified").waitFor();
    assert.equal(writes(data).length, 0);
    data[field] = original;
    await page.getByRole("button", { name: "Reload Cases" }).click();
  }
});

test("a same-name replacement at the same generation cannot receive the old approval", async t => {
  const { page, data } = await open(t);
  await showCases(page);
  await selectCandidate(page);
  const replacement = data.entries.find(item => item.metadata.name === "Candidate");
  replacement.metadata.uid = "replacement-uid";
  replacement.metadata.resourceVersion = "27";
  page.once("dialog", dialog => dialog.accept());
  await approve(page).click();
  await page.getByRole("alert").filter({ hasText: "Conflict (409)" }).waitFor();
  assert.deepEqual(replacement.status, {});
  assert.deepEqual(writes(data)[0].data.metadata, { uid: "Candidate-uid", resourceVersion: "14" });
  await page.getByRole("button", { name: "Reload Cases" }).click();
  await selectCandidate(page);
  await page.getByText("replacement-uid", { exact: true }).waitFor();
  assert.equal(writes(data).length, 1);
});

test("a successful HTTP response for another generation does not mark the selected Case reusable", async t => {
  const { page, data } = await open(t);
  await showCases(page);
  await selectCandidate(page);
  data.patchReply = entry("Candidate", { decision: "Approved", observedGeneration: 4, approvedBy: data.user.username });
  data.patchReply.metadata.generation = 4;
  page.once("dialog", dialog => dialog.accept());
  await approve(page).click();
  await page.getByRole("alert").filter({ hasText: "server did not confirm" }).waitFor();
  await row(page, "Candidate").getByText("Pending review").waitFor();
  assert.equal(writes(data).length, 1);
});

test("the same reusable lookup excludes the pending Case, includes the approved revision, and clears on guard loss", async t => {
  const { page, data } = await open(t);
  await showCases(page);
  const reuse = page.getByRole("button", { name: "Available for reuse", exact: true });
  const all = page.getByRole("button", { name: "All Cases", exact: true });
  const listed = () => page.getByRole("table", { name: "Case revisions" }).getByRole("button").allTextContents();
  await selectCandidate(page);
  await reuse.click();
  await row(page, "Retained").waitFor();
  const before = await page.evaluate(() => window.currentLookup());
  assert.equal(before, `/c/${cluster}/hybridteam/cases?view=reusable`);
  assert.deepEqual(await listed(), ["Retained"]);
  assert.equal(await page.getByRole("heading", { name: "Candidate", exact: true }).count(), 0);
  assert.equal(await approve(page).count(), 0);
  assert.equal(writes(data).length, 0);

  await all.click();
  await selectCandidate(page);
  page.once("dialog", dialog => dialog.accept());
  await approve(page).click();
  await page.getByText("Approval recorded for version 2.0.0, generation 3.").waitFor();
  await reuse.click();
  await row(page, "Candidate").waitFor();
  assert.equal(await page.evaluate(() => window.currentLookup()), before);
  assert.deepEqual(await listed(), ["Candidate", "Retained"]);
  await page.getByRole("heading", { name: "Candidate", exact: true }).waitFor();
  await page.getByText("project-reviewer", { exact: true }).waitFor();

  data.binding = { error: { _status: 404 } };
  await page.getByRole("button", { name: "Reload Cases" }).click();
  await page.getByRole("alert").filter({ hasText: "404" }).waitFor();
  assert.equal(await page.evaluate(() => window.currentLookup()), before);
  assert.equal(await page.getByRole("table", { name: "Case revisions" }).count(), 0);
  assert.equal(await page.getByRole("heading", { name: "Candidate", exact: true }).count(), 0);
  assert.equal(writes(data).length, 1);
});
