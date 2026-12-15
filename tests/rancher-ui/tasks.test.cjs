const assert = require("node:assert/strict");
const { before, after, test } = require("node:test");
const { chromium } = require("playwright");
const { openDashboard, scoped, ns, cluster } = require("./dashboard.cjs");

const api = `/k8s/clusters/${cluster}/apis`;
const tasks = `${api}/hybridteam.local/v1alpha1/namespaces/${ns}/engineeringtasks`;
const owner = "fixture-owner";
const sample = "check=docs-links result=passed marker=DOCS-48";
const brief = { outcome: "Summarize the CI run", context: "Engineering handoff", constraints: "Read only", acceptance: "Cite the check and its outcome" };
const suggestion = { source: "project", record: "ci-run-restricted", report: "", includeMarker: true };
const supplied = { source: "supplied", record: "", report: sample, includeMarker: false };
const parts = {
  "qwen-coder": "Model", "kagent-default": "Harness", "substrate-gvisor": "Runtime", "summarize-ci": "Skill",
  "cite-marker": "Skill", "project-ci-report": "KnowledgeSource", "read-ci-report": "Tool", "ci-read-grant": "Permission"
};
let browser;
before(async () => { browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH }); });
after(async () => { await browser?.close(); });

function planFor(r) {
  const names = ["qwen-coder", "kagent-default", "substrate-gvisor", "summarize-ci"];
  if (r.source === "project") names.push("project-ci-report", "read-ci-report", "ci-read-grant");
  if (r.includeMarker) names.push("cite-marker");
  const denied = r.source === "project" && r.record === "ci-run-restricted";
  return { ready: !denied, agent: r.source === "project" || r.includeMarker ? "ci-summarizer" : "ci-brief-reader", agentVersion: "1.2", summary: denied ? "Destination access denied" : "Resolved project composition",
    gaps: denied ? ["The record is outside the read grant."] : [], components: names.map(name => ({
      name, displayName: name, category: parts[name], version: "1.0", reason: `Provides ${parts[name]} for this task.`
    })), destinationAccess: r.source === "project" ? { subject: "fixture-runner", resource: r.record, read: !denied, write: false } : {} };
}
function record(name, phase = "Planned") {
  return { apiVersion: "hybridteam.local/v1alpha1", kind: "EngineeringTask",
    metadata: { name, namespace: ns, uid: `uid-${name}`, generation: 1, resourceVersion: "31" },
    spec: { requestedBy: owner, request: "Existing CI investigation", answers: [], action: "plan", brief: { ...brief }, requirements: { ...supplied } },
    status: { phase, observedGeneration: 1, brief: { ...brief }, suggestedRequirements: { ...suggestion }, plan: planFor(supplied) } };
}
const fencedResult = ["```json", "{", '  "check": "docs-links",', '  "outcome": "passed",', '  "marker": "DOCS-48"', "}", "```"].join("\n");
const proof = { uid: "allowed-record-uid", resourceVersion: "92" };
const receipt = { agent: "kagent/hybridteam-ci-reader", agentRevision: "fixture-revision", taskId: "substrate-task-17", sessionId: "session-29",
  result: fencedResult, evidence: [{ ...proof, operation: "read_ci_report", outcome: "Allowed", resource: "fixture-report", httpStatus: 200 },
    { ...proof, operation: "GET outside grant", outcome: "Denied", resource: "fixture-report-restricted", httpStatus: 403 }],
  checks: [{ label: "Evidence marker", passed: true, expected: "DOCS-48", observed: "DOCS-48" }] };
