<script setup>
import { ref, onMounted, computed } from 'vue'
import {
  ArrowUpRight,
  ArrowRight,
  FileText,
  Paperclip,
  Feather,
  Layers3,
  Shapes,
  ChevronRight,
  RotateCw,
} from 'lucide-vue-next'
import { api, useAction, when, taskTitle, taskLink, catalogLink, label } from './shared.js'
import Status from './Status.vue'
const props = defineProps({ session: Object, source: String })
const tasks = ref([]),
  profiles = ref([]),
  request = ref(''),
  sourceItem = ref(null),
  loading = ref(true),
  filter = ref('All')
const { busy, error, act } = useAction()
let key = crypto.randomUUID()
const visible = computed(() =>
  tasks.value.filter(
    (t) =>
      filter.value === 'All' ||
      (filter.value === 'Mine' && t.owner === props.session.owner) ||
      (filter.value === 'Needs input' && ['Clarifying', 'AwaitingConfirmation', 'Blocked'].includes(t.phase))
  )
)
async function refresh() {
  ;[tasks.value, profiles.value] = await Promise.all([api('tasks'), api('catalog')])
  profiles.value = profiles.value.filter((e) => e.spec.category === 'Agent' && e.spec.enabled)
}
onMounted(() =>
  act(async () => {
    try {
      await refresh()
      if (props.source) {
        sourceItem.value = (await api('activity')).find((e) => e.id === props.source)
        if (!sourceItem.value) throw Error('This source item is unavailable.')
        request.value = [sourceItem.value.title, sourceItem.value.body]
          .filter(Boolean)
          .join('\n\n')
          .slice(0, 8000)
      }
    } finally {
      loading.value = false
    }
  })
)
function start() {
  act(async () => {
    const t = await api('tasks', { request: request.value, key, source: sourceItem.value?.id || null })
    location.hash = taskLink(t.metadata.name)
  })
}
</script>
<template>
  <header class="page-title">
    <h1>Task <em>studio</em></h1>
    <p>Describe the work, inspect the proposed agent and review the result.</p>
  </header>
  <div class="studio-grid">
    <div>
      <form class="composer" @submit.prevent="start">
        <div class="composer-title">
          <span class="square-icon small"><Feather :size="18" /></span
          ><label for="task-request">What needs doing?</label>
        </div>
        <p v-if="sourceItem" class="source-tag">
          <Paperclip :size="14" /> From {{ sourceItem.connection_name }}
        </p>
        <textarea
          id="task-request"
          v-model="request"
          maxlength="8000"
          rows="3"
          placeholder="Describe a task for your project team…"
          :disabled="!session.author"
          required
        ></textarea>
        <div class="composer-bottom">
          <a href="#/activity"><Paperclip :size="15" /> Import activity</a
          ><button class="btn primary" :disabled="busy || !request.trim() || !session.author">
            Start a task <ArrowRight :size="16" />
          </button>
        </div>
      </form>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <section class="section">
        <div class="section-header">
          <h2>Project tasks</h2>
          <a class="text-link" href="/api/metrics" target="_blank" rel="noopener">Usage metrics <ArrowUpRight :size="14" /></a>
          <button class="icon" aria-label="Refresh tasks" :disabled="busy" @click="act(refresh)">
            <RotateCw :size="16" />
          </button>
        </div>
        <div class="filters" aria-label="Filter tasks">
          <button
            v-for="f in ['All', 'Mine', 'Needs input']"
            :key="f"
            :aria-pressed="filter === f"
            @click="filter = f"
          >
            {{ f }}
          </button>
        </div>
        <div class="task-list">
          <p v-if="loading">Loading tasks…</p>
          <p v-else-if="!visible.length" class="empty">No tasks in this view.</p>
          <a v-for="t in visible" :key="t.name" :href="taskLink(t.name)" class="task-row">
            <span class="row-icon"><FileText :size="18" /></span
            ><span class="row-body"
              ><strong>{{ taskTitle(t.request) }}</strong
              ><small>{{ when(t.created) }}<template v-if="t.scheduled"> · Scheduled</template></small></span
            ><Status :value="t.phase" /><ChevronRight :size="15" class="row-arrow"
          /></a>
        </div>
      </section>
    </div>
    <aside class="studio-side">
      <section class="profile-panel">
        <div class="agent-art" aria-hidden="true">
          <svg viewBox="0 0 320 88" preserveAspectRatio="xMidYMid slice">
            <defs>
              <pattern id="dots" width="15" height="15" patternUnits="userSpaceOnUse">
                <circle cx="5" cy="5" r="0.8" fill="#9ebbb0" />
              </pattern>
            </defs>
            <path fill="url(#dots)" d="M0 0h320v88H0z" />
            <g stroke="#79ab94" fill="none" stroke-width="1.5">
              <path d="M0 45h57q10 0 17-8l14-15q7-7 19-7h104q12 0 22 11l10 10q7 9 18 9h59" />
              <path d="M0 45h85q10 0 18 8l13 12q7 8 21 8h43q12 0 20-8l31-28q9-8 23-8h66" />
              <path d="M0 45h320" />
            </g>
            <g stroke="#cfe6c6" fill="#254639">
              <circle cx="88" cy="45" r="5" />
              <circle cx="160" cy="15" r="5" />
              <circle cx="192" cy="72" r="5" />
              <path d="m261 38 7 7-7 7-7-7z" fill="#e5bc80" />
            </g>
          </svg>
        </div>
        <div class="profile-inner">
          <div class="section-header">
            <h2>Project agents</h2>
            <Shapes :size="18" />
          </div>
          <p>Inspect the profiles available to this project.</p>
          <a v-for="e in profiles" :key="e.name" class="profile-link" :href="catalogLink(e.name)"
            ><span class="agent-icon"><Layers3 :size="16" /></span
            ><span
              ><strong>{{ label(e) }}</strong
              ><small>{{ e.spec.settings?.role || e.spec.category }}</small></span
            ><ChevronRight :size="14"
          /></a>
          <a class="text-link" href="#/catalog">Explore catalog <ArrowUpRight :size="15" /></a>
        </div>
      </section>
    </aside>
  </div>
</template>
