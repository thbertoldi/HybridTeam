// These views share the Rancher session and query only the selected project namespace.
(() => {
  const { h, resolveComponent } = window.Vue;
  const routes = { Agents: "c-cluster-hybridteam-agents", Catalog: "c-cluster-hybridteam-catalog" };
  const categories = ["Agent", "Model", "Harness", "Runtime", "Skill", "KnowledgeSource", "Tool", "Permission", "Integration", "Case"];
  const names = { KnowledgeSource: "Knowledge source" };
  const label = category => names[category] || category;
  const settingsLabels = { externalTools: "External tools", workerPool: "Worker pool", contentType: "Content type", harnessRef: "Harness reference" };

  const styles = `
    .ht-catalog { max-width: 1220px; color: var(--body-text, inherit); }
    .ht-catalog * { box-sizing: border-box; }
    .ht-catalog header, .ht-catalog p, .ht-catalog h1, .ht-catalog h2, .ht-catalog h3, .ht-catalog dl, .ht-catalog dt, .ht-catalog dd { margin: 0; }
    .ht-catalog h1 { font-size: 1.75rem; line-height: 1.2; }
    .ht-catalog h2 { font-size: 1.18rem; line-height: 1.4; }
    .ht-catalog h3 { font-size: 1.02rem; }
    .ht-catalog .ht-head { display: flex; gap: 16px; justify-content: space-between; align-items: flex-start; flex-wrap: wrap; margin-bottom: 24px; }
    .ht-catalog .ht-context { font-size: .92rem; margin-top: 6px; }
    .ht-catalog .ht-actions { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; }
    .ht-catalog .ht-find { display: flex; gap: 16px; margin: 0 0 18px; align-items: flex-end; flex-wrap: wrap; }
    .ht-catalog .ht-find label { display: grid; gap: 4px; font-weight: 600; }
    .ht-catalog input, .ht-catalog select { font: inherit; color: var(--body-text, inherit); background: var(--input-bg, transparent); border: 1px solid var(--input-border, #859099); border-radius: 4px; padding: 8px 10px; min-height: 38px; width: 100%; }
    .ht-catalog .ht-search { flex: 1 1 230px; max-width: 440px; }
    .ht-catalog .ht-type { flex: 0 1 200px; min-width: 155px; }
    .ht-catalog a { color: var(--link, #12647b); text-underline-offset: .18em; }
    .ht-catalog a:hover, .ht-catalog a:focus-visible { text-decoration: underline; }
    .ht-catalog :focus-visible { outline: 2px solid var(--primary, #167385); outline-offset: 2px; }
    .ht-catalog .ht-count { margin-bottom: 10px; font-size: .9rem; }
    .ht-catalog .ht-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 310px), 1fr)); gap: 16px; }
    .ht-catalog .ht-card, .ht-catalog .ht-panel { border: 1px solid var(--border, #c9d1d5); border-radius: 6px; padding: 18px 20px; background: var(--body-bg, transparent); }
    .ht-catalog .ht-card { display: flex; flex-direction: column; gap: 12px; border-top: 3px solid var(--primary, #167385); }
    .ht-catalog .ht-card p, .ht-catalog .ht-description { line-height: 1.55; max-width: 83ch; }
    .ht-catalog .ht-card h2 { font-size: 1.25rem; }
    .ht-catalog .ht-meta, .ht-catalog .ht-tags, .ht-catalog .ht-back { display: flex; flex-wrap: wrap; align-items: center; gap: 8px 14px; }
    .ht-catalog .ht-meta { font-size: .87rem; }
    .ht-catalog .ht-enabled, .ht-catalog .ht-disabled, .ht-catalog .ht-tag { display: inline-block; font-size: .85rem; line-height: 1.35; padding: 3px 8px; border: 1px solid var(--border, #c9d1d5); border-radius: 4px; }
    .ht-catalog .ht-enabled { border-color: var(--success, #338064); }
    .ht-catalog .ht-error, .ht-catalog .ht-warning { color: var(--error, #aa321f); }
    .ht-catalog .ht-summary { display: grid; grid-template-columns: max-content minmax(0, 1fr); gap: 6px 14px; padding-top: 12px; border-top: 1px solid var(--border, #c9d1d5); margin-top: auto; }
    .ht-catalog dt { font-weight: 600; }
    .ht-catalog dd, .ht-catalog code, .ht-catalog td, .ht-catalog th { overflow-wrap: anywhere; }
    .ht-catalog .ht-scroll { overflow-x: auto; }
    .ht-catalog table { width: 100%; border-collapse: collapse; text-align: left; }
    .ht-catalog tr { border-bottom: 1px solid var(--border, #c9d1d5); }
    .ht-catalog td, .ht-catalog th { padding: 10px 12px 10px 0; vertical-align: top; }
    .ht-catalog thead th { font-weight: 600; font-size: .9rem; }
    .ht-catalog tbody th { font-weight: 600; min-width: 110px; }
    .ht-catalog td small, .ht-catalog th small { display: block; margin-top: 4px; font-weight: 400; font-size: .85rem; }
    .ht-catalog .ht-back { margin-bottom: 14px; }
    .ht-catalog .ht-description { margin: 10px 0 18px; }
    .ht-catalog .ht-detailgrid { display: grid; grid-template-columns: minmax(0, 2.1fr) minmax(225px, 1fr); align-items: start; gap: 18px; margin-top: 18px; }
    .ht-catalog .ht-stack { display: grid; min-width: 0; gap: 16px; }
    .ht-catalog .ht-panel > :is(h2,h3) { margin-bottom: 12px; }
    .ht-catalog .ht-spec { display: grid; gap: 12px; }
    .ht-catalog .ht-spec dt { font-size: .88rem; margin-bottom: 2px; }
    .ht-catalog .ht-spec dd { white-space: pre-wrap; line-height: 1.45; }
    .ht-catalog .ht-status { border: 1px solid var(--border, #c9d1d5); border-radius: 5px; padding: 16px; margin: 12px 0; }
    @media (max-width: 850px) { .ht-catalog .ht-detailgrid { grid-template-columns: minmax(0,1fr); } }
    @media (max-width: 540px) { .ht-catalog .ht-card, .ht-catalog .ht-panel { padding: 12px; } .ht-catalog .ht-find { gap: 8px; } }
  `;

  function nav(to, text, extra = {}) {
    return h(resolveComponent("RouterLink"), { ...extra, to }, { default: () => text });
  }

  function entryLink(entry, cluster, text = entry.spec.displayName) {
    const name = entry.spec.category === "Agent" ? routes.Agents : routes.Catalog;
    return nav({ name, params: { cluster }, query: { entry: entry.metadata.name } }, text);
  }

  function availability(entry) {
    if (entry.spec.category === "Case") return "Case review";
    if (entry.spec.enabled === true) return "Enabled";
    if (entry.spec.enabled === false) return "Disabled";
    return "Unspecified";
  }

  function badge(entry) {
    const text = availability(entry);
    return h("span", { class: text === "Enabled" ? "ht-enabled" : "ht-disabled" }, text);
  }

  function definitionList(rows, className = "ht-spec") {
    return h("dl", { class: className }, rows.filter(([, value]) => value !== undefined && value !== null).map(([key, value]) =>
      h("div", { key }, [h("dt", key), h("dd", value)])));
  }

  function table(title, headings, rows) {
    return h("div", { class: "ht-scroll" }, [
      h("table", { "aria-label": title }, [
        h("thead", [h("tr", headings.map(text => h("th", { scope: "col" }, text)))]),
        h("tbody", rows)
      ])
    ]);
  }

  function panel(title, content) {
    return h("section", { class: "ht-panel" }, [h("h2", title), content]);
  }

  function settingTitle(key) {
    const plain = key.replace(/([a-z0-9])([A-Z])/g, "$1 $2");
    return settingsLabels[key] || plain.charAt(0).toUpperCase() + plain.slice(1).toLowerCase();
  }

  function sourceReference(entry, cluster) {
    const ref = entry.spec.reference;
    if (/^https?:\/\//i.test(ref)) {
      return h("a", { href: ref, target: "_blank", rel: "noopener noreferrer" }, ref);
    }
    const source = /^k8s:\/\/([a-z0-9.-]+)\/([a-z0-9]+)\/namespaces\/([a-z0-9.-]+)\/([a-z]+)\/([a-z0-9.-]+)$/.exec(ref);
    const resources = { "api.kagent.dev/harnesses": "api.kagent.dev.harness", "api.kagent.dev/remotemcpservers": "api.kagent.dev.remotemcpserver",
      "ate.dev/workerpools": "ate.dev.workerpool", "core/configmaps": "configmap", "rbac.authorization.k8s.io/roles": "rbac.authorization.k8s.io.role" };
    const resource = source && resources[`${source[1]}/${source[4]}`];
    if (resource) {
      return [h("code", ref), h("div", [nav({ path: `/c/${encodeURIComponent(cluster)}/explorer/${resource}/${source[3]}/${source[5]}` }, "Open resource in Cluster Explorer")])];
    }
    return h("code", ref);
  }

  function targetName(ref) {
    const parts = typeof ref === "string" && /^([a-z0-9.-]+)\/([a-z0-9.-]+)$/.exec(ref);
    return parts && { namespace: parts[1], name: parts[2] };
  }

  function operations(tools) {
    return (tools || []).map(tool => {
      if (!tool.mcp) return Object.keys(tool).join(", ");
      const server = tool.mcp.server?.name || "MCP server";
      const listed = tool.mcp.tools;
      return Array.isArray(listed) && listed.length ? `${server} · ${listed.join(", ")}` : `${server} · all server operations`;
    });
  }

  const RuntimeBindings = {
    name: "HybridTeamRuntimeBindings",
    props: { cluster: String, settings: Object },
    data() { return { rows: [], loading: true, requestId: 0 }; },
    computed: {
      targets() {
        return [["Engineering deliverable", this.settings.briefAgent, this.settings.briefTemplate], ["Supplied report", this.settings.suppliedAgent, this.settings.suppliedTemplate],
          ["Project report", this.settings.projectAgent, this.settings.projectTemplate]].filter(([, agent, template]) => agent || template);
      },
      scope() { return JSON.stringify([this.cluster, this.targets]); }
    },
    watch: { scope: { immediate: true, handler() { this.load(); } } },
    beforeUnmount() { this.requestId++; },
    methods: {
      async resource(plural, ref) {
        const { namespace, name } = targetName(ref) || {};
        if (!name) throw new Error("The registered binding has an invalid namespace or name.");
        const url = `/k8s/clusters/${encodeURIComponent(this.cluster)}/apis/api.kagent.dev/v1alpha3/namespaces/${namespace}/${plural}/${name}`;
        const result = await this.$store.dispatch("cluster/request", { url });
        if (result?.metadata?.name !== name || result.metadata?.namespace !== namespace) throw new Error("The server returned another resource.");
        return result;
      },
      async inspect([title, agentRef, templateRef]) {
        try {
          const agent = agentRef && await this.resource("agents", agentRef);
          let observed = templateRef && !templateRef.includes("/") && this.settings.namespace ?
            `${this.settings.namespace}/${templateRef}` : templateRef;
          if (agent) {
            const ref = agent.spec?.template?.ref;
            observed = ref?.name ? `${ref.namespace || agent.metadata.namespace}/${ref.name}` : null;
          }
          const template = observed ? await this.resource("agenttemplates", observed) : null;
          const condition = agent?.status?.conditions?.find(item => item.type === "Ready");
          const state = !agent ? "Agent unspecified" : !condition ? "Unknown" :
            condition.observedGeneration !== agent.metadata.generation ? "Updating" : condition.status === "True" ? "Ready" :
              condition.status === "False" ? "Not ready" : "Unknown";
          return { title, agent: agentRef, template: observed, state, reason: state !== "Ready" && condition?.reason, harness: agent?.spec?.harnessRef?.name,
            model: template?.spec?.modelConfig?.name, operations: template ? operations(template.spec?.tools) : null };
        } catch (err) {
          const status = err?._status || err?.response?.status || err?.code;
          const error = status === 403 ? "Your Rancher account cannot read this binding." :
            status === 404 ? "This binding is missing at the destination." : `Unable to inspect this binding. ${err?.message || ""}`;
          return { title, agent: agentRef, template: templateRef, error };
        }
      },
      async load() {
        const id = ++this.requestId;
        this.loading = true;
        this.rows = [];
        const rows = await Promise.all(this.targets.map(this.inspect));
        if (id === this.requestId) { this.rows = rows; this.loading = false; }
      },
      explorer(kind, ref) {
        const target = targetName(ref);
        return target && nav({ path: `/c/${encodeURIComponent(this.cluster)}/explorer/api.kagent.dev.${kind}/${target.namespace}/${target.name}` }, target.name);
      }
    },
    render() {
      if (this.loading) return h("p", { role: "status" }, "Reading bindings from kagent…");
      return table("Live kagent bindings", ["Input source and agent", "Runtime state", "Harness and model", "External operations"], this.rows.map(row =>
        h("tr", { key: row.title }, [
          h("th", { scope: "row" }, [row.title, row.agent && h("small", [this.explorer("agent", row.agent)])]),
          ...(row.error ? [h("td", { colspan: 3 }, row.error)] : [
            h("td", [row.state, row.reason && h("small", row.reason)]), h("td", [row.harness || "Unspecified", h("small", row.model || "Unspecified"),
              row.template && h("small", ["Template ", this.explorer("agenttemplate", row.template)])]),
            h("td", row.operations ? row.operations.length ? row.operations.map(op => h("div", op)) : "None" : "Unspecified")
          ])
        ])));
    }
  };

  function view(mode) {
    const agentView = mode === "Agents";
    const heading = agentView ? "Agents" : "Component catalog";
    return {
      name: agentView ? "HybridTeamAgentProfiles" : "HybridTeamComponentCatalog",
      props: { cluster: String, namespace: String },
      data() { return {
        entries: [], error: "", loading: true, requestId: 0, search: "", category: "",
        accessRequest: 0, canManage: false, saving: false, editNote: "", editError: ""
      }; },
      computed: {
        scope() { return JSON.stringify([this.cluster, this.namespace]); },
        byName() { return new Map(this.entries.map(entry => [entry.metadata.name, entry])); },
        chosenId() { return typeof this.$route.query.entry === "string" ? this.$route.query.entry : ""; },
        chosen() {
          const entry = this.byName.get(this.chosenId);
          return entry && (!agentView || entry.spec.category === "Agent") ? entry : null;
        },
        editScope() { return JSON.stringify([this.cluster, this.namespace, this.chosen?.metadata.uid, this.chosenId]); },
        candidates() { return this.entries.filter(entry => !agentView || entry.spec.category === "Agent"); },
        types() { return categories.filter(category => this.candidates.some(entry => entry.spec.category === category)); },
        filtered() {
          const text = this.search.trim().toLowerCase();
          return this.candidates.filter(({ metadata, spec }) => (!this.category || spec.category === this.category) &&
            (!text || [metadata.name, spec.displayName, spec.version, spec.description, label(spec.category), ...(spec.capabilities || [])]
              .some(value => typeof value === "string" && value.toLowerCase().includes(text))));
        }
      },
      watch: {
        scope: { immediate: true, handler() { this.category = this.search = ""; this.load(); } },
        editScope() { this.checkEditAccess(); }
      },
      beforeUnmount() { this.requestId++; this.accessRequest++; },
      methods: {
        async checkEditAccess() {
          const check = ++this.accessRequest;
          this.canManage = this.saving = false;
          this.editNote = this.editError = "";
          const entry = this.chosen;
          if (!entry || entry.spec.category === "Case" || typeof entry.spec.enabled !== "boolean" ||
              entry.metadata.labels?.["app.kubernetes.io/part-of"] !== "hybridteam") return;
          try {
            const review = await this.$store.dispatch("cluster/request", {
              method: "post", url: `/k8s/clusters/${encodeURIComponent(this.cluster)}/apis/authorization.k8s.io/v1/selfsubjectaccessreviews`,
              data: { apiVersion: "authorization.k8s.io/v1", kind: "SelfSubjectAccessReview",
                spec: { resourceAttributes: { verb: "patch", group: "hybridteam.local", resource: "catalogentries",
                  namespace: this.namespace, name: entry.metadata.name } } }
            });
            if (check === this.accessRequest) this.canManage = review.status?.allowed === true;
          } catch {
            if (check === this.accessRequest) this.editError = "Could not verify permission to change project availability.";
          }
        },
        async changeAvailability() {
          const entry = this.chosen;
          if (!this.canManage || this.saving || !entry?.metadata.uid || !entry.metadata.resourceVersion || entry.spec.category === "Case") return;
          const scope = this.editScope;
          const enabled = !entry.spec.enabled;
          this.saving = true;
          this.editNote = this.editError = "";
          try {
            const url = `/k8s/clusters/${encodeURIComponent(this.cluster)}/apis/hybridteam.local/v1alpha1/namespaces/${encodeURIComponent(this.namespace)}/catalogentries/${encodeURIComponent(entry.metadata.name)}`;
            const updated = await this.$store.dispatch("cluster/request", { method: "patch", url,
              headers: { "Content-Type": "application/merge-patch+json" },
              data: { metadata: { uid: entry.metadata.uid, resourceVersion: entry.metadata.resourceVersion }, spec: { enabled } }
            });
            if (scope !== this.editScope) return;
            if (updated.metadata?.uid !== entry.metadata.uid || updated.metadata?.namespace !== this.namespace || updated.spec?.enabled !== enabled) {
              throw new Error("Reload the catalog to check the server's current value.");
            }
            this.entries = this.entries.map(item => item.metadata.uid === entry.metadata.uid ? updated : item);
            this.editNote = enabled ? "Enabled for project planning." : "Disabled for project planning.";
          } catch (err) {
            if (scope !== this.editScope) return;
            const code = err?._status || err?.response?.status || err?.code;
            this.canManage = false;
            this.editError = code === 409 || code === 422 ? "This entry changed. Reload and inspect the current revision." :
              code === 403 ? "Kubernetes denied the change. Your project permissions may have changed." :
                `Could not change project availability. ${err?.message || "Reload to try again."}`;
          } finally {
            if (scope === this.editScope) this.saving = false;
          }
        },
        async load() {
          const requestId = ++this.requestId;
          this.loading = true;
          this.error = "";
          this.entries = [];
          if (!this.cluster || this.cluster === "_" || !this.namespace) {
            this.error = "Select a cluster and one namespace in the Rancher header.";
            this.loading = false;
            return;
          }
          try {
            const url = `/k8s/clusters/${encodeURIComponent(this.cluster)}/apis/hybridteam.local/v1alpha1/namespaces/${encodeURIComponent(this.namespace)}/catalogentries`;
            const list = await this.$store.dispatch("cluster/request", { url });
            if (requestId !== this.requestId) return;
            if (!Array.isArray(list?.items)) throw new Error("The catalog returned an unexpected response.");
            this.entries = list.items.filter(entry => entry.metadata?.namespace === this.namespace && entry.metadata.name && entry.spec?.displayName && entry.spec.category)
              .sort((a, b) => a.spec.displayName.localeCompare(b.spec.displayName) || a.metadata.name.localeCompare(b.metadata.name));
          } catch (err) {
            if (requestId !== this.requestId) return;
            const status = err?._status || err?.response?.status || err?.code;
            this.error = status === 403 ? `Your Rancher account cannot list catalog entries in ${this.namespace}.` :
              status === 401 ? "Sign in to Rancher to read the selected project." : `Could not load the project catalog. ${err?.message || "Check the connection and reload."}`;
          } finally {
            if (requestId === this.requestId) this.loading = false;
          }
        },
        header() {
          return h("header", { class: "ht-head" }, [
            h("div", [h("h1", this.chosen?.spec.displayName || heading), h("p", { class: "ht-context" }, ["Namespace ", h("code", this.namespace)])]),
            h("button", { type: "button", class: "btn role-secondary", disabled: this.loading, onClick: this.load }, "Reload")
          ]);
        },
        agentCard(entry) {
          const ids = entry.spec.components || [];
          const components = ids.map(name => this.byName.get(name)).filter(Boolean);
          const config = [];
          for (const type of ["Model", "Harness"]) {
            const item = components.find(component => component.spec.category === type);
            if (item) config.push(h("dt", type), h("dd", entryLink(item, this.cluster)));
          }
          config.push(h("dt", "Components"), h("dd", String(ids.length)));
          return h("article", { key: entry.metadata.name, class: "ht-card" }, [
            h("div", { class: "ht-meta" }, [entry.spec.settings?.role, h("span", ["Version ", h("code", entry.spec.version)]), badge(entry)]),
            h("h2", [entryLink(entry, this.cluster)]),
            entry.spec.description && h("p", entry.spec.description), h("dl", { class: "ht-summary" }, config)
          ]);
        },
        listings() {
          const filtered = this.filtered;
          return [
            h("div", { class: "ht-find" }, [
              h("label", { class: "ht-search" }, ["Search", h("input", { type: "search", value: this.search,
                placeholder: agentView ? "Agent name or capability" : "Component name or capability", onInput: event => { this.search = event.target.value; } })]),
              !agentView && h("label", { class: "ht-type" }, ["Category", h("select", { "aria-label": "Category", value: this.category, onChange: event => { this.category = event.target.value; } },
                [h("option", { value: "" }, "All categories"), ...this.types.map(type => h("option", { value: type }, label(type)))])])
            ]),
            h("p", { class: "ht-count", role: "status" }, `${filtered.length} ${agentView ? (filtered.length === 1 ? "agent" : "agents") : (filtered.length === 1 ? "catalog entry" : "catalog entries")}`),
            !filtered.length ? h("p", { class: "ht-status" }, this.candidates.length ? "No entries match the selected filters." : `No ${agentView ? "agents" : "catalog entries"} have been registered in this namespace.`) :
              agentView ? h("div", { class: "ht-grid" }, filtered.map(this.agentCard)) :
                table("Project catalog entries", ["Name", "Category", "Version", "Project availability"], filtered.map(entry =>
                  h("tr", { key: entry.metadata.name }, [
                    h("th", { scope: "row" }, [entryLink(entry, this.cluster), entry.spec.description && h("small", entry.spec.description)]),
                    h("td", label(entry.spec.category)), h("td", [h("code", entry.spec.version)]), h("td", [badge(entry)])
                  ])))
          ];
        },
        composition(entry) {
          const { components = [], componentVersions = {}, componentConditions = {} } = entry.spec;
          if (!components.length) return h("p", "This profile has no registered component bindings.");
          return table("Agent component configuration", ["Component", "Version", "When selected"], components.map(id => {
            const item = this.byName.get(id);
            const pinned = componentVersions[id];
            const notes = [];
            if (!item) notes.push("Missing in this project");
            else {
              if (item.spec.enabled === false) notes.push("Disabled in this project");
              if (pinned && pinned !== item.spec.version) notes.push(`Project has ${item.spec.version}`);
            }
            return h("tr", { key: id }, [
              h("th", { scope: "row" }, item ? [entryLink(item, this.cluster), h("small", label(item.spec.category))] : [h("code", id)]),
              h("td", [h("code", pinned || item?.spec.version || "Unspecified"), notes.map(message => h("small", { class: "ht-warning" }, message))]),
              h("td", componentConditions[id] || "Every task")
            ]);
          }));
        },
        details(entry) {
          const { spec, metadata } = entry;
          const settings = Object.entries(spec.settings || {});
          const parents = this.entries.filter(item => item.spec.components?.includes(metadata.name));
          const agent = spec.category === "Agent";
          const tags = spec.capabilities || [];
          return [
            h("div", { class: "ht-meta" }, [h("span", label(spec.category)), h("span", ["Version ", h("code", spec.version)]), badge(entry),
              metadata.labels?.["hybridteam.local/dataset"] === "demonstration" && h("span", "Demonstration catalog")]),
            spec.description && h("p", { class: "ht-description" }, spec.description),
            h("div", { class: "ht-detailgrid" }, [
              h("div", { class: "ht-stack" }, [
                agent && (spec.settings?.briefAgent || spec.settings?.briefTemplate || spec.settings?.suppliedAgent || spec.settings?.projectAgent || spec.settings?.suppliedTemplate || spec.settings?.projectTemplate) &&
                  panel("Runtime bindings", h(RuntimeBindings, { cluster: this.cluster, settings: spec.settings })),
                agent && panel("Component configuration", this.composition(entry)),
                settings.length > 0 && panel("Configuration", definitionList(settings.map(([key, value]) => [settingTitle(key), value]))),
                tags.length > 0 && panel("Capabilities", h("div", { class: "ht-tags" }, tags.map(capability => h("code", { class: "ht-tag" }, capability)))),
                parents.length > 0 && panel("Used by", h("div", { class: "ht-actions" }, parents.map(parent => entryLink(parent, this.cluster))))
              ]),
              h("aside", { class: "ht-stack" }, [panel("Catalog record", definitionList([
                ["Entry", h("code", metadata.name)], ["Version", h("code", spec.version)],
                ["Generation", metadata.generation == null ? undefined : String(metadata.generation)], ["Source", sourceReference(entry, this.cluster)],
                ["Resource UID", metadata.uid ? h("code", metadata.uid) : undefined]
              ])),
              this.canManage && h("div", { class: "ht-actions" }, [
                h("button", { type: "button", class: "btn role-secondary", disabled: this.saving, onClick: this.changeAvailability },
                  this.saving ? "Saving…" : spec.enabled ? "Disable for project planning" : "Enable for project planning")
              ]),
              this.editNote && h("p", { role: "status" }, this.editNote),
              this.editError && h("p", { role: "alert", class: "ht-error" }, this.editError),
              spec.category === "Case" && nav({ name: "c-cluster-hybridteam-cases", params: { cluster: this.cluster } }, "Open Case reviews")])
            ])
          ];
        }
      },
      render() {
        const back = nav({ name: routes[mode], params: { cluster: this.cluster } }, agentView ? "All agents" : "Catalog entries");
        return h("section", { class: "ht-catalog" }, [
          h("style", styles), this.chosenId && h("nav", { class: "ht-back", "aria-label": "Catalog navigation" }, [back]),
          this.header(),
          this.error ? h("p", { role: "alert", class: "ht-status ht-error" }, this.error) :
            this.loading ? h("p", { role: "status" }, "Loading the project catalog…") :
              this.chosenId ? this.chosen ? this.details(this.chosen) :
                h("p", { class: "ht-status", role: "status" }, `The entry ${this.chosenId} is unavailable in this namespace.`) : this.listings()
        ]);
      }
    };
  }

  window.HybridTeamCatalogView = { Agents: view("Agents"), Catalog: view("Catalog") };
})();
