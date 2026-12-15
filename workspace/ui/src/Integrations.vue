<script setup>
import { ref, computed, onMounted, watch } from 'vue'
import {
  GitCommitHorizontal,
  GitPullRequest,
  Cable,
  RefreshCw,
  Plus,
  ArrowUpRight,
  ArrowRight,
  ListTodo,
  Search,
} from 'lucide-vue-next'
import { api, useAction, when, taskLink, catalogLink } from './shared.js'
const props = defineProps({ page: String, session: Object, selected: String })
const { busy, error, act } = useAction()
const sites = ref([]),
  integrations = ref([]),
  connections = ref([]),
  activity = ref([]),
  loaded = ref(false),
  show = ref(false),
  notice = ref(''),
  site = ref(''),
  project = ref(''),
  name = ref(''),
  branch = ref(''),
  filter = ref('All'),
  reference = ref(''),
  choices = ref([]),
  query = ref('')
const integration = computed(() =>
  integrations.value.find((e) => 'catalog:' + e.catalogRevision.name === site.value)
)
const localSites = computed(() => sites.value.filter((s) => s.kind === 'git'))
const provider = computed(() => sites.value.find((s) => s.id === (integration.value?.site || site.value)))
const siteName = (id) => sites.value.find((s) => s.id === id)?.name || id
const revisionLabel = (r) => r.version + ' · revision ' + r.generation
const matches = (c) =>
  integrations.value.filter(
    (e) =>
      e.site === c.site &&
      e.project === c.project &&
      e.ref === c.ref &&
      (!c.catalogRevision || c.catalogRevision.name === e.catalogRevision.name)
  )
const current = (c, e) =>
  c.catalogRevision?.uid === e.catalogRevision.uid &&
  c.catalogRevision?.generation === e.catalogRevision.generation
