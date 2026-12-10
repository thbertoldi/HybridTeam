<script setup>
import { computed, ref, onMounted, onUnmounted, watch } from 'vue'
import { Timer, Plus, ArrowUpRight, Pause, Play, RotateCw } from 'lucide-vue-next'
import { api, useAction, when, duration, taskTitle, taskLink } from './shared.js'
import Status from './Status.vue'
const props = defineProps({ session: Object })
const { busy, error, act } = useAction()
const rules = ref([]),
  tasks = ref([]),
  connections = ref([]),
  kind = ref(props.session.author ? 'repeat' : 'sync'),
  target = ref(''),
  name = ref(''),
  minutes = ref(1440),
  show = ref(false),
  loaded = ref(false),
  notice = ref('')
const targets = computed(() =>
  kind.value === 'repeat'
    ? tasks.value
        .filter((t) => t.owner === props.session.owner && t.phase === 'Succeeded' && t.executionId)
        .map((t) => ({ id: t.name, name: taskTitle(t.request) }))
    : connections.value.filter((c) => c.enabled).map((c) => ({ id: c.id, name: c.name }))
)
watch(
  targets,
  (v) => {
    if (!v.some((e) => e.id === target.value)) target.value = v[0]?.id || ''
  },
  { immediate: true }
)
let timer,
  alive = true
async function refresh() {
  const next = await api('automations')
  if (alive) rules.value = next
}
onMounted(() => {
  act(async () => {
    try {
      const [t, c] = await Promise.all([api('tasks'), api('connections')])
      tasks.value = t
      connections.value = c.connections
      await refresh()
    } finally {
      loaded.value = true
    }
  })
  timer = setInterval(async () => {
    if (busy.value || !rules.value.some((r) => r.enabled)) return
    try {
      await refresh()
    } catch (e) {
      error.value = e.message
    }
  }, 4000)
})
onUnmounted(() => {
  alive = false
  clearInterval(timer)
})
function create() {
  act(async () => {
    await api('automations', {
      kind: kind.value,
      name: name.value,
      target: target.value,
      minutes: Number(minutes.value),
    })
    show.value = false
    name.value = ''
    notice.value = 'Draft saved. Authorize it to start the timer.'
    await refresh()
  })
}
function toggle(r) {
  act(async () => {
    await api('automations/' + r.id + '/state', { enabled: !r.enabled, revision: r.revision })
    notice.value = r.enabled ? 'Timer paused.' : 'Timer enabled under your project permissions.'
    await refresh()
  })
}
function trigger(r) {
  act(async () => {
    await api('automations/' + r.id + '/run', {})
    notice.value = 'An occurrence is queued.'
    await refresh()
  })
}
function targetName(r) {
  return r.kind === 'repeat'
    ? taskTitle(tasks.value.find((t) => t.name === r.target)?.request) || r.target
    : connections.value.find((c) => c.id === r.target)?.name || r.target
}
</script>
<template>
  <header class="page-title">
    <h1>Project <em>automations</em></h1>
    <p>Repeat a confirmed task or sync a source on a timer.</p>
  </header>
  <p v-if="error" role="alert" class="error">{{ error }}</p>
  <p v-if="notice" role="status" class="notice">{{ notice }}</p>
  <div class="section-header">
    <h2>Your schedules</h2>
    <button v-if="session.author || session.curate" class="btn primary" @click="show = !show">
      <Plus :size="16" />{{ show ? 'Close form' : 'New schedule' }}
    </button>
  </div>
  <form v-if="show" class="stack-form panel form-block" @submit.prevent="create">
    <h2>New schedule</h2>
    <label>Name<input v-model="name" required maxlength="90" placeholder="Morning CI handoff" /></label>
    <label
      >Action<select v-model="kind">
        <option v-if="session.author" value="repeat">Repeat a completed task</option>
        <option v-if="session.curate" value="sync">Sync a connection</option>
      </select></label
    >
    <label
      >{{ kind === 'repeat' ? 'Source task' : 'Connection'
      }}<select v-model="target" required>
        <option v-for="t in targets" :key="t.id" :value="t.id">{{ t.name }}</option>
      </select></label
    >
    <p v-if="!targets.length" class="notice">
      {{
        kind === 'repeat'
          ? 'Complete one of your tasks with a recorded execution plan first.'
          : 'Enable a project connection first.'
      }}
    </p>
    <label
      >Frequency<select v-model="minutes">
        <option v-for="(d, n) in duration" :key="n" :value="Number(n)">{{ d }}</option>
      </select></label
    >
    <button class="btn primary" :disabled="busy || !target">Save draft</button>
  </form>
  <p v-if="loaded && !rules.length && !show" class="empty">You have no schedules in this project.</p>
  <article v-for="r in rules" :key="r.id" class="panel rule">
    <div class="rule-top">
      <span class="square-icon"><Timer :size="21" /></span>
      <div>
        <small
          >{{ duration[r.minutes] }} ·
          {{ r.enabled ? 'Active' : r.occurrences.length ? 'Paused' : 'Draft' }}</small
        >
        <h2>{{ r.name }}</h2>
      </div>
    </div>
    <a v-if="r.kind === 'repeat'" class="text-link" :href="taskLink(r.target)"
      >{{ targetName(r) }} <ArrowUpRight :size="14" /></a
    ><span v-else>{{ targetName(r) }}</span>
    <p>
      {{
        r.kind === 'repeat'
          ? 'The project rebuilds the plan for each run. A changed configuration waits for review.'
          : 'The source is read under your project permissions.'
      }}
    </p>
    <p v-if="r.enabled" class="meta">
      Next occurrence {{ when(r.next_due) }} · Authorization expires {{ when(r.expires) }}
    </p>
    <p v-else class="meta">
      {{ r.message || 'Authorization creates an expiring credential scoped to this cluster.' }}
    </p>
    <div class="actions">
      <button class="btn" :disabled="busy" @click="toggle(r)">
        <component :is="r.enabled ? Pause : Play" :size="15" />{{
          r.enabled ? 'Pause schedule' : 'Authorize & enable'
        }}</button
      ><button v-if="r.enabled" class="text-btn" @click="trigger(r)" :disabled="busy">
        <RotateCw :size="14" />Run now
      </button>
    </div>
    <div v-if="r.occurrences.length" class="history">
      <h3>Recent occurrences</h3>
      <div v-for="o in r.occurrences" :key="o.id" class="occurrence">
        <span>{{ when(o.due) }} · {{ o.trigger }}</span
        ><Status :value="o.state" /><a v-if="o.task" :href="taskLink(o.task)"
          >Open task <ArrowUpRight :size="13" /></a
        ><small v-if="o.message">{{ o.message }}</small>
      </div>
    </div>
  </article>
</template>
