<script setup>
import { ref, computed, nextTick, onMounted, onUnmounted } from 'vue'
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
import { api, useAction, fieldNames, taskPhase, taskTitle, catalogLink, when, validSourceRevision } from './shared.js'
import Status from './Status.vue'
import CaseDraft from './CaseDraft.vue'
import CodexScope from './CodexScope.vue'
import DeliveryReview from './DeliveryReview.vue'
import LearningProposal from './LearningProposal.vue'
import ReviewedReference from './ReviewedReference.vue'
import MemorySuggestions from './MemorySuggestions.vue'
const props = defineProps({ id: String, session: Object })
const emit = defineEmits(['codex-dispatched'])
const task = ref(null),
  names = ref({}),
  answer = ref(''),
  brief = ref({}),
  requirements = ref({}),
  verdict = ref(''),
  comment = ref('')
const { busy, error, act } = useAction()
const pilot = computed(() => props.session.codexPilot === true)
const direct = computed(() => pilot.value && task.value?.status?.classification === 'document')
const fileTask = computed(() => pilot.value && !direct.value)
const sending = ref(false)
const source = computed(() => task.value?.metadata.annotations?.['hybridteam.local/source'])
const sourceRevision = computed(() => task.value?.metadata.annotations?.['hybridteam.local/source-revision'])
const status = computed(() => task.value?.status || {}),
  phase = computed(() => (task.value ? taskPhase(task.value) : 'Processing'))
const mine = computed(() => task.value?.spec.requestedBy === props.session.owner),
  plan = computed(() => status.value.plan),
  run = computed(() => status.value.run)
const canEdit = computed(() => mine.value && !props.session.localCodexReview &&
  (!pilot.value || props.session.editTasks === true))
const canEvaluate = computed(() => mine.value && props.session.editTasks === true && run.value &&
  (pilot.value
    ? phase.value === 'Succeeded' && validSourceRevision(task.value.deliveryReview?.digest) &&
      !task.value.deliveryReview.unavailable && status.value.executionId && run.value.executionId === status.value.executionId
    : ['Succeeded', 'Failed'].includes(phase.value)) &&
  !status.value.evaluation && !task.value.spec.evaluation)
const reviewNotice = ref('')
const addingEvidence = ref(false)
const editable = computed(
  () => canEdit.value && ['AwaitingConfirmation', 'Blocked', 'Planned'].includes(phase.value)
)
const memory = computed(() => pilot.value && props.session.localMemory === true && props.session.proposeCases === true)
const referenceDigest = ref('')
const references = ref([])
const referenceError = ref('')
const loadingReferences = ref(false)
const suggest = computed(() => memory.value && props.session.memorySuggestions === true)
const lookup = computed(() => (phase.value === 'Clarifying' ? task.value.spec.request : brief.value.outcome || '').trim())
const searched = ref('')
const matches = ref([])
const retrieval = ref(null)
const browsing = ref(false)
const selected = computed(() => references.value.find(r => r.digest === referenceDigest.value))
const unavailable = computed(() => memory.value && !!referenceDigest.value && !selected.value)
let latestLookup = 0
async function refreshReferences(all = false) {
  if (!memory.value) return
  const id = ++latestLookup
  const text = lookup.value
  loadingReferences.value = true
  referenceError.value = ''
  matches.value = []
  try {
    const narrow = !all && suggest.value && text
    const result = narrow
      ? await api('memory/suggest', { text, selected: referenceDigest.value || undefined, explain: true })
      : { references: await api('memory/references'), suggestions: [] }
    if (!alive || id !== latestLookup) return
    browsing.value = !narrow
    references.value = result.references
    retrieval.value = result.retrieval
    matches.value = result.suggestions
    searched.value = text
  } catch (e) {
    if (!alive || id !== latestLookup) return
    references.value = []
    referenceError.value = e.message
  } finally {
    if (id === latestLookup) loadingReferences.value = false
  }
}
const canDraft = computed(() =>
  props.session.proposeCases === true && phase.value === 'Succeeded' &&
  status.value.evaluation?.verdict === 'accepted' && status.value.classification === 'engineering' &&
  plan.value?.adaptation?.memory === 'enabled' && run.value?.toolCalls?.length === 0
)
const comparison = computed(() => plan.value?.adaptation?.catalogComparison)
const removals = computed(() => new Map((plan.value?.composition?.removals || []).map(item => [item.name, item])))
const options = computed(() => status.value.executorChoices || { agents: {}, skills: {} })
const offer = computed(() => status.value.caseSuggestion)
const choice = ref('')
const extraCheck = ref('')
const proposedBrief = computed(() => {
  const result = { ...brief.value }
  if (phase.value === 'AwaitingConfirmation' && offer.value && choice.value === 'add') {
    result.acceptance = [result.acceptance?.trim(), extraCheck.value.trim()].filter(Boolean).join('\n')
  }
  return result
})
const overLimit = computed(() => fileTask.value
  ? Object.keys(fieldNames).some(k => proposedBrief.value[k]?.length > 1500) ||
    /[\r\n]/.test(proposedBrief.value.acceptance)
  : proposedBrief.value.acceptance?.length > 3000)