const question = { id: "q-1", text: "Which record should the read-only handoff summarize?" };
function fixture() {
  const state = { tasks: new Map(), writes: [], calls: [], username: owner, groups: ["system:authenticated"], runReads: 0 };
  state.request = async ({ url, method = "get", data, headers }) => {
    state.calls.push({ url, method });
    if (url === `${api}/authentication.k8s.io/v1/selfsubjectreviews` && method === "post") {
      return { status: { userInfo: { username: state.username, groups: state.groups } } };
    }
    if (url === `${api}/hybridteam.local/v1alpha1/namespaces/${ns}/catalogentries` && method === "get") {
      return { items: [["ci-brief-reader", "Agent", "Attached CI report reader"], ["qwen-coder", "Model", "Test executor model"]].map(([name, category, displayName]) => ({
        metadata: { name, namespace: ns, generation: 1, uid: name + "-uid" },
        spec: { category, displayName, version: "1.0", components: category === "Agent" ? ["qwen-coder"] : [] }
      })) };
    }
    if (url === tasks && method === "get") return { items: [...state.tasks.values()] };
    if (url === tasks && method === "post") {
      state.writes.push({ method, data });
      if (state.tasks.has(data.metadata.name)) return { error: { _status: 409 } };
      const obj = { ...data, metadata: { ...data.metadata, uid: "created-uid", resourceVersion: "1", generation: 1 },
        status: { observedGeneration: 1, phase: "Clarifying", dialogue: [{ role: "user", text: data.spec.request }, { role: "assistant", text: question.text }], question } };
      state.tasks.set(data.metadata.name, obj);
      return obj;
    }
    assert.ok(url.startsWith(tasks + "/"), `Unexpected API request: ${url}`);
    const obj = state.tasks.get(url.slice(tasks.length + 1));
    if (!obj) return { error: { _status: 404 } };
    if (method === "get") {
      if (obj.status.phase === "Running" && ++state.runReads > 1) {
        Object.assign(obj.status, { phase: "Succeeded", run: receipt });
        obj.metadata.resourceVersion = String(+obj.metadata.resourceVersion + 1);
      }
      return obj;
    }
    assert.equal(method, "patch");
    state.writes.push({ method, data });
    assert.equal(headers["Content-Type"], "application/merge-patch+json");
    assert.deepEqual(Object.keys(data).sort(), ["metadata", "spec"]);
    assert.deepEqual(data.metadata, { uid: obj.metadata.uid, resourceVersion: obj.metadata.resourceVersion });
    if (state.patchError) return { error: { _status: state.patchError } };
    assert.equal(state.username, obj.spec.requestedBy);
    Object.assign(obj.spec, data.spec);
    obj.metadata.resourceVersion = String(+obj.metadata.resourceVersion + 1);
    obj.status.observedGeneration = ++obj.metadata.generation;
    if (data.spec.action === "elicit") {
      obj.status.phase = "AwaitingConfirmation";
      obj.status.dialogue.push({ role: "user", text: data.spec.answers.at(-1).answer });
      Object.assign(obj.status, { brief: { ...brief }, suggestedRequirements: { ...suggestion } });
      delete obj.status.question;
    } else if (data.spec.action === "plan") {
      obj.status.plan = planFor(data.spec.requirements);
      if (state.disabledComponent) {
        obj.status.plan.ready = false;
        obj.status.plan.gaps.push("A required catalog component is disabled.");
      }
      obj.status.phase = obj.status.plan.ready ? "Planned" : "Blocked";
    } else if (data.spec.action === "run") {
      obj.status.phase = "Running";
      obj.status.executionId = "execution-89";
    } else {
      obj.status.evaluation = { ...data.spec.evaluation, by: state.username, at: "2026-01-01T10:00:00Z" };
    }
    return obj;
  };
  return state;
}
const button = (page, name) => page.getByRole("button", { name, exact: true });
const section = (page, title) => page.locator("section.ht-panel").filter({ has: page.getByRole("heading", { name: title, exact: true }) });
const href = (slug, name) => `/dashboard/c/${cluster}/hybridteam/${slug}?entry=${name}`;
async function openTask(t, state, name) {
  const { page } = await openDashboard(browser, t, state);
  await scoped(page);
  await page.evaluate(name => window.openTasks(name), name);
  return page;
}