const needsReview = (c) => c.catalogRevision && !matches(c).some((e) => current(c, e))
const filtered = computed(() =>
  activity.value.filter(
    (e) =>
      (!props.selected || props.selected === e.id) &&
      (filter.value === 'All' ||
        (filter.value === 'Linked to a run' ? e.refs.some((r) => r.task) : e.kind === filter.value)) &&
      [e.title, e.connection_name].join(' ').toLowerCase().includes(query.value.toLowerCase())
  )
)
watch(site, () => {
  project.value = integration.value?.project || provider.value?.projects[0] || ''
  branch.value = integration.value?.ref || ''
})
async function load() {
  const data = await api('connections')
  sites.value = data.sites
  integrations.value = data.integrations
  connections.value = data.connections
  if (!provider.value)
    site.value = integrations.value.length
      ? 'catalog:' + integrations.value[0].catalogRevision.name
      : localSites.value[0]?.id || ''
  if (props.page === 'activity')
    activity.value = await api('activity' + (props.selected ? '?item=' + encodeURIComponent(props.selected) : ''))
}
watch(() => props.selected, () => act(load))
function draftFromReference() {
  act(async () => {
    choices.value = []
    const input = reference.value.trim()
    const matches = await api('activity/resolve', { reference: input.split(/[?#]/, 1)[0] })
    if (matches.length === 1) location.hash = '#/studio?source=' + matches[0].id
    else choices.value = matches
  })
}
onMounted(() =>
  act(async () => {
    try {
      await load()
    } finally {
      loaded.value = true
    }
  })
)
function add() {
  act(async () => {
    await api('connections', {
      name: name.value,
      site: provider.value.id,
      project: integration.value?.project || project.value,
      ref: integration.value?.ref ?? branch.value,
      catalogRevision: integration.value?.catalogRevision || null,
    })
    name.value = ''
    show.value = false
    notice.value = 'Connection saved. Sync to import activity.'
    await load()
  })
}
function adopt(c, e) {
  act(async () => {
    await api('connections/' + c.id + '/revision', {
      revision: c.revision,
      catalogRevision: e.catalogRevision,
    })
    notice.value = 'Connection bound to ' + e.displayName + ' · ' + revisionLabel(e.catalogRevision) + '.'
    await load()
  })
}
function sync(c) {
  act(async () => {
    const receipt = await api('connections/' + c.id + '/sync', {})
    notice.value = 'Read ' + receipt.read + ' activities from ' + c.name + '.'
    await load()
  })
}
function state(c) {
  act(async () => {
    await api('connections/' + c.id + '/state', { enabled: !c.enabled, revision: c.revision })
    notice.value = c.enabled ? 'Connection paused.' : 'Connection resumed.'
    await load()
  })
}
</script>
<template>
  <header class="page-title">
    <h1 v-if="page === 'connections'">Project <em>connections</em></h1>
    <h1 v-else>Activity <em>inbox</em></h1>
    <p>
      {{
        page === 'connections'
          ? 'Connect repositories and issue trackers to this project.'
          : 'Draft a task from a commit or work item. An explicit run reference can link it to an execution recorded in this project.'
      }}
    </p>
  </header>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <p v-if="notice" class="notice" role="status">{{ notice }}</p>
  <template v-if="page === 'connections'"
    ><div class="section-header">
      <h2>Connected sources</h2>
      <button v-if="session.curate" class="btn primary" @click="show = !show">
        <Plus :size="16" />{{ show ? 'Close form' : 'Add connection' }}
      </button>
    </div>
    <p v-if="!session.curate" class="notice">A project connection manager can add, sync or pause a source.</p>
    <form v-if="show" class="panel stack-form form-block" @submit.prevent="add">
      <h2>New connection</h2>
      <label
        >Connection name<input v-model="name" placeholder="Engineering handoff" required maxlength="90"
      /></label>
      <label
        >Provider<select v-model="site" aria-label="Provider">
          <optgroup v-if="integrations.length" label="Approved activity sources">
            <option
              v-for="e in integrations"
              :key="e.catalogRevision.name"
              :value="'catalog:' + e.catalogRevision.name"
            >
              {{ e.displayName }} · {{ revisionLabel(e.catalogRevision) }}
            </option>
          </optgroup>
          <optgroup v-if="localSites.length" label="Operator-provisioned Git">
            <option v-for="s in localSites" :key="s.id" :value="s.id">{{ s.name }}</option>
          </optgroup>
        </select></label
      >
      <p class="meta">
        Manage remote activity sources and their approved scope in the
        <a href="#/catalog">project catalog</a>.
      </p>
      <p v-if="integration">
        {{ siteName(integration.site) }} · {{ integration.project
        }}{{ integration.ref ? ' · ' + integration.ref : '' }} ·
        <a :href="catalogLink(integration.catalogRevision.name)">Inspect revision</a>
      </p>
      <template v-else-if="provider">
        <label
          >Repository<select aria-label="Repository" v-model="project" required>
            <option v-for="p in provider.projects" :key="p">{{ p }}</option>
          </select></label
        >
        <label
          >Branch (optional)<input v-model="branch" placeholder="Default branch" maxlength="150"
        /></label>
      </template>
      <button class="btn primary" :disabled="busy || !provider">Save connection</button>
    </form>
    <p v-if="loaded && !connections.length && !show" class="empty">No sources connected yet.</p>
    <div class="cards">
      <article v-for="c in connections" :key="c.id" class="catalog-card">
        <span class="square-icon"><Cable :size="21" /></span
        ><small>{{ siteName(c.site) }} · {{ c.enabled ? 'Connected' : 'Paused' }}</small>
        <h2>{{ c.name }}</h2>
        <p>{{ c.project }}{{ c.ref ? ' · ' + c.ref : '' }}</p>
        <p v-if="c.catalogRevision">
          <a :href="catalogLink(c.catalogRevision.name)">{{ c.catalogRevision.name }}</a> ·
          {{ revisionLabel(c.catalogRevision) }}
        </p>
        <p v-if="needsReview(c)" class="notice">
          Sync requires a current approved revision for this destination.
        </p>
        <div class="connection-stats">
          {{ c.activities }} activities · {{ c.synced ? 'Synced ' + when(c.synced) : 'Awaiting first sync' }}
        </div>
        <div v-if="session.curate" class="actions">
          <button
            v-for="option in matches(c).filter((e) => !current(c, e))"
            :key="option.catalogRevision.name"
            class="btn"
            @click="adopt(c, option)"
            :disabled="busy"
          >
            Use {{ option.displayName }} · {{ revisionLabel(option.catalogRevision) }}
          </button>
          <button class="btn" @click="sync(c)" :disabled="busy || !c.enabled || needsReview(c)">
            <RefreshCw :size="14" />Sync now</button
          ><button class="text-btn" :disabled="busy" @click="state(c)">
            {{ c.enabled ? 'Pause' : 'Resume' }}
          </button>
        </div>
      </article>
    </div>
  </template>
  <template v-else>
    <form v-if="session.author && !selected" class="panel stack-form" @submit.prevent="draftFromReference">
      <label for="activity-reference">Draft from a synced item</label>
      <div class="reference-row">
        <input id="activity-reference" v-model="reference" :disabled="busy" maxlength="1600"
          placeholder="GitHub or GitLab link, Jira key or Git SHA" autocomplete="off" spellcheck="false"
          aria-describedby="lookup-scope" required @input="choices = []" />
        <button type="submit" class="btn primary" :disabled="busy || !reference.trim()">
          Open draft <ArrowRight :size="15" />
        </button>
      </div>
      <small id="lookup-scope">Searches active connections in this project. Review the text before starting a task.</small>
      <div v-if="choices.length" role="status">
        <p>Choose the source for your draft.</p>
        <p v-for="match in choices" :key="match.id">
          <a :href="'#/studio?source=' + match.id">
            {{ match.connection_name }} · {{ match.project }}{{ match.ref ? ' · ' + match.ref : '' }}
            · {{ match.source_key }} · {{ match.title }}
          </a>
        </p>
      </div>
    </form>
    <div class="tools">
      <label class="search"
        ><Search :size="16" /><input
          v-model="query"
          type="search"
          aria-label="Search activity"
          placeholder="Search activity" /></label
      ><select v-model="filter" aria-label="Activity filter">
        <option v-for="f in ['All', 'Linked to a run', ...new Set(activity.map((e) => e.kind))]" :key="f">
          {{ f }}
        </option></select
      ><button class="icon" aria-label="Refresh activity" :disabled="busy" @click="act(load)">
        <RefreshCw :size="17" />
      </button>
    </div>
    <a v-if="selected" class="back" href="#/activity">View all activity</a>
    <p v-if="loaded && !filtered.length" class="empty">
      No activity in this view. <a href="#/connections">Manage connections</a>
    </p>
    <article v-for="e in filtered" :key="e.id" class="activity-row">
      <span class="row-icon"
        ><component
          :is="
            e.kind === 'commit' ? GitCommitHorizontal : e.kind.includes('request') ? GitPullRequest : ListTodo
          "
          :size="18"
      /></span>
      <div class="row-body">
        <small>{{ e.connection_name }} · {{ e.kind }} · {{ when(e.recorded) }}</small>
        <h2>{{ e.title }}</h2>
        <div v-if="!e.refs.length" class="muted">No linked run</div>
        <div v-for="r in e.refs" :key="r.id" class="run-link">
          <template v-if="r.task"
            ><a :href="taskLink(r.task)">Recorded run <ArrowUpRight :size="13" /></a
            ><a v-if="r.agent" :href="catalogLink(r.agent)">{{ r.agent }}</a
            ><small v-if="r.runtimeAgent">Executor · {{ r.runtimeAgent }}</small></template
          ><small v-else>Unmatched run reference · {{ r.id }}</small>
        </div>
      </div>
      <div class="activity-actions">
        <a v-if="e.url" :href="e.url" target="_blank" rel="noopener">Source <ArrowUpRight :size="13" /></a
        ><a v-if="session.author" class="btn" :href="'#/studio?source=' + e.id"
          >Draft task <ArrowRight :size="14"
        /></a>
      </div></article
  ></template>
</template>
<style scoped>
.reference-row { display: flex; flex-wrap: wrap; gap: .65rem; }
.reference-row input { flex: 1 1 18rem; min-width: 0; }
form [role='status'] a { overflow-wrap: anywhere; }
</style>
