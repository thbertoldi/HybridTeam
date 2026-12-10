<script setup>
import { ref, computed, onMounted, onUnmounted } from 'vue'
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  CircleAlert,
  Layers3,
  MessageSquare,
  Play,
  Send,
  ShieldCheck,
} from 'lucide-vue-next'
import { api, useAction, fieldNames, taskPhase, taskTitle, catalogLink, when } from './shared.js'
import Status from './Status.vue'
const props = defineProps({ id: String, session: Object })
const task = ref(null),
  names = ref({}),
  answer = ref(''),
  brief = ref({}),
  requirements = ref({}),
  verdict = ref('accepted'),
  comment = ref('')
const { busy, error, act } = useAction()
const status = computed(() => task.value?.status || {}),
  phase = computed(() => (task.value ? taskPhase(task.value) : 'Processing'))
const mine = computed(() => task.value?.spec.requestedBy === props.session.owner),
  plan = computed(() => status.value.plan),
  run = computed(() => status.value.run)
const editable = computed(
  () => mine.value && ['AwaitingConfirmation', 'Blocked', 'Planned'].includes(phase.value)
)
const parsed = computed(() => {
  try {
    return JSON.parse(
      String(run.value?.result || '')
        .trim()
        .replace(/^```(?:json)?\s*|\s*```$/gi, '')
    )
  } catch {
    return null
  }
})
let timer,
  alive = true,
  formKey = ''
