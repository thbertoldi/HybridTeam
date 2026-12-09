const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const path = require("node:path");
const yaml = require("yaml");

const chart = path.resolve(__dirname, "../../charts/hybridteam-rancher");
const rendered = yaml.parseAllDocuments(execFileSync("helm", ["template", "hybridteam", chart], { encoding: "utf8" })).map(doc => doc.toJS());
const assets = rendered.find(resource => resource.kind === "ConfigMap").data;
const manifest = JSON.parse(assets["package.json"]);
const cluster = "c-m-test";
const ns = "project-a";

async function openDashboard(browser, t, data) {
  const page = await browser.newPage();
  t.after(() => page.close());
  page.setDefaultTimeout(4500);
  const errors = [];
  page.on("pageerror", error => errors.push(error.message));
  t.after(() => assert.deepEqual(errors, []));
  await page.setContent('<main id="app"></main>');
  await page.addScriptTag({ path: require.resolve("vue/dist/vue.runtime.global.prod.js") });
  await page.addScriptTag({ path: path.join(path.dirname(require.resolve("vue-router/package.json")), "dist/vue-router.global.prod.js") });
  await page.addScriptTag({ content: assets[manifest.main] });
  await page.exposeFunction("kubeRequest", data.request);
  await page.evaluate(async ({ version, cluster }) => {
    const { h, createApp, reactive } = Vue;
    const { RouterView, RouterLink, createRouter, createMemoryHistory } = VueRouter;
    const router = createRouter({ history: createMemoryHistory("/dashboard"), routes: [
      { name: "default", path: "/", component: RouterView, meta: { requiresAuthentication: true }, children: [
        { name: "explorer", path: "/c/:cluster/explorer", component: { render: () => h("h1", "Cluster Explorer") } },
        { name: "c-cluster-product-resource", path: "/c/:cluster/:product/:resource", component: async () => ({ render() { return h("h1", this.$route.params.resource); } }) }
      ] }
    ] });
    const getters = reactive({ clusterReady: true, clusterId: cluster, namespaceFilters: [] });
    const store = { getters, async dispatch(action, options) {
      if (action !== "cluster/request") throw new Error(`Unexpected action ${action}`);
      const result = await window.kubeRequest(options);
      if (result.error) throw result.error;
      return result;
    } };
    const pages = [], menus = [], products = [];
    let productHome;
    const extension = {
      addL10n() {}, addProduct(module) { products.push(module); },
      addRoutes(routes) { for (const { parent, route } of routes) router.addRoute(parent, route); },
      DSL() { return { product(config) { productHome = config.to; }, virtualType(page) { pages.push(page); }, basicType(names) { menus.push(...names); }, configureType() {} }; }
    };
    window[`hybridteam-${version}`].default(extension);
    for (const module of products) module.init(extension, store);
    await router.push({ name: "explorer", params: { cluster } });
    const app = createApp({ render() { return h("div", [
      h("nav", menus.map(name => {
        const { label, route } = pages.find(page => page.name === name);
        return h(RouterLink, { to: { ...route, params: { ...route.params, cluster } } }, () => label);
      })), h(RouterView)
    ]); } });
    app.config.globalProperties.$store = store;
    app.use(router);
    app.mount("#app");
    window.selectFilters = ids => { getters.namespaceFilters = ids; };
    window.visitCluster = id => router.push({ name: "c-cluster-hybridteam-cases", params: { cluster: id } });
    window.openTasks = name => router.push({ name: "c-cluster-hybridteam-tasks", params: { cluster }, query: name ? { task: name } : {} });
    window.openProduct = () => router.push({ ...productHome, params: { cluster } });
    window.previousPage = () => router.back();
    window.currentLookup = () => router.currentRoute.value.fullPath;
  }, { version: manifest.version, cluster });
  return { page, data };
}

const scoped = (page, filters = [`ns://${ns}`]) => page.evaluate(ids => window.selectFilters(ids), filters);
module.exports = { openDashboard, scoped, chart, rendered, manifest, ns, cluster };
