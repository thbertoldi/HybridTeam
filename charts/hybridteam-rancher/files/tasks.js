/* Project task entry and the shared controls used by the task detail page. */
(() => {
  const { h, resolveComponent } = window.Vue;
  const styles = __HYBRIDTEAM_TASK_CSS__;
  const apiVersion = "hybridteam.local/v1alpha1";
  const syntheticReport = "check=docs-links result=passed marker=DOCS-48";
  const exampleRecord = "ci-run-4821";
  const phaseLabels = { Clarifying: "Clarifying", AwaitingConfirmation: "Brief to confirm", Planned: "Planned", Blocked: "Blocked", Running: "Running", Succeeded: "Succeeded", Failed: "Failed" };

  function workspaceLink(cluster, namespace, name) {
    const config = window.HybridTeamWorkspaceConfig;
    if (!config?.origin || config.cluster !== cluster || config.namespace !== namespace) return null;
    let url;
    try { url = new URL(config.origin); } catch { return null; }
    const local = ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname);
    if ((url.protocol !== "https:" && !(local && url.protocol === "http:")) ||
        url.username || url.password || url.pathname !== "/" || url.search || url.hash) return null;
    url.hash = name ? "/task/" + encodeURIComponent(name) : "/studio";
    return h("a", { href: url.href, target: "_blank", rel: "noopener noreferrer", class: "ht-workspace-link" }, "Open in Task Studio");
  }

  function clusterApi(cluster) { return `/k8s/clusters/${encodeURIComponent(cluster)}/apis`; }
  function collection(cluster, namespace) {
    return `${clusterApi(cluster)}/${apiVersion}/namespaces/${encodeURIComponent(namespace)}/engineeringtasks`;
  }
  function request(vm, options) { return vm.$store.dispatch("cluster/request", options); }
  function inScope(vm) {
    const { clusterReady, clusterId, namespaceFilters } = vm.$store.getters;
    return vm.$route.name === "c-cluster-hybridteam-tasks" && vm.$route.params.cluster === vm.cluster &&
      clusterReady && vm.cluster === clusterId && namespaceFilters?.length === 1 && namespaceFilters[0] === `ns://${vm.namespace}`;
  }
  async function currentUser(vm) {
    const data = await request(vm, { url: `${clusterApi(vm.cluster)}/authentication.k8s.io/v1/selfsubjectreviews`, method: "post",
      data: { apiVersion: "authentication.k8s.io/v1", kind: "SelfSubjectReview" } });
    const user = data.status?.userInfo;
    if (!user?.username?.trim() || user.username.startsWith("system:") || !user.groups?.includes("system:authenticated")) {
      throw new Error("Kubernetes could not verify a signed-in user for this task.");
    }
    return user.username;
  }
  function statusCode(error) { return Number(error?._status || error?.response?.status || error?.code); }
  function errorText(error, action) {
    const code = statusCode(error);
    if (code === 401) return "The Rancher session expired. Sign in again and reload the task.";
    if (code === 403) return `Kubernetes denied permission to ${action}. ${error.message || "Check your project access."}`;
    if (code === 404) return `Could not ${action}. The requested project resource was not found.`;
    if (code === 409) return "The task changed. Reload it and review the current revision before submitting again.";
    return error?.message || `Could not ${action}. Check the connection and try again.`;
  }
  function link(cluster, page, label, query = {}, properties = {}) {
    const to = { name: `c-cluster-hybridteam-${page}`, params: { cluster }, query };
    return h(resolveComponent("RouterLink"), { ...properties, to }, () => label);
  }
  function entryLink(cluster, name, label = name, category = "") {
    const agent = category.toLowerCase() === "agent" || name === "ci-summarizer" || name === "task-elicitor";
    return link(cluster, agent ? "agents" : "catalog", label, { entry: name });
  }
  function button(label, onClick, disabled = false, primary = false) {
    return h("button", { type: "button", class: `btn ${primary ? "role-primary" : "role-secondary"}`, onClick, disabled }, label);
  }
  function panel(title, children, options = {}) {
    return h("section", { class: "ht-panel", ...options }, [h("h2", title), ...children]);
  }
  function field(label, control, hint) {
    return h("label", { class: "ht-field" }, [h("span", label), control, hint && h("small", hint)]);
  }
  function phaseBadge(phase) {
    return h("span", { class: "ht-phase", "data-phase": phase }, phaseLabels[phase] || phase || "Submitted");
  }
  function observed(task) {
    return Number.isSafeInteger(task?.metadata?.generation) && task.metadata.generation > 0 && task.status?.observedGeneration === task.metadata.generation;
  }
  function phaseOf(task) { return observed(task) ? task.status.phase : "Processing"; }
  function namedTask(task, namespace, name) {
    return task?.metadata?.namespace === namespace && task.metadata.name === name && !!task.metadata.uid && !!task.metadata.resourceVersion;
  }

  const exampleComponents = [
    ["Model", "qwen-coder"], ["Harnesses", "elicitation-harness", "kagent-default"], ["Runtime", "substrate-gvisor"],
    ["Skills", "compare-designs", "review-change", "write-documentation", "clarify-task", "summarize-ci", "cite-marker"], ["Project source", "project-ci-report"],
    ["Tool", "read-ci-report"], ["Grant", "ci-read-grant"]
  ];
  function exampleCatalog(cluster) {
    return h("aside", { class: "ht-stack", "aria-label": "Inspect the project executors" }, [
      panel("Inspect the project executors", [
        h("p", { class: "ht-muted" }, "Open a project record to see its version, configuration and dependencies."),
        h("div", { class: "ht-agent-line" }, [entryLink(cluster, "task-elicitor", "Task elicitor", "Agent"), h("small", "Clarifies the request")]),
        h("div", { class: "ht-agent-line" }, [entryLink(cluster, "engineering-executor", "Software engineering executor", "Agent"), h("small", "Adapts its skills to the confirmed deliverable")]),
        h("div", { class: "ht-agent-line" }, [entryLink(cluster, "ci-brief-reader", "Attached CI report reader", "Agent"), h("small", "Summarizes a supplied report")]),
        h("div", { class: "ht-agent-line" }, [entryLink(cluster, "ci-summarizer", "CI report analyst", "Agent"), h("small", "Can read a project record and cite its evidence marker")]),
        h("details", { class: "ht-disclosure" }, [h("summary", "Example components"),
          h("dl", { class: "ht-facts" }, exampleComponents.flatMap(([category, ...names]) => [h("dt", category),
            h("dd", { class: "ht-inline" }, names.map(name => entryLink(cluster, name))) ]))]),
        h("nav", { class: "ht-links", "aria-label": "Project catalog" }, [link(cluster, "agents", "All agents"), link(cluster, "catalog", "Browse catalog")])
      ])
    ]);
  }

  const Tasks = {
    name: "HybridTeamTasks", props: { cluster: String, namespace: String },
    data() { return { entries: [], text: "", example: false, loading: false, creating: false, listError: "", createError: "", draftName: "", active: true }; },
    computed: {
      selectedName() { return this.$route.query.task; },
      url() { return collection(this.cluster, this.namespace); }
    },
    watch: { selectedName: { immediate: true, handler(name) { if (!name) this.list(); } } },
    beforeUnmount() { this.active = false; },
    methods: {
      async list() {
        if (this.loading) return;
        this.loading = true;
        this.listError = "";
        try {
          const result = await request(this, { url: this.url });
          this.entries = result.items.filter(item => namedTask(item, this.namespace, item.metadata?.name))
            .sort((a, b) => (b.metadata.creationTimestamp || "").localeCompare(a.metadata.creationTimestamp || "") || a.metadata.name.localeCompare(b.metadata.name));
        } catch (error) { this.listError = errorText(error, "list tasks"); this.entries = []; }
        finally { this.loading = false; }
      },
      setRequest(value) { this.text = value; this.draftName = ""; this.createError = ""; },
      async create() {
        if (this.creating || !this.text.trim() || !inScope(this) || this.selectedName) return;
        this.creating = true;
        this.createError = "";
        const input = this.text.trim();
        try {
          const name = this.draftName || `task-${Array.from(crypto.getRandomValues(new Uint32Array(4))).map(n => n.toString(16)).join("-")}`;
          this.draftName = name;
          const owner = await currentUser(this);
          if (!this.active || !inScope(this) || this.selectedName) return;
          let task;
          try {
            task = await request(this, { url: this.url, method: "post", data: {
              apiVersion, kind: "EngineeringTask", metadata: { name, namespace: this.namespace },
              spec: { requestedBy: owner, request: input, action: "elicit", answers: [] }
            } });
          } catch (error) {
            if (statusCode(error) !== 409) throw error;
            task = await request(this, { url: `${this.url}/${encodeURIComponent(name)}` });
          }
          if (!namedTask(task, this.namespace, name) || task.spec?.requestedBy !== owner || task.spec.request !== input) {
            throw new Error("The server did not confirm this request and its owner. Reload the project task list.");
          }
          if (!this.active || !inScope(this) || this.selectedName) return;
          this.setRequest("");
          this.example = false;
          await this.$router.push({ name: "c-cluster-hybridteam-tasks", params: { cluster: this.cluster }, query: { task: name } });
        } catch (error) { this.createError = errorText(error, "start this task"); }
        finally { this.creating = false; }
      },
      landing() {
        return [
          h("header", { class: "ht-head" }, [h("h1", "Tasks"), h("p", { class: "ht-context" }, ["Project namespace ", h("code", this.namespace)]), workspaceLink(this.cluster, this.namespace)]),
          h("div", { class: "ht-columns" }, [h("div", { class: "ht-stack" }, [
            panel("Start a task", [
              h("p", ["Describe the work in your own words. The ", entryLink(this.cluster, "task-elicitor", "task elicitor"), " will ask for the details it needs."]),
              h("form", { class: "ht-form", onSubmit: event => { event.preventDefault(); this.create(); } }, [
                field("What needs to be done?", h("textarea", { rows: 4, required: true, maxlength: 8000, disabled: this.creating, value: this.text,
                  placeholder: "Describe the outcome you need…", onInput: event => this.setRequest(event.target.value) })),
                this.example && h("p", { class: "ht-hint" }, ["Synthetic CI example for ", h("code", exampleRecord), ". You can edit the request before sending it."]),
                h("div", { class: "ht-actions" }, [h("button", { class: "btn role-primary", type: "submit", disabled: this.creating || !this.text.trim() }, this.creating ? "Starting…" : "Start conversation"),
                  button("Try a design task", () => { this.setRequest("Compare cursor and offset pagination for a read-only catalog API with frequent inserts. We need a recommendation for a mobile client."); }, this.creating),
                  button("Use synthetic CI example", () => { this.setRequest("Summarize a CI run for the engineering handoff."); this.example = true; }, this.creating)]),
                this.createError && h("p", { class: "ht-error", role: "alert" }, this.createError)
              ])
            ], { class: "ht-panel ht-entry" }),
            panel("Project tasks", [
              h("div", { class: "ht-list-actions" }, [button("Refresh tasks", this.list, this.loading)]),
              this.loading && h("p", { role: "status" }, "Loading project tasks…"),
              this.listError && h("p", { role: "alert", class: "ht-error" }, this.listError),
              !this.loading && !this.listError && !this.entries.length && h("p", "No tasks in this namespace yet."),
              h("ul", { class: "ht-task-list" }, this.entries.map(task => h("li", { key: task.metadata.uid }, [
                h("div", [link(this.cluster, "tasks", task.spec.request || task.metadata.name, { task: task.metadata.name }),
                  h("small", [h("code", task.metadata.name), " · ", task.spec.requestedBy])]), phaseBadge(phaseOf(task))
              ])))
            ])
          ]), exampleCatalog(this.cluster)])
        ];
      }
    },
    render() {
      const name = this.selectedName;
      const content = !name ? this.landing() : typeof name === "string" && name.length <= 253 && /^[a-z0-9][a-z0-9.-]*$/.test(name) ?
        h(window.HybridTeamTaskUI.Detail, { key: name, taskName: name, cluster: this.cluster, namespace: this.namespace }) :
        [h("p", { role: "alert" }, "Invalid task name."), link(this.cluster, "tasks", "All tasks")];
      return h("section", { class: "ht-tasks" }, [h("style", styles), content]);
    }
  };
  window.HybridTeamTaskUI = { Tasks, styles, workspaceLink, apiVersion, syntheticReport, exampleRecord, collection, request, inScope, currentUser,
    statusCode, errorText, link, entryLink, button, panel, field, phaseBadge, observed, phaseOf, namedTask };
})();