test("the project entry opens at Tasks, scopes its list, links to components and resumes a saved task", async t => {
  const state = fixture();
  state.tasks.set("demo", record("demo"));
  const other = record("different");
  other.metadata.namespace = "another-project";
  other.spec.request = "Other project request";
  state.tasks.set("different", other);
  const { page } = await openDashboard(browser, t, state);
  await page.evaluate(() => window.openProduct());
  assert.equal(await page.evaluate(() => window.currentLookup()), `/c/${cluster}/hybridteam/tasks`);
  for (const filters of [[], ["all://user"], ["project://project-a"], ["ns://project-a", "ns://project-b"]]) {
    await scoped(page, filters);
    await page.getByText("Select one namespace", { exact: false }).waitFor();
    await page.getByText("Only User Namespaces", { exact: true }).waitFor();
    await page.getByText("hybridteam-demo", { exact: true }).waitFor();
    assert.equal(state.calls.length, 0);
  }
  await scoped(page);
  const demo = page.getByRole("link", { name: "Existing CI investigation" });
  await demo.waitFor();
  assert.equal(await page.getByText("Other project request").count(), 0);
  assert.equal(await page.getByRole("link", { name: "CI report analyst" }).getAttribute("href"), href("agents", "ci-summarizer"));
  await page.getByText("Example components").click();
  for (const name of [...Object.keys(parts), "clarify-task", "elicitation-harness"]) {
    assert.equal(await page.getByRole("link", { name, exact: true }).getAttribute("href"), href("catalog", name));
  }
  await page.setViewportSize({ width: 380, height: 760 });
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await button(page, "Use synthetic CI example").click();
  assert.match(await page.getByLabel("What needs to be done?").inputValue(), /CI run/);
  assert.equal(state.writes.length, 0);
  await demo.click();
  await page.getByRole("heading", { name: "Agent composition" }).waitFor();
  assert.equal(await page.evaluate(() => window.currentLookup()), `/c/${cluster}/hybridteam/tasks?task=demo`);
  assert.equal(await page.getByRole("radio", { name: "Supplied report" }).isChecked(), true);
  assert.equal(await page.getByLabel("Report text").inputValue(), sample);
  assert.equal(await page.getByRole("checkbox").isChecked(), false);
  await section(page, "Agent composition").getByRole("link", { name: "ci-brief-reader" }).click();
  await page.getByRole("heading", { name: "Attached CI report reader" }).waitFor();
  await page.getByRole("link", { name: "Test executor model" }).click();
  await page.getByRole("heading", { name: "Test executor model" }).waitFor();
  await page.evaluate(() => window.previousPage());
  await page.getByRole("heading", { name: "Attached CI report reader" }).waitFor();
  await page.evaluate(() => window.previousPage());
  await page.getByRole("heading", { name: "Agent composition" }).waitFor();
  assert.equal(await page.evaluate(() => window.currentLookup()), `/c/${cluster}/hybridteam/tasks?task=demo`);
  assert.equal(state.writes.length, 0);
});

test("an elicitor suggestion is editable and saved only when the owner confirms", async t => {
  const state = fixture();
  const task = record("proposal", "AwaitingConfirmation");
  delete task.spec.brief;
  delete task.status.brief.acceptance;
  delete task.status.plan;
  task.status.acceptanceProposal = "Name the failing check.";
  state.tasks.set("proposal", task);
  const page = await openTask(t, state, "proposal");
  const input = page.getByLabel("Acceptance criteria (editable suggestion)");
  assert.equal(await input.inputValue(), task.status.acceptanceProposal);
  await input.fill("Name the failing check and cite the supplied line.");
  assert.equal(state.writes.length, 0);
  await button(page, "Confirm brief and build plan").click();
  await section(page, "Agent composition").waitFor();
  assert.equal(state.writes.length, 1);
  assert.equal(state.writes[0].data.spec.brief.acceptance, "Name the failing check and cite the supplied line.");
});

for (const choice of ["accepted", "edited", "dismissed", "untouched"]) {
  test("a Case offers an optional extra acceptance check · " + choice, async t => {
    const state = fixture();
    const task = record("retry", "AwaitingConfirmation");
    delete task.spec.brief;
    delete task.spec.requirements;
    delete task.status.plan;
    task.spec.request = "Validate a Python retry count.";
    task.status.brief = { ...brief, outcome: task.spec.request, acceptance: "Reject negative counts." };
    task.status.suggestedRequirements = { source: "brief" };
    const offer = task.status.caseSuggestion = {
      id: "a".repeat(64), question: "Should zero be valid?", reason: "Both tasks validate counts.",
      acceptance: "Accept 0 and reject True.",
      case: { name: "count-check", version: "1.0", generation: 3, approvedBy: "fixture-reviewer" }
    };
    state.tasks.set("retry", task);
    const page = await openTask(t, state, "retry");
    assert.equal(await page.getByRole("link", { name: "count-check" }).getAttribute("href"), href("catalog", "count-check"));
    const criteria = page.getByLabel("Acceptance criteria", { exact: true });
    await criteria.fill("Keep my original check.");
    if (choice !== "untouched") {
      await button(page, "Add check").click();
      await button(page, "Undo").click();
      assert.equal(await criteria.inputValue(), "Keep my original check.");
      await button(page, "Add check").click();
      if (choice === "edited") await page.getByLabel("Additional acceptance check").fill("Only accept integers.");
      if (choice === "dismissed") await button(page, "Dismiss").click();
    }
    assert.equal(state.writes.length, 0);
    await button(page, "Confirm brief and build plan").click();
    await section(page, "Agent composition").waitFor();
    const { spec } = state.writes[0].data;
    const suffix = choice === "accepted" ? "\n" + offer.acceptance : choice === "edited" ? "\nOnly accept integers." : "";
    assert.equal(spec.brief.acceptance, "Keep my original check." + suffix);
    assert.deepEqual(spec.caseDecision, choice === "untouched" ? undefined : {
      suggestionId: offer.id, decision: choice, ...(choice === "edited" ? { editedCheck: "Only accept integers." } : {})
    });
  });
}

