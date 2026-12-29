<script setup>
import ExperienceSearch from './ExperienceSearch.vue'
import { ref, onMounted, computed } from 'vue'
import {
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
import { api, useAction, when, taskTitle, taskLink, catalogLink, label, validSourceRevision } from './shared.js'
import Status from './Status.vue'
import DraftSource from './DraftSource.vue'

const props = defineProps({ session: Object, source: String })
const tasks = ref([]),
  profiles = ref([]),
  request = ref(''),
  editor = ref(null),
  draftSource = ref(null),
  currentSource = ref(null),
  needsReview = ref(false),
  loaded = ref(false),
  query = ref(''),
  filter = ref('All'),
  action = ref('')
const { busy, error, act } = useAction()
const key = crypto.randomUUID()
const title = (task) => taskTitle(task.request) || task.name
const hasOwner = computed(() => typeof props.session.owner === 'string' && !!props.session.owner.trim())
const mine = (task) => hasOwner.value && task.owner === props.session.owner
const canEdit = computed(() => hasOwner.value && props.session.readTasks === true && props.session.editTasks === true)
const actions = {
  answer: 'Answer question',
  confirm: 'Confirm brief',
  block: 'Inspect block',
  plan: 'Review plan',
  evaluate: 'Evaluate result',
}

function nextAction(task) {
  if (!canEdit.value || !mine(task)) return
  switch (task.phase) {
    case 'Clarifying': return 'answer'
    case 'AwaitingConfirmation': return 'confirm'
    case 'Blocked': return 'block'
    case 'Planned': return task.planReady === true ? 'plan' : undefined
    case 'Succeeded':
    case 'Failed': return task.hasRun === true && task.accepted == null &&
      (!props.session.codexPilot || task.phase === 'Succeeded') ? 'evaluate' : undefined
  }
}

const groups = computed(() => {
  const term = query.value.trim().toLowerCase()
  const matches = tasks.value
    .filter((task) => !term || title(task).toLowerCase().includes(term))
    .map((task) => ({ task, next: nextAction(task) }))
  const views = { All: matches, Mine: matches.filter(({ task }) => mine(task)) }
  const queue = Object.fromEntries(Object.keys(actions).map((key) => [key, []]))
  if (canEdit.value) {
    for (const row of views.Mine) {
      if (row.next) queue[row.next].push(row)
    }
    views['My actions'] = Object.values(queue).flat()
  }
  return { views, queue }
})
const inQueue = computed(() => canEdit.value && filter.value === 'My actions')
const visible = computed(() => {
  if (inQueue.value && action.value) return groups.value.queue[action.value]
  return groups.value.views[filter.value] || []
})
const missingSource = computed(() => Boolean(props.source && !draftSource.value))
const documents = computed(() => props.session.documentTasks && !props.source)
const requestLimit = computed(() => props.session.codexPilot && !documents.value ? 1500 : 8000)
const tooLong = computed(() => request.value.length > requestLimit.value)
const sourceReady = computed(() => currentSource.value?.sourceEnabled === true &&
  validSourceRevision(currentSource.value.sourceRevision))
const canStart = computed(() => props.session.author && !busy.value && !tooLong.value && !!request.value.trim() &&
  (!props.session.codexPilot || documents.value || Boolean(props.source && draftSource.value)) &&
  (!props.source || (sourceReady.value && !needsReview.value)))

function profileIcon(spec) {
  if (spec.settings?.role === 'Elicitation') return MessageSquareText
  if (spec.capabilities?.includes('engineering.deliver')) return CodeXml
  if (spec.capabilities?.includes('ci.read-report')) return ChartNoAxesColumn
  if (spec.capabilities?.includes('ci.summarize')) return FileCheck2
  return Layers3
}
async function refresh() {
  const [items, entries] = await Promise.all([api('tasks'), api(props.session.catalogViews ? 'catalog?view=agents' : 'catalog')])
  tasks.value = items
  profiles.value = entries.filter((e) => e.spec.category === 'Agent' &&
    (props.session.localCodexReview || props.session.codexPilot || e.spec.enabled))
  loaded.value = true
  if (missingSource.value) await readSource()
}

async function readSource() {
  currentSource.value = null
  const activity = await api('activity?item=' + encodeURIComponent(props.source))
  const item = activity.find((e) => e.id === props.source)
  if (!item) throw Error('This source item is unavailable.')
  const scope = props.session.codexPilot && props.session.codexScope
  if (scope && (item.kind !== scope.kind || item.source_key !== scope.key || item.project !== scope.project))
    throw Error('Choose the selected pilot item in Activity.')
  currentSource.value = item
  // Only the first import seeds the editor. A refreshed item is a comparison, even after a pause.
  if (!draftSource.value) {
    draftSource.value = item
    request.value = [item.title, item.body].filter(Boolean).join('\n\n').slice(0, 8000)
  }
  if (!sourceReady.value || item.sourceRevision !== draftSource.value.sourceRevision) needsReview.value = true
}

function useCurrentRevision() {
  if (!sourceReady.value || busy.value) return
  draftSource.value = currentSource.value
  needsReview.value = false
  error.value = ''
  editor.value.focus()
}
onMounted(() => act(refresh))
function selectView(name) {
  filter.value = name
  action.value = ''
}
function clearFilters() {
  query.value = ''
  selectView('All')
}
function start() {
  if (!canStart.value) return
  act(async () => {
    const body = { request: request.value, key, source: draftSource.value?.id || null }
    if (draftSource.value) body.sourceRevision = draftSource.value.sourceRevision
    try {
      const t = await api('tasks', body)
      location.hash = taskLink(t.metadata.name)
    } catch (e) {
      if (!props.source || e.status !== 409) throw e
      await readSource()
      // A catalog or task-key conflict also returns 409. Adopting the same import cannot resolve it.
      if (sourceReady.value && currentSource.value.sourceRevision === draftSource.value.sourceRevision) throw e
    }
  })
}
</script>
<template>
  <header class="page-title studio-title">
    <h1>Task studio</h1>
    <a v-if="session.readTasks !== false" class="text-link" href="#/usage">
      <ChartNoAxesColumn :size="17" />Usage metrics<ArrowRight :size="14" />
    </a>
  </header>
  <div class="studio-grid">
    <div>
      <section v-if="session.localCodexReview" class="composer batch-overview">
        <h2>Local Codex batch</h2>
        <p>Open a task to compare the proposed patch with the original file, inspect its inputs and check the regression result.</p>
        <small>Read only · A passing check leaves the decision with the task owner.</small>
      </section>
      <section v-else-if="session.codexPilot && !source && !documents" class="composer batch-overview">
        <h2>Start from imported activity</h2>
        <p>Select <strong>Draft task</strong> on the synced item to review the brief and the proposed file.</p>
        <p v-if="session.codexRunEnabled === false" class="notice">Plan only · No Codex run is available in this session.</p>
        <a class="btn primary" href="#/activity">Open activity <ArrowRight :size="16" aria-hidden="true" /></a>
      </section>
      <form v-else class="composer" @submit.prevent="start">
        <label class="composer-title" for="task-request">
          <SquarePen :size="20" />What needs doing?
        </label>
        <DraftSource v-if="draftSource" :draft="draftSource" :current="currentSource"
          :busy="busy" :ready="sourceReady" :review="needsReview"
          @refresh="act(readSource)" @use-current="useCurrentRevision" />
        <p v-if="documents" class="meta">Ask for a document, analysis or procedure. Define how to check it, then review the plan before sending it to Codex.</p>
        <p v-else-if="session.codexPilot" class="meta">Starting a task opens a conversation. Review the plan before sending anything to Codex.</p>
        <span v-if="draftSource" class="draft-label">Your draft</span>
        <textarea
          id="task-request"
          ref="editor"
          :aria-describedby="tooLong ? 'request-length' : draftSource ? 'source-status' : undefined"
          :aria-invalid="tooLong || undefined"
          v-model="request"
          :maxlength="requestLimit"
          :rows="draftSource ? 5 : 3"
          placeholder="Describe the outcome and how to verify it…"
          :disabled="!session.author || missingSource"
          aria-keyshortcuts="Control+Enter Meta+Enter"
          required
          @keydown.ctrl.enter.prevent="start"
          @keydown.meta.enter.prevent="start"
        ></textarea>
        <p v-if="tooLong" role="alert" id="request-length" class="error">Shorten the imported text to 1,500 characters to start.</p>
        <div class="composer-bottom">
          <a v-if="!source && (!session.codexPilot || session.codexScope !== null)" href="#/activity"><Paperclip :size="16" /> Import activity</a>
          <small v-if="request.length >= requestLimit * .9">{{ request.length }} / {{ requestLimit }}</small>
          <small v-else class="shortcut">Ctrl or ⌘ + Enter</small>
          <button class="btn primary" :disabled="!canStart" title="Start a task (Ctrl or ⌘ + Enter)">
            Start a task <ArrowRight :size="16" />
          </button>
        </div>
        <ExperienceSearch v-if="session.experienceSearch" :request="request" :local="session.codexPilot" />
        <p v-if="!session.author" class="notice">
          You can’t create tasks in this project. <a v-if="!session.codexPilot" href="#/permissions">Check project access</a>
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
            v-for="(items, name) in groups.views"
            :key="name"
            :aria-pressed="filter === name"
            @click="selectView(name)"
          >
            {{ name }}
            <span v-if="loaded" class="count" :class="{ pending: name === 'My actions' && items.length }">
              {{ items.length }}
            </span>
          </button>
          <select v-if="inQueue" v-model="action" aria-label="Filter by action">
            <option value="">All actions</option>
            <option v-for="(text, key) in actions" :key="key" :value="key">
              {{ text }} ({{ groups.queue[key].length }})
            </option>
          </select>
        </div>
        <div class="task-list">
          <p v-if="!loaded" role="status">{{ busy ? 'Loading tasks…' : 'Tasks unavailable.' }}</p>
          <p v-else-if="!visible.length" class="empty" role="status">
            <template v-if="query.trim()">No matching tasks in this view.</template>
            <template v-else-if="inQueue">{{ action ? 'No tasks need this action.' : 'No tasks need your attention.' }}</template>
            <template v-else>No tasks in this view.</template>
            <button v-if="query || filter !== 'All'" class="text-btn" @click="clearFilters">
              Clear filters
            </button>
          </p>
          <a v-for="{ task: t, next } in visible" :key="t.name" :href="taskLink(t.name)" class="task-row">
            <component :is="t.scheduled ? Timer : t.origin ? Paperclip : FileText" :size="18" class="task-icon" />
            <span class="row-body">
              <strong>{{ title(t) }}</strong>
              <small>
                {{ mine(t) && !session.codexPilot ? 'You' : t.owner }} · {{ when(t.created) }}
                <template v-if="t.scheduled"> · Scheduled</template>
              </small>
            </span>
            <span class="task-state">
              <span v-if="t.phase === 'Planned' && t.planReady !== true" class="status">Planned</span>
              <span v-else-if="t.phase === 'Succeeded' && t.hasRun && t.accepted == null" class="status">Awaiting review</span>
              <Status v-else :value="t.phase" />
              <span v-if="next" class="next-action">{{ actions[next] }}</span>
            </span>
            <ChevronRight :size="16" class="row-arrow" />
          </a>
        </div>
      </section>
    </div>
    <aside class="profile-panel" aria-labelledby="agents-heading">
      <div class="section-header">
        <h2 id="agents-heading">{{ session.localCodexReview ? 'Batch agents' : session.codexPilot ? 'Local profiles' : 'Project agents' }}</h2>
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

<style scoped src="./studio-queue.css"></style>
<style scoped>
.batch-overview h2 { margin: 0; font-size: 1.2rem }
.batch-overview p { margin: 8px 0 12px; max-width: 68ch }
.draft-label { display: block; margin-top: 16px; font-weight: 650; font-size: .88rem; }
.draft-label + textarea { margin-top: 6px; }
.draft-label ~ .composer-bottom > .btn { margin-left: auto; }
</style>
