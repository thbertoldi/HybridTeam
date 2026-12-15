/* Rancher Dashboard supplies Vue and loads this versioned module in the user's session. */
(() => {
  const PRODUCT = "hybridteam";
  const CATALOG = "hybridteam.local.catalogentry";
  const CASES_ROUTE = "c-cluster-hybridteam-cases";
  const GUARD = "case-reviews.hybridteam.local";
  const { h } = window.Vue;

  function selectedNamespace(store, cluster) {
    const { clusterReady, clusterId, namespaceFilters } = store.getters;
    if (!clusterReady || !cluster || cluster === "_" || cluster !== clusterId || namespaceFilters?.length !== 1) {
      return null;
    }
    // Dashboard also represents project and multi-namespace choices in this filter.
    const match = /^ns:\/\/([a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?)$/.exec(namespaceFilters[0]);
    return match && match[1];
  }

  function humanUsername(name) {
    return typeof name === "string" && !!name.trim() && !name.startsWith("system:");
  }

  function reviewState(entry, guard) {
    const { status, metadata } = entry;
    if (Number.isSafeInteger(metadata.generation) && metadata.generation > 0 && status?.observedGeneration === metadata.generation) {
      if (status.decision === "Approved" && humanUsername(status.approvedBy)) return guard ? "Reusable" : "Approval unverified";
      if (status.decision === "Rejected") return "Rejected";
    }
    return "Pending review";
  }

  function guardRevision(policy, binding) {
    const current = resource => resource.metadata?.name === GUARD && !resource.metadata.deletionTimestamp &&
      resource.metadata.uid && resource.metadata.resourceVersion && Number.isSafeInteger(resource.metadata.generation) && resource.metadata.generation > 0;
    if (!current(policy) || policy.status?.observedGeneration !== policy.metadata.generation ||
        policy.spec?.failurePolicy !== "Fail" || !current(binding) || binding.spec?.policyName !== GUARD ||
        !binding.spec.validationActions?.includes("Deny")) {
      throw new Error("The Case review admission policy and its enforcing binding are not current. Reload Cases after they are ready.");
    }
    return [policy.metadata.uid, policy.metadata.resourceVersion, binding.metadata.uid, binding.metadata.resourceVersion].join("/");
  }

  function requestError(error, action) {
    const code = error?._status || error?.code || error?.response?.status;
    if (code === 403) return `Forbidden (403). Kubernetes denied the request to ${action}. ${error.message || "Check your access and reload Cases."}`;
    if (code === 401) return "Your Rancher session has expired. Sign in again and reload Cases.";
    if (code === 409) return "Conflict (409). This Case changed. Reload Cases and review the current revision before approving.";
    if (code === 404) return `Could not ${action} (404). The requested Kubernetes resource is missing. Reload Cases after checking its availability.`;
    if (code === 422 && error.details?.causes?.some(cause => cause.field === "metadata.uid")) {
      return "This Case was replaced. Reload Cases and review the replacement before approving.";
    }
    return `Could not ${action}. ${error?.message || "Check the connection and reload Cases."}`;
  }

  function evidence(reference) {
    try {
      const url = new URL(reference);
      if (["http:", "https:"].includes(url.protocol)) {
        return h("a", { href: url.href, target: "_blank", rel: "noopener noreferrer" }, reference);
      }
    } catch { /* A catalog reference may also be an opaque revision or digest. */ }
    return reference;
  }

  const Cases = {
    name: "HybridTeamCases",
    props: { cluster: String, namespace: String },
    data() {
      return {
        entries: [], selected: null, loading: false, saving: false, checking: false,
        guard: null, guardRequest: 0, guardError: "", reviewer: "", listError: "", reviewError: "", notice: "", selectionRequest: 0
      };
    },
    computed: {
      api() { return `/k8s/clusters/${encodeURIComponent(this.cluster)}/apis`; },
      collection() { return `${this.api}/hybridteam.local/v1alpha1/namespaces/${encodeURIComponent(this.namespace)}/catalogentries`; },
      reusableOnly() { return this.$route.query.view === "reusable"; },
      visibleEntries() {
        return this.reusableOnly ? this.entries.filter(entry => reviewState(entry, this.guard) === "Reusable") : this.entries;
      }
    },
    watch: {
      reusableOnly() { this.load(); },
      visibleEntries(entries) {
        if (this.selected && !entries.includes(this.selected)) this.clearSelection();
      }
    },
    created() { this.load(); },
    beforeUnmount() {
      this.guardRequest++;
      this.selectionRequest++;
      this.guard = null;
    },
    methods: {
      request(options) { return this.$store.dispatch("cluster/request", options); },
      setView(reusable) {
        const query = { ...this.$route.query };
        if (reusable) query.view = "reusable";
        else delete query.view;
        this.$router.replace({ query });
      },
      clearSelection() {
        this.selectionRequest++;
        this.selected = null;
        this.checking = false;
        this.reviewer = this.reviewError = this.notice = "";
      },
      async reviewContext() {
        const admission = `${this.api}/admissionregistration.k8s.io/v1`;
        const [policy, binding, identity] = await Promise.all([
          this.request({ url: `${admission}/validatingadmissionpolicies/${GUARD}` }),
          this.request({ url: `${admission}/validatingadmissionpolicybindings/${GUARD}` }),
          this.request({ url: `${this.api}/authentication.k8s.io/v1/selfsubjectreviews`, method: "post",
            data: { apiVersion: "authentication.k8s.io/v1", kind: "SelfSubjectReview" } })
        ]);
        const { username: actor, groups } = identity.status?.userInfo || {};
        if (!humanUsername(actor) || !groups?.includes("system:authenticated") ||
            groups.some(group => ["system:unauthenticated", "system:serviceaccounts", "system:nodes"].includes(group))) {
          throw new Error("Kubernetes could not identify a signed-in human for this session.");
        }
        return { actor, revision: guardRevision(policy, binding) };
      },
      async checkGuard() {
        const request = ++this.guardRequest;
        try {
          const guard = await this.reviewContext();
          if (request !== this.guardRequest) return false;
          if (this.guard && (guard.revision !== this.guard.revision || guard.actor !== this.guard.actor)) {
            throw new Error("The policy, binding or signed-in user changed. Reload Cases before reviewing this revision.");
          }
          this.guard = guard;
          return true;
        } catch (err) {
          if (request !== this.guardRequest) return false;
          this.guard = null;
          this.guardError = requestError(err, "verify the Case review safeguards");
          return false;
        }
      },
      async load() {
        if (this.loading || this.saving) return;
        const previous = this.selected?.metadata;
        this.loading = true;
        this.entries = [];
        this.clearSelection();
        this.guard = null;
        this.listError = this.guardError = "";
        try {
          const [list] = await Promise.all([this.request({ url: this.collection }), this.checkGuard()]);
          this.entries = list.items.filter(entry => entry.metadata?.namespace === this.namespace && entry.spec?.category === "Case")
            .sort((a, b) => a.spec.displayName.localeCompare(b.spec.displayName) || a.metadata.name.localeCompare(b.metadata.name));
          if (previous) {
            const retained = this.visibleEntries.find(entry => entry.metadata.uid === previous.uid && entry.metadata.resourceVersion === previous.resourceVersion);
            if (retained) await this.select(retained);
          }
        } catch (err) {
          this.listError = requestError(err, "list Cases");
        } finally {
          this.loading = false;
        }
      },
      async select(entry) {
        if (this.saving) return;
        const selection = ++this.selectionRequest;
        this.selected = entry;
        this.reviewer = this.reviewError = this.notice = "";
        this.checking = false;
        if (!this.guard) return;
        const { name, uid, generation, resourceVersion } = entry.metadata;
        if (!uid || !name || !entry.spec.version || !resourceVersion || !Number.isSafeInteger(generation) || generation < 1) {
          this.reviewError = "This Case is missing its revision identity. Reload Cases before reviewing it.";
          return;
        }
        this.checking = true;
        try {
          if (!await this.checkGuard() || selection !== this.selectionRequest || reviewState(entry, this.guard) === "Reusable") return;
          const access = await this.request({ url: `${this.api}/authorization.k8s.io/v1/selfsubjectaccessreviews`, method: "post",
            data: { apiVersion: "authorization.k8s.io/v1", kind: "SelfSubjectAccessReview", spec: { resourceAttributes: {
              namespace: this.namespace, verb: "patch", group: "hybridteam.local", version: "v1alpha1",
              resource: "catalogentries", subresource: "status", name
            } } } });
          if (selection !== this.selectionRequest) return;
          if (access.status?.allowed !== true || access.status.denied) {
            this.reviewError = "Your Rancher session lacks permission to approve this Case in this namespace.";
          } else {
            this.reviewer = this.guard?.actor || "";
          }
        } catch (err) {
          if (selection === this.selectionRequest) this.reviewError = requestError(err, "verify review access");
        } finally {
          if (selection === this.selectionRequest) this.checking = false;
        }
      },
      async approve() {
        const entry = this.selected;
        const actor = this.reviewer;
        const inScope = () => this.selected === entry && this.visibleEntries.includes(entry) &&
          this.$route.name === CASES_ROUTE && this.$route.params.cluster === this.cluster &&
          selectedNamespace(this.$store, this.cluster) === this.namespace;
        if (!entry || !actor || !this.guard || this.saving || reviewState(entry, this.guard) === "Reusable" || !inScope()) return;
        const { name, namespace, uid, generation, resourceVersion } = entry.metadata;
        const version = entry.spec.version;
        if (!window.confirm(`Approve ${namespace}/${name} for reuse?\n\nCluster: ${this.cluster}\nVersion: ${version}\nGeneration: ${generation}\nUID: ${uid}\nReviewer: ${actor}`)) return;
        this.saving = true;
        this.reviewError = this.notice = "";
        try {
          if (!await this.checkGuard() || !inScope() || actor !== this.guard?.actor) return;
          const updated = await this.request({
            url: `${this.collection}/${encodeURIComponent(name)}/status`, method: "patch",
            headers: { "Content-Type": "application/merge-patch+json" },
            data: { metadata: { uid, resourceVersion }, status: { decision: "Approved", observedGeneration: generation, approvedBy: actor } }
          });
          if (updated.metadata?.uid !== uid || updated.metadata.namespace !== namespace || updated.metadata.name !== name ||
              updated.metadata.generation !== generation || updated.spec?.version !== version || updated.spec.category !== "Case" ||
              reviewState(updated, this.guard) !== "Reusable" || updated.status.approvedBy !== actor) {
            throw new Error("The server did not confirm the selected revision and reviewer. Reload Cases to check its status.");
          }
          const verified = await this.checkGuard();
          this.entries = this.entries.map(item => item.metadata.uid === uid ? updated : item);
          this.selected = updated;
          this.notice = verified ? `Approval recorded for version ${version}, generation ${generation}.` :
            "Kubernetes accepted the status update. Reload Cases to verify eligibility for reuse.";
        } catch (err) {
          if (err?._status === 401 || err?.code === 401) this.guard = null;
          this.reviewError = requestError(err, "approve this Case");
        } finally {
          this.saving = false;
          this.reviewer = "";
        }
      },
      details(entry) {
        const { metadata, spec } = entry;
        const state = reviewState(entry, this.guard);
        const facts = [
          ["Resource", `${metadata.namespace}/${metadata.name}`], ["Version", spec.version],
          ["Generation", String(metadata.generation)], ["UID", metadata.uid], ["Review", state]
        ];
        if (state === "Reusable") facts.push(["Approved by", entry.status.approvedBy]);
        if (spec.description) facts.push(["Procedure", spec.description]);
        if (spec.reference) facts.push(["Evidence reference", evidence(spec.reference)]);
        if (spec.components?.length) facts.push(["Proposed components",
          spec.components.map(name => name + " · " + (spec.componentVersions?.[name] || "unversioned")).join("\n")]);
        for (const [key, label] of [
          ["intakeRequiredTerms", "Required terms (first phrase in the outcome)"],
          ["intakeExcludedTerms", "Excluded terms"],
          ["intakeQuestion", "Question for the developer"],
          ["intakeReason", "Reason for the check"],
          ["intakeAcceptance", "Proposed acceptance check"]
        ]) {
          if (spec.settings?.[key]) facts.push([label, spec.settings[key]]);
        }
        return h("section", { "aria-labelledby": "hybridteam-case-title", class: "mt-20" }, [
          h("h2", { id: "hybridteam-case-title" }, spec.displayName),
          h("dl", facts.flatMap(([label, value]) => [
            h("dt", { class: "mt-10 text-bold" }, label),
            h("dd", { style: { margin: 0, whiteSpace: "pre-wrap", overflowWrap: "anywhere" } }, value)
          ])),
          this.checking && h("p", { role: "status" }, "Checking review permission…"),
          this.reviewError && h("p", { role: "alert", class: "text-error" }, this.reviewError),
          this.notice && h("p", { role: "status" }, this.notice),
          this.reviewer && h("p", `Reviewer: ${this.reviewer}`),
          state !== "Reusable" && h("button", { class: "btn role-primary", type: "button",
            disabled: !this.guard || !this.reviewer || this.saving, onClick: this.approve }, this.saving ? "Approving…" : "Approve exact revision")
        ]);
      }
    },
    render() {
      return h("section", [
        h("h1", "Cases"), h("p", `Namespace: ${this.namespace}`),
        h("div", { role: "group", "aria-label": "Case filter", class: "btn-group mb-10" },
          [[false, "All Cases"], [true, "Available for reuse"]].map(([reusable, label]) => h("button", {
            type: "button", class: this.reusableOnly === reusable ? "btn role-primary" : "btn role-secondary",
            "aria-pressed": this.reusableOnly === reusable, disabled: this.loading || this.saving, onClick: () => this.setView(reusable)
          }, label))),
        h("button", { type: "button", class: "btn role-secondary mb-10", disabled: this.loading || this.saving, onClick: this.load }, "Reload Cases"),
        this.loading && h("p", { role: "status" }, "Loading Cases…"),
        this.listError && h("p", { role: "alert", class: "text-error" }, this.listError),
        this.guardError && h("p", { role: "alert", class: "text-error" }, this.guardError),
        !this.loading && !this.listError && !this.visibleEntries.length && !(this.reusableOnly && this.guardError) &&
          h("p", this.reusableOnly ? `No Cases available for reuse in ${this.namespace}.` : `No Cases in ${this.namespace}.`),
        this.visibleEntries.length > 0 && h("table", { class: "bordered-table text-left", "aria-label": "Case revisions" }, [
          h("thead", [h("tr", ["Case", "Version", "Generation", "Review"].map(label => h("th", { scope: "col" }, label)))]),
          h("tbody", this.visibleEntries.map(entry => h("tr", { key: entry.metadata.uid }, [
            h("th", { scope: "row" }, [h("button", { type: "button", class: "btn role-link", disabled: this.saving,
              "aria-pressed": entry === this.selected, onClick: () => this.select(entry) }, entry.spec.displayName)]),
            h("td", entry.spec.version), h("td", String(entry.metadata.generation)), h("td", reviewState(entry, this.guard))
          ])))
        ]),
        this.selected && this.details(this.selected)
      ]);
    }
  };

  const pages = [
    { slug: "tasks", label: "Tasks", view: window.HybridTeamTaskUI.Tasks },
    { slug: "agents", label: "Agents", view: window.HybridTeamCatalogView.Agents },
    { slug: "catalog", label: "Catalog", view: window.HybridTeamCatalogView.Catalog },
    { slug: "cases", label: "Cases", view: Cases }
  ];

  function scopedPage(page) {
    return {
      name: `HybridTeam${page.label}Page`,
      render() {
        const cluster = this.$route.params.cluster;
        const namespace = selectedNamespace(this.$store, cluster);
        if (!namespace) {
          const { panel, styles } = window.HybridTeamTaskUI;
          return h("section", { class: "ht-tasks" }, [h("style", styles),
            h("header", { class: "ht-head" }, [h("h1", page.label)]),
            panel("Choose a project namespace", [
              h("p", "Select one namespace in the Rancher header to open this page."),
              h("p", ["For the demo, open the namespace selector (it may show ", h("strong", "Only User Namespaces"),
                "), search for ", h("code", "hybridteam-demo"), " and select that namespace."])
            ])
          ]);
        }
        return h(page.view, { key: `${cluster}/${namespace}`, cluster, namespace });
      }
    };
  }

  window["hybridteam-__VERSION__"] = {
    default(plugin) {
      plugin.metadata = { name: PRODUCT, version: "__VERSION__", description: "HybridTeam software factory" };
      plugin.addL10n("en-us", () => ({ product: { hybridteam: "HybridTeam" } }));
      plugin.addProduct({
        init(extension, store) {
          const { product, virtualType, basicType } = extension.DSL(store, PRODUCT);
          product({ inStore: "cluster", icon: "catalog", ifHaveType: CATALOG, showNamespaceFilter: true, to: { name: "c-cluster-hybridteam-tasks" } });
          pages.forEach(({ slug, label }, index) => virtualType({ name: slug, label, namespaced: true,
            weight: 120 - index * 10, route: { name: `c-cluster-hybridteam-${slug}` } }));
          basicType(pages.map(page => page.slug));
        }
      });
      plugin.addRoutes(pages.map(page => ({ parent: "default", route: {
        name: `c-cluster-hybridteam-${page.slug}`, path: `/c/:cluster/hybridteam/${page.slug}`,
        component: scopedPage(page), meta: { product: PRODUCT }
      } })));
    }
  };
})();