function display(name) {
  return names.value[name] || name
}
function assign(t, force = false) {
  task.value = t
  const key =
    t.metadata.uid +
    ':' +
    (t.status?.confirmedAt || '') +
    ':' +
    (t.status?.answerCount || 0) +
    ':' +
    Boolean(t.status?.brief)
  if (force || formKey !== key) {
    if (t.spec.brief || t.status?.brief) brief.value = { ...(t.spec.brief || t.status.brief) }
    const r = t.spec.requirements || t.status?.suggestedRequirements
    if (r) requirements.value = { ...r }
    else requirements.value = { source: 'supplied', includeMarker: false, report: '', record: '' }
    formKey = key
  }
}
async function refresh() {
  const t = await api('tasks/' + encodeURIComponent(props.id))
  if (alive) assign(t)
}
async function poll() {
  try {
    if (!busy.value && alive) await refresh()
  } catch (e) {
    if (alive) error.value = e.message
  }
  if (alive) timer = setTimeout(poll, ['Processing', 'Running'].includes(phase.value) ? 1800 : 8000)
}
onMounted(async () => {
  try {
    const [t, entries] = await Promise.all([api('tasks/' + encodeURIComponent(props.id)), api('catalog')])
    if (!alive) return
    assign(t)
    names.value = Object.fromEntries(entries.map((e) => [e.name, e.spec.displayName]))
  } catch (e) {
    error.value = e.message
  }
  if (alive) timer = setTimeout(poll, 1600)
})
onUnmounted(() => {
  alive = false
  clearTimeout(timer)
})
function change(action, fields = {}) {
  act(async () => {
    const t = task.value
    try {
      assign(
        await api('tasks/' + encodeURIComponent(props.id) + '/actions', {
          action,
          uid: t.metadata.uid,
          revision: t.metadata.resourceVersion,
          ...fields,
        })
      )
      if (action === 'reply') answer.value = ''
      if (action === 'evaluate') comment.value = ''
    } catch (e) {
      if (e.status === 409) await refresh()
      throw e
    }
  })
}
</script>
<template>
  <a class="back" href="#/studio"><ArrowLeft :size="15" />Task studio</a>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <p v-if="!task">Opening task…</p>
  <template v-else
    ><header class="page-title detail-title">
      <Status :value="phase" />
      <h1>{{ taskTitle(task.spec.request) }}</h1>
      <p>
        {{ when(task.metadata.creationTimestamp) }} · {{ mine ? 'Your task' : task.spec.requestedBy }} ·
        <a :href="session.rancher + '/tasks?task=' + encodeURIComponent(id)" target="_blank" rel="noopener"
          >Open in Rancher <ArrowUpRight :size="12" /></a
        ><template v-if="task.metadata.annotations?.['hybridteam.local/source']">
          ·
          <a :href="'#/activity?item=' + task.metadata.annotations['hybridteam.local/source']"
            >Imported activity</a
          ></template
        >
      </p>
    </header>
    <div class="detail-grid">
      <div class="detail-main">
        <section v-if="run" class="panel result-panel">
          <div class="section-header">
            <h2>Execution result</h2>
            <ShieldCheck :size="21" />
          </div>
          <dl v-if="parsed?.check || parsed?.outcome" class="result-facts">
            <div v-for="k in ['check', 'outcome', 'marker'].filter((k) => parsed[k])" :key="k">
              <dt>{{ k }}</dt>
              <dd>{{ parsed[k] }}</dd>
            </div>
          </dl>
          <p v-else class="preserve">{{ run.result || run.state }}</p>
          <div v-for="check in run.checks" :key="check.label" class="check">
            <component :is="check.passed ? CheckCircle2 : CircleAlert" :size="16" />{{ check.label }}
          </div>
          <details>
            <summary>Execution evidence</summary>
            <dl class="definition">
              <dt>Runtime agent</dt>
              <dd>{{ run.agent }}</dd>
              <dt>Worker pool</dt>
              <dd>{{ run.workerPool }}</dd>
              <dt>Observed tool calls</dt>
              <dd>{{ run.toolCalls?.length || 0 }}</dd>
              <dt>Execution ID</dt>
              <dd>{{ status.executionId }}</dd>
            </dl>
            <details>
              <summary>Original result and receipt</summary>
              <pre>{{ JSON.stringify(run, null, 2) }}</pre>
            </details>
          </details>
        </section>
        <section class="panel">
          <div class="section-header">
            <h2>Conversation</h2>
            <MessageSquare :size="20" />
          </div>
          <div class="messages">
            <div
              v-for="(m, i) in status.dialogue || [{ role: 'user', text: task.spec.request }]"
              :key="i"
              class="message"
              :class="m.role"
            >
              <span>{{ m.role === 'assistant' ? 'Task elicitor' : mine ? 'You' : 'Task owner' }}</span>
              <p>{{ m.text }}</p>
            </div>
          </div>
          <form
            v-if="phase === 'Clarifying' && mine"
            @submit.prevent="change('reply', { answer })"
            class="reply"
          >
            <label for="reply">Your reply</label
            ><textarea
              id="reply"
              v-model="answer"
              rows="3"
              maxlength="5000"
              required
              placeholder="Add the missing details…"
            ></textarea
            ><button class="btn primary" :disabled="busy || !answer.trim()">
              Send reply <Send :size="15" />
            </button>
          </form>
          <p v-if="phase === 'Processing' || phase === 'Running'" role="status" class="notice">
            {{
              phase === 'Running'
                ? 'The agent is working in Substrate.'
                : 'The project is updating this task.'
            }}
          </p>
        </section>
        <section v-if="status.brief || task.spec.brief" class="panel">
          <h2>Task brief</h2>
          <form v-if="editable" class="stack-form" @submit.prevent="change('plan', { brief, requirements })">
            <label v-for="(title, k) in fieldNames" :key="k"
              >{{ title }}<textarea v-model="brief[k]" rows="2" maxlength="3000" required></textarea>
            </label>
            <fieldset>
              <legend>Report source</legend>
              <label class="inline"
                ><input v-model="requirements.source" type="radio" value="supplied" /> Supplied with the
                task</label
              ><label class="inline"
                ><input v-model="requirements.source" type="radio" value="project" /> Project record</label
              >
            </fieldset>
            <label v-if="requirements.source === 'supplied'"
              >Supplied report<textarea
                v-model="requirements.report"
                required
                rows="2"
                maxlength="12000"
              ></textarea>
            </label>
            <label v-else
              >Project record<input
                v-model="requirements.record"
                placeholder="ci-run-4821"
                required
                maxlength="150"
            /></label>
            <label class="inline"
              ><input type="checkbox" v-model="requirements.includeMarker" /> Include the exact evidence
              marker</label
            ><button class="btn primary" :disabled="busy">
              {{ plan ? 'Rebuild configuration' : 'Confirm brief & plan' }}<ArrowRight :size="16" />
            </button>
          </form>
          <dl v-else class="brief-read">
            <div v-for="(title, k) in fieldNames" :key="k">
              <dt>{{ title }}</dt>
              <dd>{{ (task.spec.brief || status.brief)[k] }}</dd>
            </div>
          </dl>
        </section>
        <section
          v-if="status.evaluation || (run && mine && ['Succeeded', 'Failed'].includes(phase))"
          class="panel"
        >
          <h2>Owner evaluation</h2>
          <div v-if="status.evaluation">
            <strong>{{ status.evaluation.verdict }}</strong>
            <p class="preserve">{{ status.evaluation.comment }}</p>
            <small>{{ status.evaluation.by }} · {{ when(status.evaluation.at) }}</small>
          </div>
          <form v-else class="stack-form" @submit.prevent="change('evaluate', { verdict, comment })">
            <label
              >Decision<select v-model="verdict">
                <option value="accepted">Accepted</option>
                <option value="needs-work">Needs work</option>
              </select></label
            ><label
              >Assessment<textarea v-model="comment" required rows="3" maxlength="3000"></textarea></label
            ><button class="btn" :disabled="busy">Save evaluation</button>
          </form>
        </section>
      </div>
      <aside class="detail-side">
        <section class="panel config">
          <div class="section-header">
            <h2>Agent configuration</h2>
            <Layers3 :size="20" />
          </div>
          <template v-if="plan"
            ><a v-if="plan.agent" class="agent-title" :href="catalogLink(plan.agent)"
              >{{ display(plan.agent) }} <ArrowUpRight :size="16"
            /></a>
            <p>{{ plan.summary }}</p>
            <ul v-if="plan.gaps?.length" class="notice">
              <li v-for="g in plan.gaps" :key="g">{{ g }}</li>
            </ul>
            <div v-for="c in plan.components" :key="c.name" class="component-line">
              <small>{{ c.category }} · {{ c.version }}</small
              ><a :href="catalogLink(c.name)">{{ c.displayName || c.name }} <ArrowUpRight :size="13" /></a>
              <p>{{ c.reason }}</p>
              <details>
                <summary>Planned revision</summary>
                <dl class="brief-read">
                  <div>
                    <dt>Reference</dt>
                    <dd>{{ c.reference }}</dd>
                  </div>
                  <div v-for="(value, key) in c.settings" :key="key">
                    <dt>{{ key }}</dt>
                    <dd>{{ value }}</dd>
                  </div>
                </dl>
              </details>
            </div>
            <button
              v-if="mine && phase === 'Planned' && plan.ready"
              class="btn primary"
              :disabled="busy"
              @click="change('run')"
            >
              <Play :size="16" />Run in Substrate
            </button>
          </template>
          <p v-else>
            After you confirm the brief, the project will select an executor and show which components it
            needs.
          </p>
        </section>
      </aside>
    </div>
  </template>
</template>
