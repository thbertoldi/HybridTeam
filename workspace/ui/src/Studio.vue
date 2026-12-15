<script setup>
import { ref, onMounted, computed } from 'vue'
import {
  ArrowUpRight,
  ArrowRight,
  ChartNoAxesColumn,
  ChevronRight,
  CodeXml,
  FileCheck2,
  FileText,
  Layers3,
  MessageSquareText,
  Paperclip,
  RotateCw,
  Search,
  SquarePen,
  Timer,
} from 'lucide-vue-next'
import { api, useAction, when, taskTitle, taskLink, catalogLink, label } from './shared.js'
import Status from './Status.vue'

const props = defineProps({ session: Object, source: String })
const tasks = ref([]),
  profiles = ref([]),
  request = ref(''),
  sourceItem = ref(null),
  loaded = ref(false),
  query = ref(''),
  filter = ref('All')
const { busy, error, act } = useAction()
const key = crypto.randomUUID()
const title = (task) => taskTitle(task.request) || task.name
const groups = computed(() => {
  const term = query.value.trim().toLowerCase()
  const matches = term ? tasks.value.filter((t) => title(t).toLowerCase().includes(term)) : tasks.value
  return {
    All: matches,
    Mine: matches.filter((t) => t.owner === props.session.owner),
    'Needs input': matches.filter((t) => ['Clarifying', 'AwaitingConfirmation', 'Blocked'].includes(t.phase)),
  }
})
const visible = computed(() => groups.value[filter.value])
const missingSource = computed(() => Boolean(props.source && !sourceItem.value))
const canStart = computed(() => props.session.author && !missingSource.value && !busy.value && !!request.value.trim())

