const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const { after, before, test } = require("node:test");
const { chromium } = require("playwright");
const yaml = require("yaml");

const cluster = "c-catalog-test";
const namespace = "project-demo";
const collection = `/k8s/clusters/${cluster}/apis/hybridteam.local/v1alpha1/namespaces/${namespace}/catalogentries`;
const review = `/k8s/clusters/${cluster}/apis/authorization.k8s.io/v1/selfsubjectaccessreviews`;
const kagent = `/k8s/clusters/${cluster}/apis/api.kagent.dev/v1alpha3/namespaces/kagent`;
const chart = path.resolve(__dirname, "../../charts/hybridteam-catalog");
const records = yaml.parseAllDocuments(execFileSync("helm", [
  "template", "hybridteam-catalog", chart, "--set", `workflow.enabled=true,workflow.projectNamespace=${namespace}`,
  "--show-only", "templates/project-components.yaml"
], { encoding: "utf8" })).map(doc => doc.toJS());
let browser;
before(async () => { browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH }); });
after(async () => { await browser?.close(); });

async function start(t, { mayPatch = false, canReadRuntime = true, edit = () => {}, route = "agents", entry = "" } = {}) {
  const entries = structuredClone(records);
  for (const e of entries) Object.assign(e.metadata, { generation: 1, resourceVersion: "14", uid: `${e.metadata.name}-uid` });
  edit(entries);
  const calls = [];
  const page = await browser.newPage({ viewport: { width: 1150, height: 850 } });
  t.after(() => page.close());
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  t.after(() => assert.deepEqual(errors, []));
  await page.exposeFunction("requestCatalog", async ({ method = "get", url, data, headers }) => {
    calls.push({ method, url, data, headers });
    if (url === collection && method === "get") return { items: entries };
    for (const name of ["hybridteam-ci-supplied", "hybridteam-ci-reader", "hybridteam-engineering", "hybridteam-engineering-compatible"]) {
      const metadata = { name, namespace: "kagent", generation: 2 };
      if (url === `${kagent}/agents/${name}`) return canReadRuntime ? {
        metadata, spec: { template: { ref: { name } }, harnessRef: { name: "actual-harness" } },
        status: { conditions: [{ type: "Ready", status: "True", observedGeneration: 2 }] }
      } : { error: { code: 403 } };
      if (url === `${kagent}/agenttemplates/${name}`) return {
        metadata, spec: { modelConfig: { name: "actual-model-binding" }, tools: name.endsWith("reader") ?
          [{ mcp: { server: { name: "ci-connector" }, tools: ["read_ci_report"] } }] : [] }
      };
    }
    if (url === review && method === "post") return { status: { allowed: mayPatch } };
    if (url.startsWith(collection + "/") && method === "patch" && mayPatch) {
      const target = entries.find(item => item.metadata.name === url.slice(collection.length + 1));
      if (target.metadata.resourceVersion !== data.metadata.resourceVersion || target.metadata.uid !== data.metadata.uid) return { error: { code: 409 } };
      target.spec.enabled = data.spec.enabled;
      target.metadata.resourceVersion = String(Number(target.metadata.resourceVersion) + 1);
      target.metadata.generation += 1;
      return target;
    }
    throw Error(`Unexpected ${method} ${url}`);
  });
  await page.setContent('<main id="application"></main>');
  await page.addScriptTag({ path: require.resolve("vue/dist/vue.runtime.global.prod.js") });
  await page.addScriptTag({ path: path.join(path.dirname(require.resolve("vue-router/package.json")), "dist/vue-router.global.prod.js") });
  await page.addScriptTag({ path: path.resolve(__dirname, "../../charts/hybridteam-rancher/files/catalog-view.js") });
  await page.evaluate(async ({ cluster, namespace, route, entry }) => {
    const views = window.HybridTeamCatalogView;
    const router = VueRouter.createRouter({ history: VueRouter.createMemoryHistory("/dashboard"), routes: ["Agents", "Catalog"].map(kind => ({
      path: `/c/:cluster/hybridteam/${kind.toLowerCase()}`, name: `c-cluster-hybridteam-${kind.toLowerCase()}`, component: views[kind],
      props: params => ({ cluster: params.params.cluster, namespace })
    })) });
    const app = Vue.createApp({ render() { return Vue.h(VueRouter.RouterView); } });
    app.config.globalProperties.$store = { dispatch: async (method, args) => {
      if (method !== "cluster/request") throw Error("Unrecognized store dispatch");
      const value = await window.requestCatalog(args);
      if (value.error) throw value.error;
      return value;
    } };
    app.use(router);
    await router.replace({ name: `c-cluster-hybridteam-${route}`, params: { cluster }, query: entry ? { entry } : {} });
    await router.isReady();
    app.mount("#application");
  }, { cluster, namespace, route, entry });
  return { page, calls, entries };
}

