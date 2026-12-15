/* The controller supplies the dialogue, composition and run record for each observed revision. */
(() => {
  const { h } = window.Vue;
  const ui = window.HybridTeamTaskUI;
  const { collection, request, currentUser, inScope, errorText, statusCode, observed, phaseOf, namedTask,
    link, entryLink, button, panel, field, phaseBadge, exampleRecord, syntheticReport } = ui;
  const briefLabels = { outcome: "Outcome", context: "Context", constraints: "Constraints", acceptance: "Acceptance criteria" };

  function briefOf(task) {
    const brief = task.spec.brief || task.status?.brief || {};
    return Object.fromEntries(Object.keys(briefLabels).map(key => [
      key, brief[key] || (key === "acceptance" ? task.status?.acceptanceProposal || "" : "")
    ]));
  }
  function requirementsOf(task) {
    const saved = task.spec.requirements || task.status?.suggestedRequirements || {};
    if (saved.source === "brief") return { source: "brief", materials: saved.materials || "", preferredAgent: saved.preferredAgent || "", requiredSkills: [...(saved.requiredSkills || [])] };
    return { source: saved.source || "supplied", report: saved.report || "", record: saved.record || exampleRecord, includeMarker: saved.includeMarker === true };
  }
  function valueText(value) { return typeof value === "object" && value !== null ? JSON.stringify(value, null, 2) : String(value ?? ""); }
  function facts(rows) {
    return h("dl", { class: "ht-facts" }, rows.filter(([, value]) => value !== null && value !== undefined && value !== "").flatMap(([title, value]) => [h("dt", title), h("dd", value)]));
  }
  function disclosure(title, children) { return h("details", { class: "ht-panel ht-disclosure" }, [h("summary", title), ...children]); }
  function safeRef(value) {
    if (typeof value === "string" && /^https?:\/\//i.test(value)) return h("a", { href: value, target: "_blank", rel: "noopener noreferrer" }, value);
    return valueText(value);
  }
  function ciResult(value) {
    let data = value;
    if (typeof value === "string") {
      const block = value.match(/^[ \t]*(`{3,}|~{3,})[ \t]*(?:json)?[ \t]*\r?\n([\s\S]*?)\r?\n[ \t]*\1[ \t]*\r?$/im);
      const json = (block ? block[2] : value).trim();
      if (!json.startsWith("{")) return null;
      try { data = JSON.parse(json); } catch { return null; }
    }
    if (typeof data?.check !== "string" || typeof data.outcome !== "string" ||
        (data.marker != null && typeof data.marker !== "string")) return null;
    return facts([["Check", data.check], ["Outcome", data.outcome], ["Marker", data.marker]]);
  }
  function runResult(value) {
    const fields = ciResult(value);
    const original = valueText(value);
    return h("div", { class: "ht-result" }, [h("h3", "Result"), fields || h("p", original),
      fields && h("details", { class: "ht-disclosure" }, [h("summary", "Original output"), h("pre", original)])]);
  }
  const outsideGrantLabels = new Map([
    ["resource", "Requested resource outside the grant"],
    ["uid", "Verified UID of the allowed record"],
    ["resourceVersion", "Verified resource version of the allowed record"]
  ]);
  function evidenceFacts({ operation, outcome, ...attributes }) {
    return facts(Object.entries(attributes).map(([key, value]) => [
      operation === "GET outside grant" ? outsideGrantLabels.get(key) || key : key, safeRef(value)
    ]));
  }
  function components(cluster, items = []) {
    if (!items.length) return h("p", "No resolved components in this record.");
    return h("ul", { class: "ht-components" }, items.map(item => h("li", { key: item.name }, [
      h("div", { class: "ht-component-head" }, [entryLink(cluster, item.name, item.displayName || item.name, item.category),
        h("small", [item.category, item.version && ` · ${item.version}`])]),
      item.displayName && h("code", item.name), item.reason && h("p", item.reason)
    ])));
  }
  function editor(value, onInput, disabled, limit, rows = 2) {
    return h("textarea", { rows, maxlength: limit, required: true, value, disabled, onInput: e => onInput(e.target.value) });
  }
  function compositionChanges(before, after) {
    if (!before || !after) return [];
    const previous = new Map(before.components.map(item => [item.name, item.version]));
    const current = new Map(after.components.map(item => [item.name, item.version]));
    return [
      ...after.components.filter(item => !previous.has(item.name)).map(item => ["Added", item]),
      ...before.components.filter(item => !current.has(item.name)).map(item => ["Removed", item]),
      ...after.components.filter(item => previous.has(item.name) && previous.get(item.name) !== item.version).map(item => ["Updated", item])
    ];
  }

  ui.Detail = {
    name: "HybridTeamTaskDetail", props: { cluster: String, namespace: String, taskName: String },
    data() {
      return { task: null, actor: "", reply: "", brief: {}, requirements: {}, verdict: "", comment: "", previousPlan: null,
        caseChoice: "", extraCheck: "",
        loading: false, saving: false, needsReload: false, error: "", identityError: "", active: true, timer: null };
    },
    computed: {
      url() { return `${collection(this.cluster, this.namespace)}/${encodeURIComponent(this.taskName)}`; },
      phase() { return phaseOf(this.task); },
      status() { return this.task?.status || {}; },
      owner() { return !!this.actor && this.actor === this.task?.spec.requestedBy; },
      locked() { return !this.owner || this.loading || this.saving || this.needsReload || !observed(this.task); },
      changed() {
        return this.task && (JSON.stringify(this.brief) !== JSON.stringify(briefOf(this.task)) ||
          JSON.stringify(this.requirements) !== JSON.stringify(requirementsOf(this.task)));
      },
      acceptance() {
        const base = this.brief.acceptance?.trim() || "";
        return this.phase === "AwaitingConfirmation" && this.status.caseSuggestion && this.caseChoice === "add"
          ? [base, this.extraCheck.trim()].filter(Boolean).join("\n") : base;
      },
      validBrief() {
        if (this.acceptance.length > 3000 || (this.caseChoice === "add" && !this.extraCheck.trim())) return false;
        return Object.keys(briefLabels).every(key => this.brief[key]?.trim()) &&
          (this.requirements.source === "brief" || (this.requirements.source === "project" ? !!this.requirements.record?.trim() : !!this.requirements.report?.trim()));
      }
    },
    created() { this.refresh(); },
    beforeUnmount() { this.active = false; clearTimeout(this.timer); },
    methods: {
      visible() { return this.active && inScope(this) && this.$route.query.task === this.taskName; },
      schedule() {
        clearTimeout(this.timer);
        if (this.visible() && this.task && !this.needsReload && (!observed(this.task) || this.phase === "Running")) {
          this.timer = setTimeout(() => this.refresh(false), 1800);
        }
      },
      receive(task, reset = false) {
        if (!namedTask(task, this.namespace, this.taskName) || task.metadata.deletionTimestamp) throw new Error("The requested task is unavailable in this namespace.");
        const previous = this.task;
        if (!reset && previous && previous.metadata.uid !== task.metadata.uid) throw new Error("A different task now has this name. Reload the task to inspect its new identity.");
        const refreshInputs = reset || !previous || previous.metadata.generation !== task.metadata.generation ||
          previous.status?.observedGeneration !== task.status?.observedGeneration || previous.status?.phase !== task.status?.phase;
        this.task = task;
        if (refreshInputs) {
          this.brief = briefOf(task);
          this.caseChoice = "";
          this.extraCheck = task.status?.caseSuggestion?.acceptance || "";
          this.requirements = requirementsOf(task);
          this.verdict = task.spec.evaluation?.verdict || "";
          this.comment = task.spec.evaluation?.comment || "";
          this.reply = "";
        }
      },
      async refresh(manual = true) {
        if (!this.visible() || this.saving || this.loading) return;
        clearTimeout(this.timer);
        this.loading = true;
        this.error = "";
        try {
          // Read-only task inspection remains available if identity lookup fails.
          if (manual) {
            this.identityError = "";
            try { this.actor = await currentUser(this); }
            catch (err) { this.actor = ""; this.identityError = errorText(err, "identify the task owner"); }
          }
          if (!this.visible()) return;
          const task = await request(this, { url: this.url });
          if (!this.visible()) return;
          this.receive(task, manual);
          this.needsReload = false;
        } catch (err) {
          if (this.visible()) { this.error = errorText(err, "read this task"); this.needsReload = true; }
        } finally { this.loading = false; this.schedule(); }
      },
      async save(changes, purpose) {
        if (this.locked || !this.visible()) return;
        const seen = this.task;
        clearTimeout(this.timer);
        this.saving = true;
        this.error = "";
        let written = false;
        try {
          const [fresh, actor] = await Promise.all([request(this, { url: this.url }), currentUser(this)]);
          if (!this.visible()) return;
          if (actor !== this.actor || !namedTask(fresh, this.namespace, this.taskName) || fresh.metadata.deletionTimestamp || !observed(fresh) ||
              fresh.metadata.uid !== seen.metadata.uid || fresh.metadata.generation !== seen.metadata.generation ||
              fresh.metadata.resourceVersion !== seen.metadata.resourceVersion || fresh.status.phase !== seen.status.phase) {
            throw new Error("The task or signed-in user changed. Reload the task and review the current revision before submitting again.");
          }
          if (actor !== fresh.spec.requestedBy) throw new Error("Only the signed-in task owner can revise this task.");
          const result = await request(this, { url: this.url, method: "patch", headers: { "Content-Type": "application/merge-patch+json" },
            data: { metadata: { uid: fresh.metadata.uid, resourceVersion: fresh.metadata.resourceVersion }, spec: changes } });
          written = true;
          if (!this.visible()) return;
          this.receive(result);
          if (changes.action === "plan") this.previousPlan = seen.status?.plan || null;
          const reconciled = await request(this, { url: this.url });
          if (this.visible()) this.receive(reconciled);
        } catch (err) {
          if (this.visible()) {
            this.needsReload = true;
            this.error = (written ? "Kubernetes accepted the change. " : "") + errorText(err, purpose);
            if (statusCode(err) === 401) this.actor = "";
          }
        } finally { this.saving = false; this.schedule(); }
      },
      answer() {
        const question = this.status.question;
        if (this.phase !== "Clarifying" || !question?.id || !this.reply.trim()) return;
        const answers = [...(this.task.spec.answers || []), { questionId: question.id, answer: this.reply.trim() }];
        this.save({ action: "elicit", answers }, "send the answer");
      },
      plan() {
        if (!this.validBrief || !["AwaitingConfirmation", "Planned", "Blocked", "Failed"].includes(this.phase)) return;
        const r = this.requirements;
        const brief = Object.fromEntries(Object.entries(this.brief).map(([key, value]) => [key, value.trim()]));
        const requirements = r.source === "brief" ? { ...r } : { source: r.source, report: r.source === "supplied" ? r.report.trim() : "", record: r.source === "project" ? r.record.trim() : "", includeMarker: r.includeMarker };
        for (const key of Object.keys(this.task.spec.requirements || {})) if (!(key in requirements)) requirements[key] = null;
        const planRevision = (this.task.spec.planRevision || 0) + 1;
        brief.acceptance = this.acceptance;
        const fields = { action: "plan", planRevision, brief, requirements };
        const offer = this.status.caseSuggestion;
        if (this.phase === "AwaitingConfirmation" && offer && this.caseChoice) {
          const decision = this.caseChoice === "dismiss" ? "dismissed" :
            this.extraCheck.trim() === offer.acceptance ? "accepted" : "edited";
          fields.caseDecision = { suggestionId: offer.id, decision };
          if (decision === "edited") fields.caseDecision.editedCheck = this.extraCheck.trim();
        } else if (this.task.spec.caseDecision && (this.task.spec.caseDecision.suggestionId !== offer?.id ||
          Object.keys(briefLabels).some(key => this.task.spec.brief?.[key] !== brief[key]))) {
          fields.caseDecision = null;
        }
        this.save(fields, "build the task plan");
      },
      run() {
        if (this.phase === "Planned" && this.status.plan?.ready === true && !this.changed) this.save({ action: "run" }, "run the task on Substrate");
      },
      evaluate() {
        if (this.owner && ["Succeeded", "Failed"].includes(this.phase) && this.status.run && ["accepted", "needs-work"].includes(this.verdict) && this.comment.trim()) {
          this.save({ evaluation: { verdict: this.verdict, comment: this.comment.trim() } }, "save the owner evaluation");
        }
      },
      conversation(active) {
        const status = this.status;
        const dialogue = status.dialogue?.length ? status.dialogue : [{ role: "user", text: this.task.spec.request }];
        const elicitor = status.elicitor?.agent || "task-elicitor";
        const children = [h("p", { class: "ht-hint" }, ["Clarification agent · ", entryLink(this.cluster, elicitor)]),
          h("ol", { class: "ht-dialogue", "aria-label": "Task conversation" }, dialogue.map((turn, i) => h("li", { key: i, class: turn.role === "user" ? "ht-owner-turn" : "ht-agent-turn" }, [
            h("strong", turn.role === "user" ? this.task.spec.requestedBy : turn.role === "assistant" ? "Task elicitor" : turn.role), h("p", turn.text)
          ])))];
        if (active && status.question?.id) {
          if (status.question.text && !dialogue.some(turn => turn.role === "assistant" && turn.text === status.question.text)) children.push(h("p", { class: "ht-question" }, status.question.text));
          children.push(h("form", { class: "ht-form", onSubmit: e => { e.preventDefault(); this.answer(); } }, [
            field("Your answer", editor(this.reply, value => { this.reply = value; }, this.locked, 5000, 3)),
            h("button", { type: "submit", class: "btn role-primary", disabled: this.locked || !this.reply.trim() }, "Send answer")
          ]));
        }
        return active ? panel("Conversation", children) : disclosure("Conversation", children);
      },
      briefFields() {
        return h("div", { class: "ht-brief-grid" }, Object.entries(briefLabels).map(([key, label]) => field(
          key === "acceptance" && this.status.acceptanceProposal && !this.task.spec.brief ? label + " (editable suggestion)" : label,
          editor(this.brief[key], value => { this.brief[key] = value; }, this.locked, 3000))));
      },
      inputs() {
        const r = this.requirements;
        const options = this.status.executorChoices;
        const mode = options && field("Delivery mode", h("select", { value: r.source === "brief" ? "brief" : "report", disabled: this.locked,
          onChange: e => { this.requirements = e.target.value === "brief" ? { source: "brief", materials: "", preferredAgent: "", requiredSkills: [] } :
            { source: "supplied", report: "", record: "", includeMarker: false }; } }, [
          h("option", { value: "brief" }, "Engineering deliverable from supplied materials"), h("option", { value: "report" }, "Extract the outcome of a CI report")]));
        if (r.source === "brief") return h("div", { class: "ht-form" }, [mode,
          field("Supporting material (optional)", h("textarea", { value: r.materials, rows: 4, maxlength: 12000, disabled: this.locked, onInput: e => { r.materials = e.target.value; } })),
          field("Executor profile", h("select", { value: r.preferredAgent, disabled: this.locked, onChange: e => { r.preferredAgent = e.target.value; } },
            [h("option", { value: "" }, "Choose from the task requirements"), ...Object.entries(options?.agents || {}).map(([key, title]) => h("option", { value: key }, title))])),
          disclosure("Require specific skills", Object.entries(options?.skills || {}).map(([name, skill]) => h("label", { class: "ht-option" }, [
            h("input", { type: "checkbox", checked: r.requiredSkills.includes(name), disabled: this.locked,
              onChange: e => { r.requiredSkills = e.target.checked ? [...r.requiredSkills, name] : r.requiredSkills.filter(s => s !== name); } }), skill.label])))]);
        const project = r.source === "project";
        return h("div", { class: "ht-form ht-inputs" }, [mode,
          h("fieldset", [h("legend", "Report source"), h("div", { class: "ht-options" }, [["supplied", "Supplied report"], ["project", "Project record"]].map(([value, label]) =>
            h("label", { class: "ht-option" }, [h("input", { type: "radio", name: "report-source", checked: r.source === value, disabled: this.locked, onChange: () => { r.source = value; } }), label])))]),
          project ? field("Project record name", h("input", { type: "text", value: r.record, maxlength: 150, disabled: this.locked, onInput: e => { r.record = e.target.value; } }),
            "Synthetic demo records: ci-run-4821 (enabled) and ci-run-restricted (restricted).") :
            field("Report text", editor(r.report, value => { r.report = value; }, this.locked, 12000, 3)),
          !project && button("Insert synthetic CI report", () => { r.report = syntheticReport; }, this.locked),
          h("label", { class: "ht-option" }, [h("input", { type: "checkbox", checked: r.includeMarker, disabled: this.locked, onChange: e => { r.includeMarker = e.target.checked; } }), "Include the evidence marker in the result"]),
          h("p", { class: "ht-hint" }, [project ? ["A project read requires ", entryLink(this.cluster, "read-ci-report", "the report tool"), " and ", entryLink(this.cluster, "ci-read-grant", "a destination grant"), ". "] : "Supplied text travels with the task. ",
            r.includeMarker ? ["The plan must include ", entryLink(this.cluster, "cite-marker", "the marker skill"), "."] : "The marker skill is optional for this result."])
        ]);
      },
      caseCheck() {
        const offer = this.status.caseSuggestion;
        if (!offer) return null;
        const source = [entryLink(this.cluster, offer.case.name),
          ` · ${offer.case.version} · revision ${offer.case.generation} · reviewed by ${offer.case.approvedBy}`];
        if (this.phase !== "AwaitingConfirmation") {
          const decision = this.status.caseDecision;
          return decision?.suggestionId === offer.id && h("p", { class: "ht-hint" }, [
            ...source, " · ", decision.decision, decision.used ? " · Reuse credited" : " · No reuse credited"]);
        }
        return h("fieldset", { class: "ht-form" }, [
          h("legend", "Optional check from a reviewed Case"), h("small", source),
          h("strong", offer.question), h("small", offer.reason),
          this.caseChoice === "add" ? field("Additional acceptance check",
            editor(this.extraCheck, value => { this.extraCheck = value; }, this.locked, 3000),
            "This check will be appended when you confirm the brief.") :
            this.caseChoice === "dismiss" ? h("p", { role: "status" }, "Dismissed. Your criteria are unchanged.") : h("p", offer.acceptance),
          h("div", { class: "ht-actions" }, [
            this.caseChoice !== "add" && button("Add check", () => { this.caseChoice = "add"; }, this.locked),
            this.caseChoice !== "dismiss" && button("Dismiss", () => { this.caseChoice = "dismiss"; }, this.locked),
            this.caseChoice && button("Undo", () => { this.caseChoice = ""; this.extraCheck = offer.acceptance; }, this.locked)
          ]),
          this.acceptance.length > 3000 && h("p", { role: "alert" }, "Keep the combined acceptance criteria within 3,000 characters.")
        ]);
      },
      confirmation(first) {
        const children = [first ? this.briefFields() : disclosure("Edit the confirmed brief", [this.briefFields()]), first && this.caseCheck(), this.inputs(),
          h("div", { class: "ht-actions" }, [button(first ? "Confirm brief and build plan" : "Rebuild plan", this.plan, this.locked || !this.validBrief, true)])];
        return panel(first ? "Confirm the task brief" : "Plan inputs", children);
      },
      composition(plan) {
        const changes = compositionChanges(this.previousPlan, plan);
        const previousAgent = this.previousPlan?.agent;
        const access = plan.destinationAccess;
        return panel("Agent composition", [
          plan.agent && h("p", { class: "ht-executor" }, ["Selected agent ", entryLink(this.cluster, plan.agent, plan.agent, "Agent"), plan.agentVersion && h("small", `Version ${plan.agentVersion}`)]),
          h("p", plan.summary),
          plan.adaptation && h("div", [h("strong", plan.adaptation.basis), plan.adaptation.case ?
            facts([["Case", entryLink(this.cluster, plan.adaptation.case.name)], ["Version", plan.adaptation.case.version],
              ["Approved by", plan.adaptation.case.approvedBy], ["Retained", plan.adaptation.retained.join(", ")],
              ["Added", plan.adaptation.added.join(", ")], ["Omitted", plan.adaptation.omitted.join(", ")]]) : h("p", "No Case contributed to this proposal.")]), plan.gaps?.length > 0 && h("div", { class: "ht-warning" }, [h("strong", "Gaps to resolve"), h("ul", plan.gaps.map(gap => h("li", gap)))]),
          previousAgent && plan.agent && previousAgent !== plan.agent && h("p", ["The inputs changed the executor from ",
            entryLink(this.cluster, previousAgent, previousAgent, "Agent"), " to ", entryLink(this.cluster, plan.agent, plan.agent, "Agent"), "."]),
          changes.length > 0 && h("div", { class: "ht-changes" }, [h("h3", "Changes from the previous plan"), h("ul", changes.map(([action, item]) => h("li", [action + " ", entryLink(this.cluster, item.name, item.displayName || item.name, item.category)])))]),
          components(this.cluster, plan.components), access?.subject && disclosure("Destination access", [facts([["Identity", access.subject], ["Resource", access.resource], ["Read", access.read ? "Allowed" : "Denied"], ["Write", access.write ? "Allowed" : "Denied"]])]),
          this.changed && h("p", { class: "ht-warning" }, "The inputs have changed. Rebuild the plan to run this revision."),
          button("Run on Substrate", this.run, this.locked || this.phase !== "Planned" || plan.ready !== true || this.changed, true)
        ]);
      },
      execution(run) {
        const plan = run.plan || this.status.plan || {};
        const evidence = run.evidence || [];
        const checks = run.checks || [];
        return panel("Substrate run", [
          run.result && runResult(run.result),
          facts([["Task ID", run.taskId], ["Session ID", run.sessionId], ["Execution ID", run.executionId || this.status.executionId],
            ["Agent profile", plan.agent && entryLink(this.cluster, plan.agent, plan.agent, "Agent")],
            ["Runtime agent", run.agent], ["Agent revision", run.agentRevision], ["Model", run.model], ["Harness", run.harness],
            ["Worker pool", run.workerPool], ["Sandbox", run.sandboxClass]]),
          h("h3", "Run evidence"), evidence.length ? h("ul", { class: "ht-evidence" }, evidence.map((item, i) => h("li", { key: i }, [
            h("strong", item.operation || "Operation"), h("span", valueText(item.outcome)), evidenceFacts(item)
          ]))) : h("p", { class: "ht-hint" }, "No operation evidence has been reported yet."),
          checks.length > 0 && h("div", [h("h3", "Acceptance checks"), h("ul", { class: "ht-evidence" }, checks.map(check => h("li", [
            h("strong", check.label), h("span", check.passed === true ? "Passed" : "Failed"), facts([["Expected", valueText(check.expected)], ["Observed", valueText(check.observed)]])
          ])))]),
          plan.components?.length > 0 && h("div", [h("h3", "Components in the execution plan"), components(this.cluster, plan.components)])
        ]);
      },
      evaluation() {
        const saved = this.status.evaluation || this.task.spec.evaluation;
        return panel("Owner evaluation", [
          saved && h("div", { class: "ht-saved" }, [h("strong", saved.verdict === "accepted" ? "Accepted" : "Needs work"), h("p", saved.comment), saved.by && h("small", ["Recorded by ", saved.by, saved.at && ` · ${saved.at}`])]),
          h("p", { class: "ht-hint" }, ["Task owner · ", this.task.spec.requestedBy]),
          this.owner ? h("form", { class: "ht-form", onSubmit: e => { e.preventDefault(); this.evaluate(); } }, [
            field("Verdict", h("select", { value: this.verdict, disabled: this.locked, onChange: e => { this.verdict = e.target.value; } }, [h("option", { value: "" }, "Choose a verdict"), h("option", { value: "accepted" }, "Accepted"), h("option", { value: "needs-work" }, "Needs work")])),
            field("Evaluation comment", editor(this.comment, value => { this.comment = value; }, this.locked, 3000)),
            h("button", { type: "submit", class: "btn role-primary", disabled: this.locked || !this.verdict || !this.comment.trim() || (saved?.verdict === this.verdict && saved?.comment === this.comment.trim()) }, "Save evaluation")
          ]) : !saved && h("p", "Waiting for the task owner to evaluate the delivery.")
        ]);
      },
      content() {
        const s = this.status;
        const active = this.phase;
        if (active === "Processing") {
          const messages = { elicit: "The task elicitor is reviewing the request.", plan: "Resolving the agent and project components.", run: "Waiting for the current run record." };
          return panel("Processing this revision", [h("p", { role: "status" }, messages[this.task.spec.action]), h("p", { class: "ht-hint" }, "This page updates when the controller reports the current generation.")]);
        }
        if (active === "Clarifying") return this.conversation(true);
        if (active === "AwaitingConfirmation") return [this.confirmation(true), this.conversation(false)];
        if (["Planned", "Blocked"].includes(active)) return [s.plan && this.composition(s.plan), this.confirmation(false), this.conversation(false)];
        if (["Running", "Succeeded", "Failed"].includes(active)) {
          return [active === "Running" && h("p", { class: "ht-progress", role: "status" }, "Running on Substrate. The run record updates here."),
            s.run && this.execution(s.run), active !== "Running" && s.run && this.evaluation(),
            active === "Failed" && !s.executionId && !s.run && s.brief && this.confirmation(false),
            s.plan && !s.run && disclosure("Execution plan", [h("p", s.plan.summary), components(this.cluster, s.plan.components)]), this.conversation(false)];
        }
        return h("p", { role: "status" }, `The project controller reported ${active || "a new task"}. Refresh to see the latest record.`);
      }
    },
    render() {
      const task = this.task;
      return [
        h("nav", { class: "ht-back", "aria-label": "Task navigation" }, [link(this.cluster, "tasks", "All tasks"), task && ui.workspaceLink(this.cluster, this.namespace, task.metadata.name)]),
        h("header", { class: "ht-head" }, [h("div", [h("h1", task?.spec.request || "Task"), h("p", { class: "ht-context" }, ["Project namespace ", h("code", this.namespace)])]),
          button("Reload task", () => this.refresh(true), this.saving || this.loading)]),
        this.error && h("p", { role: "alert", class: "ht-error" }, this.error), this.identityError && h("p", { role: "alert", class: "ht-error" }, this.identityError),
        this.loading && !task && h("p", { role: "status" }, "Loading task…"),
        task && h("div", { class: "ht-columns" }, [h("div", { class: "ht-stack" }, [
          this.actor && !this.owner && h("p", { class: "ht-progress" }, `You can inspect this task. Its owner, ${task.spec.requestedBy}, can submit changes.`),
          this.status.message && observed(task) && h("p", { role: "status", class: "ht-warning" }, this.status.message),
          observed(task) && this.phase !== "AwaitingConfirmation" && this.caseCheck(), this.content()]),
          h("aside", { class: "ht-stack", "aria-label": "Task record" }, [panel("Task record", [phaseBadge(this.phase), facts([
            ["Owner", task.spec.requestedBy], ["Task", this.taskName], ["UID", task.metadata.uid], ["Execution ID", this.status.executionId],
            ["Generation", valueText(task.metadata.generation)],
            ["Observed", valueText(task.status?.observedGeneration)], ["Elicitor", entryLink(this.cluster, this.status.elicitor?.agent || "task-elicitor")],
            ["Executor", this.status.plan?.agent && entryLink(this.cluster, this.status.plan.agent, this.status.plan.agent, "Agent")]
          ]), h("nav", { class: "ht-links" }, [link(this.cluster, "agents", "Inspect agents"), link(this.cluster, "catalog", "Browse catalog")])]),
          task.spec.brief && disclosure("Confirmed brief", [facts(Object.entries(briefLabels).map(([key, name]) => [name, task.spec.brief[key]]))])])])
      ];
    }
  };
})();