function profileIcon(spec) {
  if (spec.settings?.role === 'Elicitation') return MessageSquareText
  if (spec.capabilities?.includes('engineering.deliver')) return CodeXml
  if (spec.capabilities?.includes('ci.read-report')) return ChartNoAxesColumn
  if (spec.capabilities?.includes('ci.summarize')) return FileCheck2
  return Layers3
}
async function refresh() {
  const [items, entries] = await Promise.all([api('tasks'), api('catalog')])
  tasks.value = items
  profiles.value = entries.filter((e) => e.spec.category === 'Agent' && e.spec.enabled)
  loaded.value = true
  // Retry a missing import, but never overwrite an edited draft on refresh.
  if (missingSource.value) {
    const activity = await api('activity?item=' + encodeURIComponent(props.source))
    sourceItem.value = activity.find((e) => e.id === props.source)
    if (!sourceItem.value) throw Error('This source item is unavailable.')
    request.value = [sourceItem.value.title, sourceItem.value.body]
      .filter(Boolean)
      .join('\n\n')
      .slice(0, 8000)
  }
}
onMounted(() => act(refresh))
function clearFilters() {
  query.value = ''
  filter.value = 'All'
}
function start() {
  if (!canStart.value) return
  act(async () => {
    const t = await api('tasks', { request: request.value, key, source: sourceItem.value?.id || null })
    location.hash = taskLink(t.metadata.name)
  })
}
</script>
<template>
  <header class="page-title studio-title">
    <h1>Task studio</h1>
    <a class="text-link" href="/api/metrics" target="_blank" rel="noopener">
      <ChartNoAxesColumn :size="17" />Usage metrics<ArrowUpRight :size="14" />
    </a>
  </header>
  <div class="studio-grid">
    <div>
      <form class="composer" @submit.prevent="start">
        <label class="composer-title" for="task-request">
          <SquarePen :size="20" />What needs doing?
        </label>
        <a v-if="sourceItem" class="source-tag" :href="'#/activity?item=' + encodeURIComponent(sourceItem.id)">
          <Paperclip :size="14" />From {{ sourceItem.connection_name }}
        </a>
        <textarea
          id="task-request"
          v-model="request"
          maxlength="8000"
          rows="3"
          placeholder="Describe the outcome and how to verify it…"
          :disabled="!session.author || missingSource"
          aria-keyshortcuts="Control+Enter Meta+Enter"
          required
          @keydown.ctrl.enter.prevent="start"
          @keydown.meta.enter.prevent="start"
        ></textarea>
        <div class="composer-bottom">
          <a href="#/activity"><Paperclip :size="16" /> Import activity</a>
          <small v-if="request.length >= 7200">{{ request.length }} / 8000</small>
          <small v-else class="shortcut">Ctrl or ⌘ + Enter</small>
          <button class="btn primary" :disabled="!canStart" title="Start a task (Ctrl or ⌘ + Enter)">
            Start a task <ArrowRight :size="16" />
          </button>
        </div>
        <p v-if="!session.author" class="notice">
          You can’t create tasks in this project. <a href="#/permissions">Check project access</a>
        </p>
      </form>
      <p v-if="busy && missingSource" class="notice" role="status">Loading activity…</p>
      <p v-if="error" class="error" role="alert">
        {{ error }}
        <button v-if="!loaded || missingSource" class="text-btn" @click="act(refresh)">Try again</button>
        <a v-if="missingSource" href="#/activity">View activity</a>
      </p>
      <section class="section project-tasks" aria-labelledby="project-tasks">
        <div class="section-header">
          <h2 id="project-tasks">Project tasks</h2>
          <label class="search">
            <Search :size="16" />
            <input v-model="query" aria-label="Search tasks" type="search" placeholder="Search tasks" />
          </label>
          <button class="icon" aria-label="Refresh tasks" title="Refresh tasks" :disabled="busy" @click="act(refresh)">
            <RotateCw :size="16" />
          </button>
        </div>
        <div class="filters" role="group" aria-label="Filter tasks">
          <button
            v-for="(items, name) in groups"
            :key="name"
            :aria-pressed="filter === name"
            @click="filter = name"
          >
            {{ name }} <span v-if="loaded" class="count">{{ items.length }}</span>
          </button>
        </div>
        <div class="task-list">
          <p v-if="!loaded" role="status">{{ busy ? 'Loading tasks…' : 'Tasks unavailable.' }}</p>
          <p v-else-if="!visible.length" class="empty" role="status">
            {{ query.trim() ? 'No matching tasks in this view.' : 'No tasks in this view.' }}
            <button v-if="query || filter !== 'All'" class="text-btn" @click="clearFilters">
              Clear filters
            </button>
          </p>
          <a v-for="t in visible" :key="t.name" :href="taskLink(t.name)" class="task-row">
            <component :is="t.scheduled ? Timer : t.origin ? Paperclip : FileText" :size="18" class="task-icon" />
            <span class="row-body">
              <strong>{{ title(t) }}</strong>
              <small>
                {{ t.owner === session.owner ? 'You' : t.owner }} · {{ when(t.created) }}
                <template v-if="t.scheduled"> · Scheduled</template>
              </small>
            </span>
            <Status :value="t.phase" />
            <ChevronRight :size="16" class="row-arrow" />
          </a>
        </div>
      </section>
    </div>
    <aside class="profile-panel" aria-labelledby="agents-heading">
      <div class="section-header">
        <h2 id="agents-heading">Project agents</h2>
        <span v-if="loaded" class="count">{{ profiles.length }}</span>
      </div>
      <p v-if="!loaded" role="status">{{ busy ? 'Loading agents…' : 'Agents unavailable.' }}</p>
      <p v-else-if="!profiles.length">No enabled agents in this project.</p>
      <a v-for="e in profiles" :key="e.name" class="profile-link" :href="catalogLink(e.name)">
        <span class="agent-icon"><component :is="profileIcon(e.spec)" :size="19" /></span>
        <span>
          <strong>{{ label(e) }}</strong>
          <small>
            {{ e.spec.settings?.role || e.spec.category }}
            <template v-if="e.spec.version"> · {{ e.spec.version }}</template>
          </small>
        </span>
        <ChevronRight :size="15" />
      </a>
      <a class="text-link" href="#/catalog">Explore catalog <ArrowRight :size="16" /></a>
    </aside>
  </div>
</template>