test("project agent profiles expose their versioned composition and navigable definitions from the project catalog", async t => {
  const { page, calls } = await start(t);
  await page.getByRole("link", { name: "Software engineering executor", exact: true }).click();
  const engineering = page.getByRole("table", { name: "Live kagent bindings" });
  assert.match(await engineering.innerText(), /Engineering deliverable/);
  assert.match(await engineering.innerText(), /actual-model-binding/);
  await page.getByRole("link", { name: "All agents" }).click();
  await page.getByRole("link", { name: "CI report analyst", exact: true }).waitFor();
  assert.equal(await page.getByRole("link", { name: "Task elicitor", exact: true }).count(), 1);
  await page.getByRole("link", { name: "Attached CI report reader", exact: true }).click();
  const attached = page.getByRole("table", { name: "Agent component configuration" });
  assert.equal(await attached.getByRole("row").count(), 5);
  assert.match(await attached.innerText(), /Extract CI outcome/);
  assert.doesNotMatch(await attached.innerText(), /Cite the evidence marker|Read project CI report/);
  await page.getByRole("link", { name: "All agents" }).click();
  await page.getByRole("link", { name: "CI report analyst", exact: true }).click();
  const runtime = page.getByRole("table", { name: "Live kagent bindings" });
  const liveTool = runtime.getByRole("row").filter({ hasText: "Project report" });
  assert.match(await liveTool.innerText(), /actual-harness/);
  assert.match(await liveTool.innerText(), /actual-model-binding/);
  assert.match(await liveTool.innerText(), /ci-connector · read_ci_report/);
  assert.match(await liveTool.innerText(), /Ready/);
  assert.match(await runtime.getByRole("row").filter({ hasText: "Supplied report" }).innerText(), /None/);
  const table = page.getByRole("table", { name: "Agent component configuration" });
  const tool = table.getByRole("row").filter({ has: page.getByRole("link", { name: "Read project CI report" }) });
  assert.match(await tool.innerText(), /1\.0\.0/);
  assert.match(await tool.innerText(), /must retrieve/);
  assert.equal(await table.getByRole("row").count(), 9);
  await tool.getByRole("link").click();
  await page.getByRole("heading", { name: "Read project CI report", exact: true }).waitFor();
  assert.match(await page.locator("body").innerText(), /read_ci_report/);
  assert.match(await page.locator("body").innerText(), /ci-read-grant/);
  assert.equal(await page.getByRole("button", { name: "Disable for project planning" }).count(), 0);
  const back = page.getByRole("link", { name: "CI report analyst" });
  assert.match(await back.getAttribute("href"), /\/agents\?entry=ci-summarizer$/);
  await back.click();
  await page.getByRole("link", { name: "All agents" }).click();
  await page.getByRole("link", { name: "Task elicitor", exact: true }).click();
  const elicitor = page.getByRole("table", { name: "Agent component configuration" });
  assert.match(await elicitor.innerText(), /Task clarification controller/);
  assert.equal(await elicitor.getByRole("link", { name: "Read project CI report" }).count(), 0);
  assert.ok(calls.filter(c => c.method === "get").every(c => c.url === collection || c.url.startsWith(`${kagent}/`)));
});

test("search, categories, changed bindings and namespace isolation", async t => {
  const { page } = await start(t, { route: "catalog", canReadRuntime: false, edit(entries) {
    const model = entries.find(e => e.metadata.name === "qwen-coder");
    model.spec.version = "next";
    model.spec.enabled = false;
    entries.push({ metadata: { namespace: "another-tenant", name: "other-agent" }, spec: { displayName: "Other tenant agent", category: "Agent" } });
  } });
  await page.getByRole("heading", { name: "Component catalog" }).waitFor();
  await page.getByLabel("Category", { exact: true }).selectOption("Tool");
  assert.deepEqual(await page.getByRole("table").getByRole("link").allTextContents(), ["Read project CI report"]);
  await page.getByLabel("Category", { exact: true }).selectOption("");
  await page.getByRole("searchbox").fill("agent.execute");
  assert.deepEqual(await page.getByRole("table").getByRole("link").allTextContents(), ["kagent default harness"]);
  await page.getByRole("searchbox").fill("Other tenant");
  await page.getByText("No entries match the selected filters.").waitFor();
  await page.getByRole("searchbox").fill("CI report analyst");
  await page.getByRole("link", { name: "CI report analyst" }).click();
  await page.getByText("Your Rancher account cannot read this binding.").first().waitFor();
  const row = page.getByRole("table", { name: "Agent component configuration" }).getByRole("row").filter({ has: page.getByRole("link", { name: "Qwen2.5-Coder 7B" }) });
  const info = await row.innerText();
  assert.match(info, /7b/);
  assert.match(info, /Project has next/);
  assert.match(info, /Disabled in this project/);
});

test("an authorized availability edit uses the displayed object and conflicts require a reload", async t => {
  const { page, calls, entries } = await start(t, { mayPatch: true, route: "catalog", entry: "read-ci-report" });
  await page.getByRole("button", { name: "Disable for project planning" }).click();
  await page.getByText("Disabled for project planning.", { exact: true }).waitFor();
  assert.deepEqual(calls.find(c => c.method === "patch").data, { metadata: { uid: "read-ci-report-uid", resourceVersion: "14" }, spec: { enabled: false } });
  assert.deepEqual(calls.find(c => c.method === "post").data.spec.resourceAttributes, { verb: "patch", group: "hybridteam.local", resource: "catalogentries", namespace, name: "read-ci-report" });
  entries.find(e => e.metadata.name === "read-ci-report").metadata.resourceVersion = "16";
  await page.getByRole("button", { name: "Enable for project planning" }).click();
  await page.getByRole("alert").filter({ hasText: "This entry changed" }).waitFor();
  assert.equal(await page.getByRole("button", { name: "Enable for project planning" }).count(), 0);
  await page.getByRole("button", { name: "Reload" }).click();
  await page.getByRole("button", { name: "Enable for project planning" }).waitFor();
});