test("free dialogue, editable inferred requirements, replanning, a Substrate receipt and explicit owner evaluation", async t => {
  const state = fixture();
  const page = await openTask(t, state);
  const input = "Explain our CI check for the release handoff.";
  await page.getByLabel("What needs to be done?").fill(input);
  await button(page, "Start conversation").click();
  await page.getByText(question.text, { exact: true }).waitFor();
  const created = state.writes[0].data;
  assert.equal(created.kind, "EngineeringTask");
  assert.equal(created.metadata.namespace, ns);
  assert.match(created.metadata.name, /^task-[a-z0-9-]+$/);
  assert.deepEqual(created.spec, { requestedBy: owner, request: input, action: "elicit", answers: [] });
  const answer = "Read ci-run-restricted, keep the evidence marker and cite the outcome in the handoff.";
  await page.getByLabel("Your answer").fill(answer);
  await button(page, "Send answer").click();
  await page.getByRole("heading", { name: "Confirm the task brief" }).waitFor();
  assert.deepEqual(state.writes[1].data.spec.answers, [{ questionId: question.id, answer }]);
  assert.equal(await page.getByLabel("Project record name").inputValue(), suggestion.record);
  assert.equal(await page.getByRole("checkbox").isChecked(), true);
  for (const [label, value] of [["Outcome", brief.outcome], ["Context", brief.context], ["Constraints", brief.constraints], ["Acceptance criteria", brief.acceptance]]) {
    assert.equal(await page.getByLabel(label, { exact: true }).inputValue(), value);
  }
  const edited = "Mention the check and its observed status.";
  await page.getByLabel("Acceptance criteria").fill(edited);
  await page.getByRole("radio", { name: "Supplied report" }).check();
  await button(page, "Insert synthetic CI report").click();
  await page.getByRole("checkbox").uncheck();
  assert.equal(state.writes.length, 2);
  await button(page, "Confirm brief and build plan").click();
  const composition = section(page, "Agent composition");
  await composition.waitFor();
  assert.deepEqual(state.writes[2].data.spec, { action: "plan", planRevision: 1, brief: { ...brief, acceptance: edited }, requirements: supplied });
  assert.equal(await composition.getByRole("link", { name: "ci-brief-reader" }).getAttribute("href"), href("agents", "ci-brief-reader"));
  assert.equal(await composition.getByRole("link", { name: "cite-marker" }).count(), 0);
  assert.equal(await button(page, "Run on Substrate").isEnabled(), true);

  await page.getByRole("radio", { name: "Project record" }).check();
  await page.getByLabel("Project record name").fill("ci-run-restricted");
  await page.getByRole("checkbox").check();
  assert.equal(await button(page, "Run on Substrate").isDisabled(), true);
  await button(page, "Rebuild plan").click();
  await page.getByText("The record is outside the read grant.", { exact: true }).waitFor();
  assert.equal(await button(page, "Run on Substrate").isDisabled(), true);
  await composition.getByText("Changes from the previous plan").waitFor();
  assert.match(await composition.innerText(), /executor from ci-brief-reader to ci-summarizer/);
  assert.match(await composition.innerText(), /Added cite-marker/);
  await page.getByLabel("Project record name").fill("ci-run-4821");
  await button(page, "Rebuild plan").click();
  await composition.getByText("Resolved project composition").waitFor();
  assert.deepEqual(state.writes.at(-1).data.spec.requirements, { source: "project", record: "ci-run-4821", report: "", includeMarker: true });
  for (const name of Object.keys(parts)) assert.equal(await composition.getByRole("link", { name, exact: true }).getAttribute("href"), href("catalog", name));
  assert.equal(state.writes.filter(w => w.data.spec.action === "run").length, 0);
  await button(page, "Run on Substrate").click();
  await page.getByText("Running on Substrate.", { exact: false }).waitFor();
  const run = section(page, "Substrate run");
  const result = run.locator(".ht-result");
  await result.getByText("docs-links", { exact: true }).waitFor();
  assert.deepEqual(await result.locator("dt").allTextContents(), ["Check", "Outcome", "Marker"]);
  assert.deepEqual(await result.locator("dd").allTextContents(), ["docs-links", "passed", "DOCS-48"]);
  assert.doesNotMatch(await result.innerText(), /```/);
  assert.equal(await result.locator("pre").isVisible(), false);
  await result.getByText("Original output", { exact: true }).click();
  assert.equal(await result.locator("pre").textContent(), fencedResult);
  await result.getByText("Original output", { exact: true }).click();
  const denied = run.getByRole("listitem").filter({ has: page.getByText("GET outside grant", { exact: true }) });
  for (const [label, value] of [["Requested resource outside the grant", "fixture-report-restricted"],
    ["Verified UID of the allowed record", proof.uid], ["Verified resource version of the allowed record", proof.resourceVersion]]) {
    assert.equal(await denied.getByText(label, { exact: true }).locator("+ dd").innerText(), value);
  }
  const allowed = run.getByRole("listitem").filter({ has: page.getByText("read_ci_report", { exact: true }) });
  assert.equal(await allowed.getByText("uid", { exact: true }).locator("+ dd").innerText(), proof.uid);
  assert.equal(await allowed.getByText("resourceVersion", { exact: true }).locator("+ dd").innerText(), proof.resourceVersion);
  assert.deepEqual(state.writes.at(-1).data.spec, { action: "run" });
  for (const text of [receipt.agent, receipt.taskId, receipt.sessionId, "403", "Denied", "Evidence marker"]) await run.getByText(text, { exact: true }).waitFor();
  assert.equal(await run.getByRole("link", { name: "ci-summarizer" }).getAttribute("href"), href("agents", "ci-summarizer"));
  for (const name of Object.keys(parts)) assert.equal(await run.getByRole("link", { name, exact: true }).getAttribute("href"), href("catalog", name));
  assert.equal(await page.getByLabel("Verdict").inputValue(), "");
  assert.equal(await button(page, "Save evaluation").isDisabled(), true);
  await page.getByLabel("Verdict").selectOption("needs-work");
  await page.getByLabel("Evaluation comment").fill("Please include the handoff reference.");
  assert.equal(state.writes.some(write => write.data.spec.evaluation), false);
  await button(page, "Save evaluation").click();
  await page.getByText(`Recorded by ${owner}`, { exact: false }).waitFor();
  assert.deepEqual(state.writes.at(-1).data.spec, { evaluation: { verdict: "needs-work", comment: "Please include the handoff reference." } });
});

test("an inferred supplied report stays editable and confirmation persists the owner's changes", async t => {
  const state = fixture();
  const obj = record("supplied-dialogue", "AwaitingConfirmation");
  obj.spec = { requestedBy: owner, request: "Summarize the attached report", answers: [], action: "elicit" };
  obj.status.suggestedRequirements = { ...supplied, includeMarker: true };
  state.tasks.set(obj.metadata.name, obj);
  const page = await openTask(t, state, obj.metadata.name);
  await page.getByRole("heading", { name: "Confirm the task brief" }).waitFor();
  assert.equal(await page.getByLabel("Report text").inputValue(), sample);
  assert.equal(await page.getByRole("checkbox").isChecked(), true);
  const edited = "check=api-docs result=passed marker=DOCS-71";
  await page.getByLabel("Report text").fill(edited);
  assert.equal(state.writes.length, 0);
  await button(page, "Confirm brief and build plan").click();
  await page.getByRole("heading", { name: "Agent composition" }).waitFor();
  assert.deepEqual(state.writes[0].data.spec.requirements, { ...supplied, includeMarker: true, report: edited });
});

test("rebuilding unchanged inputs rechecks external catalog availability using a fresh plan revision each time", async t => {
  const state = fixture();
  const obj = record("catalog-change");
  state.tasks.set(obj.metadata.name, obj);
  const page = await openTask(t, state, obj.metadata.name);
  await page.getByRole("heading", { name: "Agent composition" }).waitFor();
  state.disabledComponent = true;
  await button(page, "Rebuild plan").click();
  await page.getByText("A required catalog component is disabled.").waitFor();
  assert.equal(await button(page, "Run on Substrate").isDisabled(), true);
  assert.deepEqual(state.writes[0].data.spec, { action: "plan", planRevision: 1, brief, requirements: supplied });
  state.disabledComponent = false;
  await button(page, "Rebuild plan").click();
  await page.locator(".ht-phase[data-phase=Planned]").waitFor();
  assert.equal(await button(page, "Run on Substrate").isEnabled(), true);
  assert.deepEqual(state.writes[1].data.spec, { ...state.writes[0].data.spec, planRevision: 2 });
});

test("a stale generation, replaced UID, changed session or rejected PATCH requires reviewing the current task", async t => {
  const state = fixture();
  const obj = record("existing");
  state.tasks.set("existing", obj);
  obj.status.observedGeneration = 0;
  const page = await openTask(t, state, "existing");
  await page.getByRole("heading", { name: "Processing this revision" }).waitFor();
  assert.equal(await button(page, "Run on Substrate").count(), 0);
  obj.status.observedGeneration = 1;
  await button(page, "Reload task").click();
  await page.getByRole("heading", { name: "Agent composition" }).waitFor();
  for (const change of ["uid", "resourceVersion", "username"]) {
    if (change === "username") state.username = "another-reader";
    else obj.metadata[change] += "-new";
    await button(page, "Run on Substrate").click();
    await page.getByRole("alert").filter({ hasText: "changed" }).waitFor();
    assert.equal(await button(page, "Run on Substrate").isDisabled(), true);
    assert.equal(state.writes.length, 0);
    state.username = owner;
    await button(page, "Reload task").click();
  }
  for (const [code, message] of [[409, "task changed"], [403, "denied permission"]]) {
    state.patchError = code;
    await button(page, "Run on Substrate").click();
    await page.getByRole("alert").filter({ hasText: message }).waitFor();
    assert.equal(await button(page, "Run on Substrate").isDisabled(), true);
    await button(page, "Reload task").click();
  }
  assert.equal(state.writes.length, 2);
});

test("a direct-linked run is inspectable by another reader and a system identity cannot create a task", async t => {
  const state = fixture();
  const obj = record("done", "Succeeded");
  const plainResult = "The docs-links check passed (DOCS-48).";
  obj.status.run = { ...receipt, result: plainResult };
  state.tasks.set("done", obj);
  state.username = "fixture-project-reader";
  const page = await openTask(t, state, "done");
  await page.getByText(plainResult, { exact: true }).waitFor();
  assert.equal(await page.getByText("Original output", { exact: true }).count(), 0);
  await page.getByText("Waiting for the task owner to evaluate the delivery.").waitFor();
  assert.equal(await button(page, "Save evaluation").count(), 0);
  assert.equal(await page.getByLabel("Verdict").count(), 0);
  await page.getByRole("link", { name: "All tasks" }).click();
  state.username = "system:anonymous";
  state.groups = ["system:unauthenticated"];
  await page.getByLabel("What needs to be done?").fill("A free-form request.");
  await button(page, "Start conversation").click();
  await page.getByRole("alert").filter({ hasText: "verify a signed-in user" }).waitFor();
  assert.equal(state.writes.length, 0);
});

test("the standalone task link requires the configured cluster, namespace and trusted origin", async t => {
  const { page } = await openDashboard(browser, t, fixture());
  const result = await page.evaluate(({cluster, ns}) => {
    const to = (c, n) => window.HybridTeamTaskUI.workspaceLink(c, n, "demo")?.props.href || null;
    const config = { origin: "http://127.0.0.1:18471", cluster, namespace: ns };
    const empty = to(cluster, ns);
    window.HybridTeamWorkspaceConfig = config;
    const target = to(cluster, ns);
    const other = [to(cluster, "elsewhere"), to("another-cluster", ns)];
    window.HybridTeamWorkspaceConfig = { ...config, origin: "http://example.test" };
    return { empty, target, other, insecure: to(cluster, ns) };
  }, { cluster, ns });
  assert.deepEqual(result, { empty: null, target: "http://127.0.0.1:18471/#/task/demo", other: [null, null], insecure: null });
});