function buildPlan() {
  if (unavailable.value) return
  const fields = { brief: proposedBrief.value, requirements: requirements.value }
  if (memory.value && referenceDigest.value) fields.referenceDigest = referenceDigest.value
  if (phase.value === 'AwaitingConfirmation' && offer.value && choice.value) {
    if (choice.value === 'add' && !extraCheck.value.trim()) return
    const decision = choice.value === 'dismiss' ? 'dismissed'
      : extraCheck.value.trim() === offer.value.acceptance ? 'accepted' : 'edited'
    fields.caseDecision = { suggestionId: offer.value.id, decision }
    if (decision === 'edited') fields.caseDecision.editedCheck = extraCheck.value.trim()
  }
  if (!overLimit.value) change('plan', fields)
}
function inputsFor(task) {
  const r = task.spec.requirements || task.status?.suggestedRequirements
  if (r?.source === 'brief' || !r)
    return { source: 'brief', materials: r?.materials || '', preferredAgent: r?.preferredAgent || '', requiredSkills: [...(r?.requiredSkills || [])] }
  return { source: r.source, includeMarker: r.includeMarker || false, record: r.record || '', report: r.report || '' }
}
function setMode(mode) {
  requirements.value = mode === 'brief'
    ? { source: 'brief', materials: '', preferredAgent: '', requiredSkills: [] }
    : { source: 'supplied', includeMarker: false, record: '', report: '' }
}
function briefFor(task) {
  const draft = { ...(task.spec.brief || task.status?.brief || {}) }
  if (!draft.acceptance && task.status?.acceptanceProposal) draft.acceptance = task.status.acceptanceProposal
  return draft
}
const dirty = computed(() => task.value && (
  (memory.value && referenceDigest.value !== (task.value.spec.referenceDigest || '')) ||
  JSON.stringify(brief.value) !== JSON.stringify(briefFor(task.value)) ||
  JSON.stringify(requirements.value) !== JSON.stringify(inputsFor(task.value))))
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
  const previous = task.value
  if (!t.deliveryReview) addingEvidence.value = false
  if (previous && (previous.metadata.uid !== t.metadata.uid || previous.status?.executionId !== t.status?.executionId)) {
    verdict.value = comment.value = reviewNotice.value = ''
  } else if (previous?.deliveryReview?.digest && !t.spec.evaluation &&
      previous.deliveryReview.digest !== t.deliveryReview?.digest && (verdict.value || comment.value)) {
    verdict.value = ''
    reviewNotice.value = 'The evidence changed. Check the updated delivery before choosing a verdict.'
  }
  task.value = t
  const key =
    t.metadata.uid +
    ':' +
    (t.status?.confirmedAt || '') +
    ':' +
    (t.status?.answerCount || 0) +
    ':' +
    (t.status?.suggestedRequirements?.source || Boolean(t.status?.brief)) +
    ':' +
    (t.status?.caseSuggestion?.id || '')
  if (force || formKey !== key) {
    choice.value = ''
    extraCheck.value = t.status?.caseSuggestion?.acceptance || ''
    if (t.spec.brief || t.status?.brief) brief.value = briefFor(t)
    requirements.value = inputsFor(t)
    referenceDigest.value = t.spec.referenceDigest || ''
    formKey = key
    if (editable.value || (suggest.value && canEdit.value && phase.value === 'Clarifying')) refreshReferences()
  }
}
async function refresh() {
  const before = task.value
  const t = await api('tasks/' + encodeURIComponent(props.id))
  if (alive && (!pilot.value || before === task.value)) assign(t)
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
    const [t, entries] = await Promise.all([api('tasks/' + encodeURIComponent(props.id)), api(props.session.catalogViews ? 'catalog?view=labels' : 'catalog')])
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
function reloadReview() {
  act(refresh)
}
function focusSection(id) {
  const section = document.getElementById(id)
  section?.focus()
  section?.scrollIntoView({ block: 'start' })
}
function evaluate() {
  if (!canEvaluate.value || addingEvidence.value || !verdict.value || !comment.value.trim() || task.value.deliveryReview?.unavailable) return
  change('evaluate', { verdict: verdict.value, comment: comment.value, evidenceDigest: task.value.deliveryReview?.digest })
}
async function change(action, fields = {}) {
  await act(async () => {
    const t = task.value
    sending.value = pilot.value && action === 'run'
    try {
      assign(
        await api('tasks/' + encodeURIComponent(props.id) + '/actions', {
          action,
          uid: t.metadata.uid,
          revision: t.metadata.resourceVersion,
          ...fields,
        }),
        pilot.value && (action === 'reply' || action === 'plan')
      )
      if (action === 'reply') answer.value = ''
      if (fileTask.value && action === 'run' && props.session.codexRunEnabled === true)
        emit('codex-dispatched')
      if (action === 'evaluate') {
        comment.value = ''
        await refresh()
      }
    } catch (e) {
      if (e.status === 409) await refresh()
      throw e
    } finally {
      sending.value = false
    }
  })
  if (pilot.value) {
    await nextTick()
    const targets = { reply: 'task-brief', plan: 'codex-scope', run: 'codex-running', evaluate: 'owner-evaluation' }
    if (alive) focusSection(error.value ? 'task-error' : targets[action])
  }
}
</script>
<template>
  <a class="back" href="#/studio"><ArrowLeft :size="15" />Task studio</a>
  <p v-if="error" id="task-error" tabindex="-1" class="error" role="alert">{{ error }}</p>
  <p v-if="!task">Opening task…</p>
  <template v-else
    ><header class="page-title detail-title">
      <span v-if="phase === 'Succeeded' && run && !status.evaluation" class="status review-pending">Awaiting owner review</span>
      <Status v-else :value="phase" />
      <h1>{{ taskTitle(task.spec.request) }}</h1>
      <p>
        {{ when(task.metadata.creationTimestamp) }} · {{ mine && !pilot ? 'Your task' : task.spec.requestedBy }} ·
        <span v-if="session.localCodexReview">Local batch · Read only</span>
        <span v-else-if="pilot">Local Codex pilot</span>
        <a v-else :href="session.rancher + '/tasks?task=' + encodeURIComponent(id)" target="_blank" rel="noopener"
          >Open in Rancher <ArrowUpRight :size="12" /></a
        >
      </p>
      <details v-if="source" class="import-context" :open="!run">
        <summary>Task origin and revision</summary>
        <div class="source-revision">
        <span v-if="pilot && plan?.origin">{{ plan.origin.project }} · {{ plan.origin.kind }} {{ plan.origin.key }}</span>
        <a :href="'#/activity?item=' + encodeURIComponent(source)"
          aria-label="Imported activity" aria-describedby="current-import">
          Imported activity <span id="current-import">(Current import)</span>
        </a>
        <strong>Source revision used</strong>
        <code v-if="validSourceRevision(sourceRevision)">{{ sourceRevision }}</code>
        <span v-else>Not recorded</span>
        </div>
      </details>
      <button v-if="pilot && canEvaluate" type="button" class="btn assess" @click="focusSection('owner-evaluation')">
        Owner evaluation
      </button>
      <a v-if="memory && phase === 'Succeeded' && plan?.adaptation?.memory === 'enabled'"
        class="btn" :href="'#/curation?task=' + encodeURIComponent(id)">Review memory suggestions</a>
    </header>
    <ReviewedReference v-if="pilot && plan?.memoryReference" :entry="plan.memoryReference"
      :sent="task.deliveryReview?.inputs?.some(item => item.field === 'memoryReference' && item.role === 'sent')"
      :planned="true" />
    <CodexScope v-if="pilot && phase === 'Planned' && plan" :plan="plan" :direct="direct" :enabled="direct ? session.documentTasks : session.codexRunEnabled !== false"
      :allowed="canEdit" :busy="busy || unavailable || (loadingReferences && !!referenceDigest)" :dirty="dirty" :sending="sending"
      @run="change('run', { planDigest: $event })" />
    <p v-if="pilot && phase === 'Running'" id="codex-running" role="status" tabindex="-1" class="notice">
      The local operator is running the Codex plan.
    </p>
    <DeliveryReview v-if="task.deliveryReview" :key="task.metadata.uid + ':' + status.executionId"
      :task="task" :editable="Boolean(canEvaluate && !pilot)" @refresh="reloadReview" @editing="addingEvidence = $event" />
    <LearningProposal v-if="memory && mine && session.codexLearning === true && phase === 'Succeeded' &&
      plan?.adaptation?.memory === 'enabled' && validSourceRevision(task.deliveryReview?.digest) && !task.deliveryReview.unavailable"
      :key="task.metadata.uid + ':' + status.executionId + ':' + task.deliveryReview.digest" :task="task" />
    <div class="detail-grid">
      <div class="detail-main">
        <section v-if="phase === 'Failed' && status.effectStatus === 'unknown'" class="notice" role="status">
          <h2>Execution outcome unknown</h2>
          <p>{{ status.message || 'The destination may have received the work. Check before starting another task.' }}</p>
          <p>Execution ID · <code>{{ status.executionId }}</code></p>
        </section>
        <p v-else-if="status.message" class="notice" role="status">{{ status.message }}</p>
        <section v-if="run && !task.deliveryReview" class="panel result-panel">
          <div class="section-header">
            <h2>Execution result</h2>
            <ShieldCheck :size="21" />
          </div>
          <dl v-if="plan?.source !== 'brief' && (parsed?.check || parsed?.outcome)" class="result-facts">
            <div v-for="k in ['check', 'outcome', 'marker'].filter((k) => parsed[k])" :key="k">
              <dt>{{ k }}</dt>
              <dd>{{ parsed[k] }}</dd>
            </div>
          </dl>
          <p v-else class="preserve">{{ run.result || run.state }}</p>
          <p v-if="plan?.source === 'brief'">The task owner evaluates the returned artifact against the confirmed acceptance criteria.</p>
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
        <section
          v-if="status.evaluation || canEvaluate"
          class="panel" tabindex="-1" id="owner-evaluation"
        >
          <h2>Owner evaluation</h2>
          <p v-if="direct">Evaluate the document against your brief. The learning proposal has a separate review in Curation.</p>
          <p v-else-if="pilot">This local assessment records the operator’s decision. Project approval and repository changes are separate.</p>
          <div v-if="status.evaluation">
            <strong>{{ status.evaluation.verdict }}</strong>
            <p class="preserve">{{ status.evaluation.comment }}</p>
            <small>{{ status.evaluation.by }} · {{ when(status.evaluation.at) }}</small>
          </div>
          <form v-else class="stack-form" @submit.prevent="evaluate">
            <p v-if="reviewNotice" role="status" class="notice">{{ reviewNotice }}</p>
            <p v-if="!pilot">Assess the whole delivery against the confirmed criteria. Case approval is a separate decision.</p>
            <label
              >Decision<select v-model="verdict" required>
                <option value="" disabled>Choose a verdict</option>
                <option value="accepted">Accepted</option>
                <option value="needs-work">Needs work</option>
              </select></label
            ><label
              >Assessment<textarea v-model="comment" required rows="3" maxlength="3000"></textarea></label
            ><button class="btn primary" :disabled="busy || addingEvidence || !verdict || !comment.trim() || task.deliveryReview?.unavailable">Save evaluation</button>
          </form>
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
              <span>{{ m.role === 'assistant' ? 'Task elicitor' : pilot ? task.spec.requestedBy : mine ? 'You' : 'Task owner' }}</span>
              <p>{{ m.text }}</p>
            </div>
          </div>
          <template v-if="suggest && phase === 'Clarifying' && canEdit">
            <MemorySuggestions v-if="searched === lookup" :retrieval="retrieval" :matches="matches" :references="references" />
            <p v-if="referenceError" class="meta" role="status">Project memory is unavailable. You can still reply.</p>
          </template>
          <form
            v-if="phase === 'Clarifying' && canEdit"
            @submit.prevent="change('reply', { answer })"
            class="reply"
          >
            <p v-if="pilot && status.question?.text && status.question.text !== status.dialogue?.at(-1)?.text">
              {{ status.question.text }}
            </p>
            <label for="reply">Your reply</label
            ><textarea
              id="reply"
              v-model="answer"
              rows="3"
              :maxlength="fileTask ? 1500 : direct ? 3000 : 5000"
              required
              placeholder="Add the missing details…"
            ></textarea
            ><button class="btn primary" :disabled="busy || !answer.trim()">
              Send reply <Send :size="15" />
            </button>
          </form>
          <p v-if="phase === 'Processing' || (phase === 'Running' && !pilot)" role="status" class="notice">
            {{
              phase === 'Running'
                ? 'The agent is working in Substrate.'
                : 'The project is updating this task.'
            }}
          </p>
        </section>
        <section v-if="status.brief || task.spec.brief" class="panel" id="task-brief" tabindex="-1">
          <h2>Task brief</h2>
          <p v-if="offer && status.caseDecision?.suggestionId === offer.id" class="notice">
            <a :href="catalogLink(offer.case.name)">{{ offer.case.name }}</a>
            · revision {{ offer.case.generation }} · {{ status.caseDecision.decision }}
            · {{ status.caseDecision.used ? 'Reuse credited' : 'No reuse credited' }}
          </p>
          <form v-if="editable" class="stack-form" :class="{ 'pilot-brief': pilot }" @submit.prevent="buildPlan">
            <section v-if="offer && phase === 'AwaitingConfirmation'" class="stack-form case-offer" aria-label="Optional Case check">
              <h3>Optional check from a reviewed Case</h3>
              <small>
                <a :href="catalogLink(offer.case.name)">{{ offer.case.name }}</a>
                · {{ offer.case.version }} · revision {{ offer.case.generation }} · reviewed by {{ offer.case.approvedBy }}
              </small>
              <strong>{{ offer.question }}</strong>
              <small>{{ offer.reason }}</small>
              <label v-if="choice === 'add'">Additional acceptance check
                <textarea v-model="extraCheck" required rows="2" maxlength="3000"></textarea>
                <small>This check will be appended when you confirm the brief.</small>
              </label>
              <p v-else-if="choice === 'dismiss'" role="status">Dismissed. Your criteria are unchanged.</p>
              <p v-else>{{ offer.acceptance }}</p>
              <div class="actions">
                <button v-if="choice !== 'add'" type="button" class="btn" @click="choice = 'add'">Add check</button>
                <button v-if="choice !== 'dismiss'" type="button" class="text-btn" @click="choice = 'dismiss'">Dismiss</button>
                <button v-if="choice" type="button" class="text-btn" @click="choice = ''; extraCheck = offer.acceptance">Undo</button>
              </div>
              <small v-if="overLimit" role="alert">Keep the combined acceptance criteria within 3,000 characters.</small>
            </section>
            <p v-if="fileTask" id="brief-guidance" class="meta">Use one acceptance criterion on a single line. Each field allows up to 1,500 characters.</p>
            <label v-for="(title, k) in fieldNames" :key="k">
              {{ title }}<small v-if="k === 'acceptance' && status.acceptanceProposal && !task.spec.brief">Suggested by the elicitor. Edit or keep this check when you confirm.</small>
              <textarea v-if="fileTask && k === 'acceptance'" v-model="brief[k]" rows="3" maxlength="1500" @keydown.enter.prevent
                :aria-describedby="overLimit ? 'criterion-error' : 'brief-guidance'" :aria-invalid="overLimit" required></textarea>
              <textarea v-else v-model="brief[k]" rows="2" :maxlength="fileTask ? 1500 : 3000" required></textarea>
            </label>
            <label v-if="!pilot && status.executorChoices">Delivery mode
              <select :value="requirements.source === 'brief' ? 'brief' : 'report'" @change="setMode($event.target.value)">
                <option value="brief">Engineering deliverable from the brief and materials</option>
                <option value="report">Extract the outcome of a CI report</option>
              </select>
            </label>
            <template v-if="pilot">
              <p v-if="overLimit" id="criterion-error" class="error" role="alert">Keep each field within 1,500 characters and the criterion on one line.</p>
              <label v-if="direct">Supporting material (optional)
                <textarea v-model="requirements.materials" maxlength="12000" rows="4" placeholder="Supply facts, observations or a draft to work from."></textarea>
              </label>
              <p v-else class="meta">The local operator selected the file, skills and executor profile.</p>
              <template v-if="memory">
                <template v-if="suggest && !browsing && !loadingReferences && !referenceError">
                  <p v-if="searched !== lookup" class="meta" role="status">The outcome changed. Refresh references to check the new text. Your selection stays the same.</p>
                  <MemorySuggestions v-else-if="matches.length" :retrieval="retrieval" :matches="matches" :references="references"
                    :selected="referenceDigest" :busy="busy" selectable @choose="referenceDigest = $event" />
                  <p v-else class="meta">No close match for this outcome. Browse the reviewed references or continue without one.</p>
                </template>
                <label>Reviewed reference (optional)
                  <select v-model="referenceDigest" :disabled="busy || loadingReferences">
                    <option value="">No reference</option>
                    <option v-if="unavailable" :value="referenceDigest" disabled>Previous choice unavailable</option>
                    <option v-for="ref in references" :key="ref.digest" :value="ref.digest">{{ ref.kind }} · {{ ref.title }} · R{{ ref.revision }}</option>
                  </select>
                </label>
                <p v-if="referenceError" class="error" role="alert">{{ referenceError }}</p>
                <p v-if="loadingReferences" class="meta">Checking project memory…</p>
                <p v-else-if="unavailable" role="alert" class="error">Choose a current revision or No reference and rebuild the plan.</p>
                <p v-else-if="browsing && !references.length && !referenceError" class="meta">No approved revisions are available. You can continue without one.</p>
                <ReviewedReference v-if="selected" :entry="selected" />
                <div class="actions">
                  <button type="button" class="text-btn" :disabled="busy || loadingReferences" @click="refreshReferences()">Refresh references</button>
                  <button v-if="suggest && !browsing" type="button" class="text-btn" :disabled="busy || loadingReferences"
                    @click="refreshReferences(true)">Browse all references</button>
                </div>
              </template>
            </template>
            <template v-else-if="requirements.source === 'brief'">
              <label>Supporting material (optional)
                <textarea v-model="requirements.materials" rows="4" maxlength="12000" placeholder="Paste source code, an API contract, a diff or project notes."></textarea>
              </label>
              <label>Executor profile
                <select v-model="requirements.preferredAgent">
                  <option value="">Choose from the task requirements</option>
                  <option v-for="(title, name) in options.agents" :key="name" :value="name">{{ title }}</option>
                </select>
              </label>
              <details><summary>Require specific skills</summary>
                <label v-for="(skill, name) in options.skills" :key="name" class="inline">
                  <input v-model="requirements.requiredSkills" type="checkbox" :value="name" />{{ skill.label }}
                </label>
              </details>
            </template>
            <template v-else>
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
              marker</label>
            </template>
            <button class="btn primary" :disabled="busy || unavailable || overLimit || (choice === 'add' && !extraCheck.trim())">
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
        <CaseDraft v-if="canDraft" :managed="!pilot" :key="task.metadata.uid + ':' + task.metadata.resourceVersion" :task="task" />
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
            <template v-if="plan.adaptation && !pilot">
              <p v-if="plan.adaptation.case">Based on approved Case <a :href="catalogLink(plan.adaptation.case.name)">{{ plan.adaptation.case.name }}</a>,
                version {{ plan.adaptation.case.version }}, generation {{ plan.adaptation.case.generation }}. Approved by {{ plan.adaptation.case.approvedBy }}.</p>
              <p v-else>Composed from the project catalog. No Case contributed to this proposal.</p>
              <p v-if="plan.adaptation.case">Retained: {{ plan.adaptation.retained.join(', ') || 'none' }}.
                Added: {{ plan.adaptation.added.join(', ') || 'none' }}. Omitted: {{ plan.adaptation.omitted.join(', ') || 'none' }}.</p>
              <template v-if="comparison">
                <p v-if="comparison.effect === 'changed'">
                  Compared with the initial catalog choice ({{ comparison.agent }}), the Case changed the configuration.
                  <span v-if="comparison.added.length"> Added {{ comparison.added.join(', ') }}.</span>
                  <span v-if="comparison.removed.length"> Removed {{ comparison.removed.join(', ') }}.</span>
                  {{ comparison.promptChanged ? 'The executor prompt changed.' : 'The executor prompt stayed the same.' }}
                </p>
                <p v-else-if="comparison.effect === 'unchanged'">The catalog alone proposed the same configuration.</p>
                <p v-else>The catalog alone could not identify a sufficient configuration.</p>
                <p class="muted">This comparison uses catalog rankings before runtime checks. No alternative was run.</p>
              </template>
              <small>Required capabilities · {{ (plan.requiredCapabilities || []).join(', ') }}</small>
            </template>
            <p v-if="plan.composition">
              Candidate configuration · {{ plan.composition.costReason }}
            </p>
            <ul v-if="plan.gaps?.length" class="notice">
              <li v-for="g in plan.gaps" :key="g">{{ g }}</li>
            </ul>
            <div v-for="c in plan.components" :key="c.name" class="component-line">
              <small>{{ c.category }} · {{ c.version }}</small
              ><a :href="catalogLink(c.name)">{{ c.displayName || c.name }} <ArrowUpRight :size="13" /></a>
              <p>{{ c.reason }}</p>
              <details v-if="removals.has(c.name)">
                <summary>What if we remove this component?</summary>
                <p v-for="reason in removals.get(c.name).reasons" :key="reason">{{ reason }}</p>
              </details>
              <details>
                <summary>Planned revision</summary>
                <dl class="brief-read">
                  <div v-if="c.reference">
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
            <p v-if="!pilot && phase === 'Planned' && dirty" class="notice">Rebuild the configuration to run with your edits.</p>
            <button
              v-if="canEdit && !pilot && phase === 'Planned' && plan.ready"
              class="btn primary"
              :disabled="busy || dirty"
              @click="change('run')"
            >
              <Play :size="16" />Run in Substrate
            </button>
          </template>
          <template v-else-if="pilot">
            <a v-if="requirements.preferredAgent" class="agent-title" :href="catalogLink(requirements.preferredAgent)">
              {{ display(requirements.preferredAgent) }} <ArrowUpRight :size="16" />
            </a>
            <p v-if="direct">The author works with the brief, supplied material and any reviewed reference you select. This task cannot write to a repository.</p>
            <p v-else>Confirm the brief to inspect the source file, test and component versions for this local profile.</p>
            <dl class="brief-read">
              <div v-if="requirements.requiredSkills?.length"><dt>Skills</dt><dd>{{ requirements.requiredSkills.map(display).join(', ') }}</dd></div>
              <div v-if="requirements.materials"><dt>Supporting material</dt><dd>{{ requirements.materials }}</dd></div>
            </dl>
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
<style scoped>
.review-pending { color: var(--accent); background: var(--accent-soft) }
.import-context { font-size: .87rem; margin: 8px 0; color: var(--muted) }
.import-context summary { cursor: pointer; width: fit-content; padding: 4px 0 }
.detail-title .btn { margin: 4px 8px 0 0 }
.assess { min-height: 44px; margin-top: 10px; }
.pilot-brief textarea { field-sizing: content; min-height: 4.5rem; max-height: 14rem; }
#task-brief, #owner-evaluation { scroll-margin-top: 1rem; }
.source-revision { display: flex; align-items: baseline; gap: 4px 10px; flex-wrap: wrap; }
.source-revision a { min-height: 30px; display: inline-flex; align-items: center; gap: 4px; flex-wrap: wrap; }
.source-revision code { font-size: .79rem; overflow-wrap: anywhere; }
.case-offer {
  border-left: 3px solid var(--accent);
  border-radius: 6px;
  background: var(--accent-soft);
  padding: 16px;
  gap: 10px;
  overflow-wrap: anywhere;
}
.case-offer h3 { font-size: .9rem; margin: 0; }
.case-offer small { color: var(--ink); font-weight: 400; }
.case-offer small a { text-decoration: underline; }
.case-offer strong { font-size: 1.05rem; }
.case-offer p { margin: 0; }
</style>
