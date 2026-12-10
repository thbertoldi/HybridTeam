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
  query = ref('')
const provider = computed(() => sites.value.find((s) => s.id === site.value))
const siteName = (id) => sites.value.find((s) => s.id === id)?.name || id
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
  project.value = provider.value?.projects[0] || ''
  branch.value = ''
})
async function load() {
  const data = await api('connections')
  sites.value = data.sites
  connections.value = data.connections
  if (!site.value) site.value = sites.value[0]?.id || ''
  if (props.page === 'activity') activity.value = await api('activity')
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
      site: site.value,
      project: project.value,
      ref: branch.value,
    })
    name.value = ''
    show.value = false
    notice.value = 'Connection saved. Sync to import activity.'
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
          <option v-for="s in sites" :key="s.id" :value="s.id">{{ s.name }}</option>
        </select></label
      >
      <label
        >{{ provider?.kind === 'jira' ? 'Jira project' : 'Repository'
        }}<select
          :aria-label="provider?.kind === 'jira' ? 'Jira project' : 'Repository'"
          v-if="provider?.projects.length"
          v-model="project"
          required
        >
          <option v-for="p in provider.projects" :key="p">{{ p }}</option></select
        ><input
          v-else
          v-model="project"
          :placeholder="provider?.kind === 'jira' ? 'tenant/PROJECT' : 'owner/repository'"
          required
          maxlength="220"
      /></label>
      <p v-if="provider?.kind === 'jira' && !provider?.projects.length" class="meta">
        Use tenant/PROJECT for a publicly readable Jira Cloud project. A private project needs a registered
        site credential.
      </p>
      <label v-if="provider?.kind !== 'jira'"
        >Branch (optional)<input v-model="branch" placeholder="Default branch" maxlength="150"
      /></label>
      <button class="btn primary" :disabled="busy">Save connection</button>
    </form>
    <p v-if="loaded && !connections.length && !show" class="empty">No sources connected yet.</p>
    <div class="cards">
      <article v-for="c in connections" :key="c.id" class="catalog-card">
        <span class="square-icon"><Cable :size="21" /></span
        ><small>{{ siteName(c.site) }} · {{ c.enabled ? 'Connected' : 'Paused' }}</small>
        <h2>{{ c.name }}</h2>
        <p>{{ c.project }}{{ c.ref ? ' · ' + c.ref : '' }}</p>
        <div class="connection-stats">
          {{ c.activities }} activities · {{ c.synced ? 'Synced ' + when(c.synced) : 'Awaiting first sync' }}
        </div>
        <div v-if="session.curate" class="actions">
          <button class="btn" @click="sync(c)" :disabled="busy || !c.enabled">
            <RefreshCw :size="14" />Sync now</button
          ><button class="text-btn" :disabled="busy" @click="state(c)">
            {{ c.enabled ? 'Pause' : 'Resume' }}
          </button>
        </div>
      </article>
    </div>
  </template>
  <template v-else
    ><div class="tools">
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
        <h3>{{ e.title }}</h3>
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
