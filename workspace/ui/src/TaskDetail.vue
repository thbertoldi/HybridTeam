<script setup>
import { ref, computed, defineAsyncComponent, nextTick, onMounted, onUnmounted } from 'vue'
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpRight,
  CheckCircle2,
  CircleAlert,
  History,
  Hourglass,
  Layers3,
  MessageSquare,
  Play,
  Send,
  ShieldCheck,
} from 'lucide-vue-next'
import { api, canDraftFromRun, matchesAgentDestination, originalChecksPassed, useAction, fieldNames, queueMessage, taskPhase, taskTitle,
  catalogLink, taskLink, when, validSourceRevision } from './shared.js'
import { historyLink, provider, sourceLink } from './traceLinks.js'
import Status from './Status.vue'
import CaseDraft from './CaseDraft.vue'
import CaseAdaptation from './CaseAdaptation.vue'
import CodexScope from './CodexScope.vue'
import { projectWork } from './projectWork.js'
import AgentExecution from './AgentExecution.vue'
import DeliveryReview from './DeliveryReview.vue'
import ReviewExpectations from './ReviewExpectations.vue'
import TaskBreakdown from './TaskBreakdown.vue'
import IntakeAgent from './IntakeAgent.vue'
import TaskTools from './TaskTools.vue'

import { t } from './locale.js'
import ReviewedReference from './ReviewedReference.vue'
import MemorySuggestions from './MemorySuggestions.vue'
const ReviewDesk = defineAsyncComponent(() => import('./ReviewDesk.vue'))
const TaskHistory = defineAsyncComponent(() => import('./TaskHistory.vue'))
const ProjectScope = defineAsyncComponent(() => import('./ProjectScope.vue'))
const props = defineProps({ id: String, session: Object, query: Object })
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
const projectCode = computed(() => fileTask.value && projectWork(props.session))
const projectEditor = ref(null)
const sending = ref(false)
const intake = computed(() => pilot.value && props.session.elicitor)
const consulting = ref(false)
const intakeReference = ref('')
async function consult() {
  if (!intake.value || busy.value || !canEdit.value || phase.value !== 'Clarifying') return
  const meta = task.value.metadata
  consulting.value = true
  try {
    await act(async () => {
      try {
        const next = await api('tasks/' + encodeURIComponent(meta.name) + '/elicitation', {
          uid: meta.uid, revision: meta.resourceVersion, profile: intake.value.profile, confirm: true,
          answer: answer.value, referenceDigest: intakeReference.value || undefined,
        })
        if (!alive || task.value.metadata.uid !== meta.uid) return
        assign(next, true, true)
        answer.value = intakeReference.value = ''
      } catch (e) {
        if (e.status === 409 && alive) await refresh()
        throw e
      }
    })
  } finally { consulting.value = false }
  await nextTick()
  if (alive) focusSection(error.value ? 'task-error' : phase.value === 'Clarifying' ? 'reply' : 'task-brief')
}
const briefLabels = computed(() => t(fieldNames, {
  outcome: 'Resultado esperado', context: 'Contexto', constraints: 'Restrições', acceptance: 'Critérios de aceite',
}))
const agentTitle = id => id==='codex-document-author' ? t(display(id),'Autor de documentos') :
  id==='codex-patch-author' ? t(display(id),'Agente de código') : display(id)
const source = computed(() => task.value?.metadata.annotations?.['hybridteam.local/source'])
const sourceRevision = computed(() => task.value?.metadata.annotations?.['hybridteam.local/source-revision'])
const pinnedImport = computed(() => Boolean(fileTask.value && source.value &&
  !task.value.metadata.annotations?.['hybridteam.local/project-code'] && task.value.status?.plan?.origin?.kind !== 'project' &&
  task.value.metadata.annotations?.['hybridteam.local/connection'] && validSourceRevision(sourceRevision.value)))
const linkedIssues = computed(() => pinnedImport.value && intake.value?.relatedIssueTool === 'read-linked-issue')
const status = computed(() => task.value?.status || {}),
  phase = computed(() => (task.value ? taskPhase(task.value) : 'Processing'))
const mine = computed(() => task.value?.spec.requestedBy === props.session.owner),
  plan = computed(() => status.value.plan),
  run = computed(() => status.value.run)
const canEdit = computed(() => mine.value && !props.session.localCodexReview &&
  (!pilot.value || props.session.editTasks === true))
const queued = computed(() => projectWork(props.session) && phase.value === 'Queued')
const canWithdraw = computed(() => queued.value && canEdit.value && props.session.owner &&
  task.value.metadata.uid && task.value.metadata.resourceVersion && status.value.executionId &&
  !status.value.startedAt && !run.value)
const withdrawal = computed(() => {
  if (!projectWork(props.session) || phase.value !== 'Planned') return
  switch (status.value.queueWithdrawal?.reason) {
    case 'owner': return t('Removed from the queue. The plan is unchanged.', 'Tarefa retirada da fila. O plano foi mantido.')
    case 'restart': return t('A restart removed this task from the queue.', 'Uma reinicialização retirou esta tarefa da fila.')
    case 'authorization': return t('The task left the queue because its authorization could not be verified.',
      'A tarefa saiu da fila porque não foi possível verificar a autorização.')
  }
})
const canEvaluate = computed(() => mine.value && props.session.editTasks === true && run.value &&
  (pilot.value
    ? phase.value === 'Succeeded' && matchesAgentDestination(status.value) && validSourceRevision(task.value.deliveryReview?.digest) &&
      !task.value.deliveryReview.unavailable && status.value.executionId && run.value.executionId === status.value.executionId
    : ['Succeeded', 'Failed'].includes(phase.value)) &&
  !status.value.evaluation && !task.value.spec.evaluation)
const desk = computed(() => pilot.value && task.value?.deliveryReview &&
  (run.value?.codeChange || run.value?.document))
const missingDelivery = computed(() => pilot.value && plan.value?.kubernetes && phase.value === 'Failed' &&
  !run.value?.codeChange && !run.value?.document)
const reviewNotice = ref('')
const addingEvidence = ref(false)
const historyOpen = computed(() => props.query?.get('view') === 'history')
const toolsInHistory = computed(() => historyOpen.value && ['agent','run'].includes(props.query.get('step')))
const managedReview = ref()
function inspectEvidence(view, criterion, attachment) {
  window.location.hash = taskLink(task.value.metadata.name)
  managedReview.value?.inspect(view, criterion, attachment)
}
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
  plan.value?.adaptation?.memory === 'enabled' && canDraftFromRun(status.value)
)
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
const scopedDelivery = computed(() => fileTask.value && props.session.codexDelivery === true)
const scopeState = computed(() => projectCode.value && editable.value ? (projectEditor.value?.state || 'loading') : '')
const scopeBlocked = computed(() => unavailable.value || overLimit.value ||
  (choice.value === 'add' && !extraCheck.value.trim()) || (loadingReferences.value && !!referenceDigest.value))
function invalidCriteria(text) {
  if (!scopedDelivery.value) return /[\r\n]/.test(text)
  const lines = (text || '').trimEnd().split(/\r?\n/)
  return !lines.some(line => line.trim())
}
const overLimit = computed(() => fileTask.value
  ? (!scopedDelivery.value && Object.keys(fieldNames).some(k => proposedBrief.value[k]?.length > 1500)) ||
    invalidCriteria(proposedBrief.value.acceptance)
  : proposedBrief.value.acceptance?.length > 3000)
function buildPlan() {
  if (scopeBlocked.value || busy.value || (projectCode.value && !projectEditor.value?.digest)) return
  const fields = { brief: proposedBrief.value, requirements: requirements.value }
  if (projectCode.value) fields.projectCheck = projectEditor.value.digest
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
  (scopeState.value && scopeState.value !== 'ready') ||
  (memory.value && referenceDigest.value !== (task.value.spec.referenceDigest || '')) ||
  JSON.stringify(brief.value) !== JSON.stringify(briefFor(task.value)) ||
  JSON.stringify(requirements.value) !== JSON.stringify(inputsFor(task.value))))
function restorePlan() {
  brief.value = briefFor(task.value)
  requirements.value = inputsFor(task.value)
  referenceDigest.value = task.value.spec.referenceDigest || ''
  projectEditor.value?.reset()
  nextTick(() => focusSection('codex-scope'))
}
function restoreProposal(proposal) {
  brief.value = { ...proposal.brief }
  referenceDigest.value = proposal.referenceDigest || ''
  choice.value = ''
  projectEditor.value?.reset()
  if (referenceDigest.value && !selected.value) refreshReferences(true)
  nextTick(() => focusSection('task-brief'))
}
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
function assign(nextTask, force = false, mutation = false) {
  const previous = task.value
  // Write responses carry the resource alone. Keep the verified import until the next detail read.
  if (mutation && !nextTask.provenance && previous?.provenance && previous.metadata.uid === nextTask.metadata.uid &&
      previous.metadata.annotations?.['hybridteam.local/source-revision'] === nextTask.metadata.annotations?.['hybridteam.local/source-revision'] &&
      previous.metadata.annotations?.['hybridteam.local/source'] === nextTask.metadata.annotations?.['hybridteam.local/source'] &&
      previous.metadata.annotations?.['hybridteam.local/connection'] === nextTask.metadata.annotations?.['hybridteam.local/connection'])
    nextTask = { ...nextTask, provenance: previous.provenance }
  if (!nextTask.deliveryReview) addingEvidence.value = false
  if (previous && (previous.metadata.uid !== nextTask.metadata.uid || previous.status?.executionId !== nextTask.status?.executionId)) {
    verdict.value = comment.value = reviewNotice.value = ''
  } else if (previous?.deliveryReview?.digest && !nextTask.spec.evaluation && (verdict.value || comment.value) &&
      (previous.deliveryReview.digest !== nextTask.deliveryReview?.digest ||
       previous.deliveryReview.followups?.digest !== nextTask.deliveryReview?.followups?.digest)) {
    verdict.value = ''
    reviewNotice.value = t('The evidence changed. Check the updated delivery before choosing a verdict.','A entrega mudou. Confira as evidências atualizadas antes de decidir.')
  }
  const keepEdits = !force && !mutation && projectCode.value && editable.value &&
    previous?.metadata.uid === nextTask.metadata.uid && ['AwaitingConfirmation','Planned'].includes(nextTask.status?.phase)
  task.value = nextTask
  const key =
    nextTask.metadata.uid +
    ':' +
    (nextTask.status?.confirmedAt || '') +
    ':' +
    (nextTask.status?.answerCount || 0) +
    ':' +
    (nextTask.status?.suggestedRequirements?.source || Boolean(nextTask.status?.brief)) +
    ':' +
    (nextTask.status?.caseSuggestion?.id || '')
  if (keepEdits) formKey = key
  if (force || formKey !== key) {
    choice.value = ''
    extraCheck.value = nextTask.status?.caseSuggestion?.acceptance || ''
    if (nextTask.spec.brief || nextTask.status?.brief) brief.value = briefFor(nextTask)
    requirements.value = inputsFor(nextTask)
    referenceDigest.value = nextTask.spec.referenceDigest || ''
    formKey = key
    if (editable.value || (suggest.value && canEdit.value && phase.value === 'Clarifying')) refreshReferences()
  }
}
let latestRead = 0
async function refresh() {
  const read = ++latestRead
  const before = task.value
  const t = await api('tasks/' + encodeURIComponent(props.id))
  if (alive && read === latestRead && (!pilot.value || before === task.value))
    assign(t, queued.value && taskPhase(t) === 'Planned')
}
function schedulePoll() {
  clearTimeout(timer)
  if (alive) timer = setTimeout(poll, ['Processing', 'Queued', 'Running'].includes(phase.value) ? 1800 : 8000)
}
async function poll() {
  try {
    if (!busy.value && alive) await refresh()
  } catch (e) {
    if (alive) error.value = e.message
  }
  schedulePoll()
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
let refreshQueued = false
function reloadReview() {
  refreshQueued = true
  act(async () => {
    while (alive && refreshQueued) {
      refreshQueued = false
      await refresh()
    }
  })
}
function focusSection(id) {
  const section = document.getElementById(id)
  section?.focus()
  section?.scrollIntoView({ block: 'start' })
}
function evaluate() {
  if (!canEvaluate.value || addingEvidence.value || !verdict.value || !comment.value.trim() || task.value.deliveryReview?.unavailable) return
  const report = task.value.deliveryReview
  change('evaluate', { verdict: verdict.value, comment: comment.value, evidenceDigest: report?.digest,
    followupDigest: report?.followups?.digest || undefined })
}
async function cancelQueue() {
  if (!alive || busy.value || !canWithdraw.value) return
  const { uid, resourceVersion: revision } = task.value.metadata
  const { executionId } = status.value
  latestRead++
  await act(async () => {
    try {
      const next = await api('tasks/' + encodeURIComponent(props.id) + '/cancel-queue', { uid, revision, executionId })
      if (alive) assign(next, true, true)
    } catch (e) {
      if (!alive) return
      if (e.status === 409) {
        await refresh()
        throw new Error(phase.value === 'Running'
          ? t('Execution has already started. The task cannot be removed from the queue.',
            'A execução já começou. Não é mais possível retirar a tarefa da fila.')
          : t('The queue changed. Check the updated task.', 'A fila mudou. Confira a tarefa atualizada.'))
      }
      throw e
    }
  })
  await nextTick()
  if (alive) focusSection(error.value ? 'task-error' : withdrawal.value ? 'codex-withdrawn' : 'codex-scope')
}
async function change(action, fields = {}) {
  if (projectCode.value && action === 'run' && dirty.value) return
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
        pilot.value && (action === 'reply' || action === 'plan'), true
      )
      if (action === 'reply') answer.value = ''
      if (action === 'run' && queued.value) schedulePoll()
      if (fileTask.value && action === 'run' && props.session.codexRunEnabled === true)
        emit('codex-dispatched')
      if (action === 'evaluate') {
        comment.value = ''
        await refresh()
      }
    } catch (e) {
      if (e.status === 409) {
        await refresh()
        if (projectCode.value && ['plan','run'].includes(action)) await projectEditor.value?.load()
      }
      throw e
    } finally {
      sending.value = false
    }
  })
  if (pilot.value) {
    await nextTick()
    const targets = { reply: 'task-brief', plan: 'codex-scope', run: queued.value ? 'codex-queued' : 'codex-running', evaluate: 'owner-evaluation' }
    if (alive) focusSection(error.value ? 'task-error' : targets[action])
  }
}
</script>
<template>
  <a v-if="!desk" class="back" href="#/studio"><ArrowLeft :size="15" />{{ t('Task studio','Tarefas') }}</a>
  <p v-if="error" id="task-error" tabindex="-1" class="error" role="alert">{{ error }}</p>
  <p v-if="!task">{{ t('Opening task…','Abrindo tarefa…') }}</p>
  <ReviewDesk v-else-if="desk" :opinion="session.codexOpinion" :key="status.executionId" :task="task" :eligible="Boolean(canEvaluate)"
    :conversation="mine ? session.codexConversation : null"
    :followup="mine ? session.codexFollowup : null"
    :query="query" @refresh="reloadReview" @editing="addingEvidence=$event"
    :busy="busy" :error="error" :notice="reviewNotice" v-model:verdict="verdict" v-model:comment="comment" @evaluate="evaluate" />
  <template v-else
    ><header class="page-title detail-title">
      <span v-if="phase === 'Succeeded' && run && !status.evaluation" class="status review-pending">{{ t('Awaiting owner review','Aguardando avaliação') }}</span>
      <Status v-else :value="phase" />
      <h1>{{ taskTitle(task.spec.request) }}</h1>
      <p>
        {{ when(task.metadata.creationTimestamp) }} · {{ mine ? t('Your task','Sua tarefa') : task.spec.requestedBy }} ·
        <span v-if="session.localCodexReview">Local batch · Read only</span>
        <span v-else-if="pilot && plan?.kubernetes">Codex · Kubernetes</span>
        <span v-else-if="pilot">{{ t('Local Codex pilot','Projeto local') }}</span>
        <a v-else :href="session.rancher + '/tasks?task=' + encodeURIComponent(id)" target="_blank" rel="noopener"
          >Open in Rancher <ArrowUpRight :size="12" /></a
        >
      </p>
      <div class="trace-links">
        <a :href="historyOpen ? taskLink(id) : historyLink(task)">
          <History :size="17" aria-hidden="true" />{{ historyOpen ? t('Close history','Fechar histórico') : t('Task history','Histórico da tarefa') }}
        </a>
        <a v-if="sourceLink(task.provenance)" :href="sourceLink(task.provenance)" target="_blank" rel="noopener noreferrer">
          {{ t('Source','Origem') }} · {{ provider(task.provenance.source) }} <ArrowUpRight :size="16"/>
        </a>
      </div>
      <details v-if="source" class="import-context">
        <summary>{{ t('Task origin and revision','Origem da tarefa') }}</summary>
        <div class="source-revision">
        <span v-if="pilot && plan?.origin">{{ plan.origin.project }} · {{ plan.origin.kind }} {{ plan.origin.key }}</span>
        <a :href="'#/activity?item=' + encodeURIComponent(source)"
          :aria-label="t('Imported activity','Atividade importada')" aria-describedby="current-import">
          {{ t('Imported activity','Atividade importada') }} <span id="current-import">{{ t('(Current import)','(importação atual)') }}</span>
        </a>
        <strong>{{ t('Source revision used','Revisão utilizada') }}</strong>
        <code v-if="validSourceRevision(sourceRevision)">{{ sourceRevision }}</code>
        <span v-else>{{ t('Not recorded','Não registrada') }}</span>
        </div>
      </details>
      <button v-if="pilot && canEvaluate" type="button" class="btn assess" @click="focusSection('owner-evaluation')">
        Owner evaluation
      </button>
      </header>
    <TaskHistory v-if="historyOpen" :query="query" :task="task" :disabled="addingEvidence"
      :pinned-import="pinnedImport" @inspect="inspectEvidence">
      <template #tools><TaskTools v-if="!pilot" :task="task" /></template>
    </TaskHistory>
    <ReviewedReference v-if="pilot && plan?.memoryReference" :entry="plan.memoryReference"
      :sent="task.deliveryReview?.inputs?.some(item => item.field === 'memoryReference' && item.role === 'sent')"
      :planned="true" />
    <p v-if="withdrawal" id="codex-withdrawn" role="status" tabindex="-1" class="notice">
      {{ withdrawal }} {{ t('The owner must confirm the plan again to run it.', 'O titular precisa confirmar o plano novamente para executar.') }}
    </p>
    <CodexScope v-if="pilot && phase === 'Planned' && plan" :plan="plan" :direct="direct" :enabled="direct ? session.documentTasks : session.codexRunEnabled !== false"
      :allowed="canEdit" :busy="busy || unavailable || (loadingReferences && !!referenceDigest)" :dirty="dirty" :sending="sending"
      :scope-state="scopeState" :can-restore="Boolean(projectEditor?.saved)" :project-test="projectEditor?.saved ? projectEditor.proposal.test : ''"
      @inspect="focusSection('project-scope')" @restore="restorePlan"
      @run="change('run', { planDigest: $event })" />
    <div v-if="queued" id="codex-queued" tabindex="-1" class="notice queue-notice">
      <Hourglass :size="20" aria-hidden="true" />
      <div role="status">
        {{ queueMessage() }}
        <small v-if="status.queuedAt">
          {{ t('Queued at','Entrada na fila') }} · <time :datetime="status.queuedAt">{{ when(status.queuedAt) }}</time>
          <template v-if="session.projectWorkers > 0"> · {{ t('Concurrent run limit','Limite de execuções simultâneas') }} · {{ session.projectWorkers }}</template>
        </small>
      </div>
      <button v-if="canWithdraw" type="button" class="btn" :disabled="busy" @click="cancelQueue">
        {{ t('Remove from queue','Retirar da fila') }}
      </button>
    </div>
    <p v-if="pilot && phase === 'Running'" id="codex-running" role="status" tabindex="-1" class="notice">
      <template v-if="plan?.kubernetes">
        {{ t('Running on Kubernetes','Em execução no Kubernetes') }} · {{ plan.kubernetes.target }} / {{ plan.kubernetes.namespace }}
      </template>
      <template v-else>{{ t('The local operator is running the Codex plan.','O Codex está executando o plano confirmado.') }}</template>
    </p>
    <AgentExecution v-if="pilot && plan?.kubernetes && !historyOpen &&
      (phase==='Failed' || (phase==='Running' && run?.kubernetes?.jobs?.length))" :status="status" />
    <DeliveryReview v-if="task.deliveryReview && (!pilot || run) && !missingDelivery" ref="managedReview" :key="task.metadata.uid + ':' + status.executionId"
      :task="task" :editable="Boolean(canEvaluate && !pilot)" @refresh="reloadReview" @editing="addingEvidence = $event" />
    <div class="detail-grid">
      <div class="detail-main">
        <section v-if="missingDelivery" class="panel">
          <h2>{{ t('No delivery to review','Sem entrega para avaliar') }}</h2>
          <p v-if="originalChecksPassed(status)">
            {{ t('Review the assertions. If the issue persists, start a task with an example that reproduces it.',
              'Confira as asserções. Se o problema persistir, abra uma tarefa com um exemplo que o reproduza.') }}
          </p>
          <p v-else>{{ t('Check the execution records with the operator before authorizing another run.',
            'Confira os registros da execução com o operador antes de autorizar outra tentativa.') }}</p>
          <details v-if="status.executionId || status.message || run">
            <summary>{{ t('Execution evidence','Evidências da execução') }}</summary>
            <p v-if="status.executionId">{{ t('Execution ID','ID da execução') }} · <code>{{ status.executionId }}</code></p>
            <p v-if="status.message">{{ status.message }}</p>
            <pre v-if="run">{{ JSON.stringify(run, null, 2) }}</pre>
          </details>
        </section>
        <section v-else-if="phase === 'Failed' && status.effectStatus === 'unknown'" class="notice" role="status">
          <h2>Execution outcome unknown</h2>
          <p>{{ status.message || 'The destination may have received the work. Check before starting another task.' }}</p>
          <p>Execution ID · <code>{{ status.executionId }}</code></p>
        </section>
        <p v-else-if="status.message" class="notice" role="status">{{ status.message }}</p>
        <section v-if="run && !task.deliveryReview && !missingDelivery && !(plan?.kubernetes && phase==='Running')" class="panel result-panel">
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
            <h2>{{ t('Conversation','Conversa') }}</h2>
            <MessageSquare :size="20" />
          </div>
          <IntakeAgent v-if="status.elicitor || intake" :info="status.elicitor || intake"
            :turns="status.elicitationTurns" :preview="!status.elicitor" :pinned-import="pinnedImport" />
          <div class="messages">
            <div
              v-for="(m, i) in status.dialogue || [{ role: 'user', text: task.spec.request }]"
              :key="i"
              class="message"
              :class="m.role"
            >
              <span>{{ m.role === 'assistant' ? (pilot && i===1 ? t('Opening question','Pergunta inicial') : t('Task elicitor','Agente de elicitação')) : mine ? t('You','Você') : t('Task owner','Solicitante') }}</span>
              <p>{{ m.text }}</p>
            </div>
          </div>
          <template v-if="suggest && phase === 'Clarifying' && canEdit">
            <MemorySuggestions v-if="searched === lookup" :retrieval="retrieval" :matches="matches" :references="references" />
            <p v-if="referenceError" class="meta" role="status">{{ t('Project memory is unavailable. You can still reply.','A memória do projeto está indisponível. Você pode responder mesmo assim.') }}</p>
          </template>
          <form
            v-if="phase === 'Clarifying' && canEdit"
            @submit.prevent="change('reply', { answer })"
            class="reply"
          >
            <p v-if="pilot && status.question?.text && status.question.text !== status.dialogue?.at(-1)?.text">
              {{ status.question.text }}
            </p>
            <label for="reply">{{ t('Your reply','Sua resposta') }}</label
            ><textarea
              id="reply"
              v-model="answer"
              :disabled="consulting"
              rows="3"
              :maxlength="scopedDelivery ? undefined : fileTask ? 1500 : direct ? 3000 : 5000"
              required
              :placeholder="t('Add the missing details…','Complete o pedido…')"
            ></textarea>
            <template v-if="intake">
              <label v-if="memory && references.length" class="intake-source">
                {{ t('Share a reviewed reference for this turn','Compartilhar uma referência revisada neste turno') }}
                <select v-model="intakeReference" :disabled="busy || loadingReferences">
                  <option value="">{{ t('No reference','Sem referência') }}</option>
                  <option v-for="ref in references" :key="ref.digest" :value="ref.digest">{{ ref.title }} · R{{ ref.revision }}</option>
                </select>
              </label>
              <div class="consult-note" role="status">
                <b>{{ consulting ? t('Preparing your brief…','Preparando a definição…') :
                  t('One Codex call','Uma chamada ao Codex') }} · {{ intake.model }} · {{ intake.effort }}</b>
                <span>{{ t('Send this conversation, your reply and any reference selected above. The agent can ask a question or propose a brief. Execution remains separate.',
                  'Envia esta conversa, sua resposta e a referência selecionada. O agente pode fazer uma pergunta ou propor a definição da tarefa. A execução continua separada.') }}</span>
                <span v-if="linkedIssues" id="linked-issue-scope">
                  <ShieldCheck :size="17" aria-hidden="true" />
                  {{ t('If you mention an issue like #42 in your request or a reply, Studio may share its title with the elicitor if already synced through this connection. This local lookup never contacts or changes GitHub.',
                    'Se você citar uma issue como #42 no pedido ou em uma resposta, o Studio poderá enviar ao agente o título já sincronizado nesta conexão. A leitura é local, sem consultar nem alterar o GitHub.') }}
                </span>
              </div>
              <div class="intake-actions">
                <button type="button" class="btn primary" :aria-describedby="linkedIssues ? 'linked-issue-scope' : undefined"
                  :disabled="busy || (!!intakeReference && !references.some(r => r.digest === intakeReference))" @click="consult">
                  <MessageSquare :size="16" />{{ t('Consult the elicitor','Consultar agente') }}
                </button>
                <button type="submit" class="text-btn" :disabled="busy || !answer.trim()">{{ t('Continue manually','Continuar manualmente') }}</button>
              </div>
            </template>
            <button v-else class="btn primary" :disabled="busy || !answer.trim()">
              {{ t('Send reply','Enviar resposta') }} <Send :size="15" />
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
          <h2>{{ t('Task brief','Definição da tarefa') }}</h2>
          <p v-if="status.elicitor?.result === 'draft' && !task.spec.brief" class="meta">
            {{ t('Proposed by the elicitor. Edit the fields and check the evidence before confirming.',
              'Proposta do agente de elicitação. Edite os campos e confira as evidências previstas antes de confirmar.') }}
          </p>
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
            <p v-if="scopedDelivery" id="brief-guidance" class="meta">{{ t('One criterion per line. The plan shows which checks run automatically.','Use um critério por linha. O plano mostra quais têm verificação automática.') }}</p>
            <p v-else-if="fileTask" id="brief-guidance" class="meta">{{ t('Use one acceptance criterion on a single line. Each field allows up to 1,500 characters.','Este perfil verifica um único critério de aceite, em uma linha. Cada campo comporta até 1.500 caracteres.') }}</p>
            <label v-for="(title, k) in briefLabels" :key="k">
              {{ title }}<small v-if="k === 'acceptance' && status.acceptanceProposal && !task.spec.brief">{{ t('Suggested by the elicitor. Edit or keep this check when you confirm.', 'Sugestão do agente. Você pode ajustar o critério antes de confirmar.') }}</small>
              <textarea v-if="fileTask && k === 'acceptance'" v-model="brief[k]" rows="5" :maxlength="scopedDelivery ? undefined : 1500" @keydown.enter="!scopedDelivery && $event.preventDefault()"
                :aria-describedby="overLimit ? 'criterion-error' : 'brief-guidance'" :aria-invalid="overLimit" required></textarea>
              <textarea v-else v-model="brief[k]" :rows="k==='acceptance' ? 5 : 3" :maxlength="scopedDelivery ? undefined : fileTask ? 1500 : 3000" required></textarea>
            </label>
            <label v-if="!pilot && status.executorChoices">Delivery mode
              <select :value="requirements.source === 'brief' ? 'brief' : 'report'" @change="setMode($event.target.value)">
                <option value="brief">Engineering deliverable from the brief and materials</option>
                <option value="report">Extract the outcome of a CI report</option>
              </select>
            </label>
            <template v-if="pilot">
              <p v-if="overLimit && scopedDelivery" id="criterion-error" class="error" role="alert">{{ t('Describe what would show that this task is complete.', 'Descreva o que demonstraria a conclusão da tarefa.') }}</p>
              <p v-else-if="overLimit" id="criterion-error" class="error" role="alert">{{ t('Keep each field within 1,500 characters and the criterion on one line.','Use até 1.500 caracteres por campo e mantenha o critério em uma linha.') }}</p>
              <label v-if="direct">{{ t('Supporting material (optional)','Material de referência (opcional)') }}
                <textarea v-model="requirements.materials" maxlength="12000" rows="4" :placeholder="t('Supply facts, observations or a draft to work from.','Inclua fatos, observações ou um texto de referência.')"></textarea>
              </label>
              <p v-else-if="!projectCode" class="meta">{{ t('The local operator selected the file, skills and executor profile.','O arquivo, as habilidades e o executor foram definidos no escopo desta atividade.') }}</p>
              <template v-if="memory">
                <template v-if="suggest && !browsing && !loadingReferences && !referenceError">
                  <p v-if="searched !== lookup" class="meta" role="status">{{ t('The outcome changed. Refresh references to check the new text. Your selection stays the same.','O resultado esperado mudou. Atualize as referências para buscar pelo novo texto.') }}</p>
                  <MemorySuggestions v-else-if="matches.length" :retrieval="retrieval" :matches="matches" :references="references"
                    :selected="referenceDigest" :busy="busy" selectable @choose="referenceDigest = $event" />
                  <p v-else class="meta">{{ t('No close match for this outcome. Browse the reviewed references or continue without one.','Nenhuma referência próxima. Consulte a biblioteca ou continue sem selecionar uma.') }}</p>
                </template>
                <label>{{ t('Reviewed reference (optional)','Referência revisada (opcional)') }}
                  <select v-model="referenceDigest" :disabled="busy || loadingReferences">
                    <option value="">{{ t('No reference','Sem referência') }}</option>
                    <option v-if="unavailable" :value="referenceDigest" disabled>{{ t('Previous choice unavailable','Referência anterior indisponível') }}</option>
                    <option v-for="ref in references" :key="ref.digest" :value="ref.digest">{{ ref.kind }} · {{ ref.title }} · R{{ ref.revision }}</option>
                  </select>
                </label>
                <p v-if="referenceError" class="error" role="alert">{{ referenceError }}</p>
                <p v-if="loadingReferences" class="meta">{{ t('Checking project memory…','Buscando na memória do projeto…') }}</p>
                <p v-else-if="unavailable" role="alert" class="error">{{ t('Choose a current revision or No reference and rebuild the plan.','Selecione uma revisão atual ou remova a referência e atualize o plano.') }}</p>
                <p v-else-if="browsing && !references.length && !referenceError" class="meta">{{ t('No approved revisions are available. You can continue without one.','Nenhuma revisão aprovada. Você pode continuar sem referência.') }}</p>
                <ReviewedReference v-if="selected" :entry="selected" />
                <div class="actions">
                  <button type="button" class="text-btn" :disabled="busy || loadingReferences" @click="refreshReferences()">{{ t('Refresh references','Atualizar referências') }}</button>
                  <button v-if="suggest && !browsing" type="button" class="text-btn" :disabled="busy || loadingReferences"
                    @click="refreshReferences(true)">{{ t('Browse all references','Ver todas as referências') }}</button>
                </div>
              </template>
              <ProjectScope v-if="projectCode && ['AwaitingConfirmation','Planned'].includes(phase)" ref="projectEditor"
                :key="task.metadata.uid" :task="task" :brief="proposedBrief" :reference="referenceDigest" :reference-title="selected?.title"
                :project="session.codexScope.project" :busy="busy" :blocked="scopeBlocked"
                @refresh="reloadReview" @restore="restoreProposal" />
            </template>
            <template v-else-if="requirements.source === 'brief'">
              <label>{{ t('Supporting material (optional)','Material de referência (opcional)') }}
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
            <button class="btn primary" :disabled="busy || scopeBlocked || (projectCode && !projectEditor?.digest)">
              {{ plan ? t('Rebuild configuration','Atualizar plano') : t('Confirm brief & plan','Confirmar pedido e planejar') }}<ArrowRight :size="16" />
            </button>
          </form>
          <dl v-else class="brief-read">
            <div v-for="(title, k) in briefLabels" :key="k">
              <dt>{{ title }}</dt>
              <dd>{{ (task.spec.brief || status.brief)[k] }}</dd>
            </div>
          </dl>
        </section>
        <CaseDraft v-if="canDraft" :managed="!pilot" :key="task.metadata.uid + ':' + task.metadata.resourceVersion" :task="task" />
      </div>
      <aside class="detail-side">
        <TaskBreakdown v-if="!pilot" :task="task" />
        <TaskTools v-if="!pilot && !toolsInHistory" :task="task" />
        <ReviewExpectations v-if="!run && (session.reviewPreview || task.reviewPreview || task.deliveryReview?.type)"
          :task="task" :brief="proposedBrief" :live="!!session.reviewPreview && editable"
          :report="['project','supplied'].includes(requirements.source)" />
        <section class="panel config">
          <div class="section-header">
            <h2>{{ t('Agent configuration','Configuração do agente') }}</h2>
            <Layers3 :size="20" />
          </div>
          <template v-if="plan"
            ><a v-if="plan.agent" class="agent-title" :href="catalogLink(plan.agent)"
              >{{ agentTitle(plan.agent) }} <ArrowUpRight :size="16"
            /></a>
            <p v-if="!pilot">{{ plan.summary }}</p>
            <CaseAdaptation v-if="plan.adaptation && !pilot" :plan="plan" />
            <p v-if="plan.composition">
              Candidate configuration · {{ plan.composition.costReason }}
            </p>
            <ul v-if="plan.gaps?.length" class="notice">
              <li v-for="g in plan.gaps" :key="g">{{ g }}</li>
            </ul>
            <div v-for="c in plan.components" :key="c.name" class="component-line">
              <small>{{ t(c.category, ({Model:'Modelo',Runtime:'Ambiente',Harness:'Executor',Tool:'Ferramenta',Skill:'Habilidade'})[c.category] || c.category) }} · {{ c.version }}</small
              ><a :href="catalogLink(c.name)">{{ c.displayName || c.name }} <ArrowUpRight :size="13" /></a>
              <p>{{ c.reason }}</p>
              <details v-if="removals.has(c.name)">
                <summary>What if we remove this component?</summary>
                <p v-for="reason in removals.get(c.name).reasons" :key="reason">{{ reason }}</p>
              </details>
              <details>
                <summary>{{ t('Planned revision','Revisão planejada') }}</summary>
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
              {{ agentTitle(requirements.preferredAgent) }} <ArrowUpRight :size="16" />
            </a>
            <p v-if="direct">{{ t('The author works with the brief, supplied material and any reviewed reference you select. This task cannot write to a repository.','O autor recebe o pedido, os materiais e as referências selecionadas. O acesso ao repositório fica desativado.') }}</p>
            <p v-else-if="projectCode">{{ t('Select the files in the brief. Review the proposed checks before authorizing the code agent.',
              'Selecione os arquivos na definição da tarefa. Confira os testes propostos antes de autorizar o agente de código.') }}</p>
            <p v-else>{{ t('Confirm the brief to inspect the source file, test and component versions for this local profile.','Confirme o pedido para conferir o arquivo, o teste e as versões dos componentes.') }}</p>
            <dl class="brief-read">
              <div v-if="requirements.requiredSkills?.length"><dt>Skills</dt><dd>{{ requirements.requiredSkills.map(display).join(', ') }}</dd></div>
              <div v-if="direct && requirements.materials"><dt>{{ t('Supporting material','Material de referência') }} </dt><dd>{{ requirements.materials }}</dd></div>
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
.queue-notice { display:flex; align-items:center; flex-wrap:wrap; gap:12px; color:var(--info); background:var(--info-soft) }
.queue-notice > div { flex:1 1 17rem }
.queue-notice small { display:block; margin-top:4px; font-size:.82rem }
.queue-notice .btn { min-height:44px }
@media (max-width:540px) {
  .queue-notice > svg { display:none }
  .queue-notice .btn { width:100% }
}
.review-pending { color: var(--accent); background: var(--accent-soft) }
.trace-links, .trace-links a { display:flex; align-items:center; gap:9px; flex-wrap:wrap }
.trace-links a { font-size:.92rem; font-weight:630; min-height:40px; padding-right:12px }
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

<style scoped>
.consult-note,.intake-source{display:grid;gap:6px;color:var(--muted);font-size:.93rem;line-height:1.46;grid-column:1/-1}
.consult-note b {font-weight:630;color:var(--ink)}
#linked-issue-scope {display:flex;align-items:start;gap:8px;border-top:1px solid var(--line);padding-top:9px;margin-top:3px}
#linked-issue-scope svg {margin-top:3px;color:var(--accent)}
.intake-actions{display:flex;align-items:center;gap:16px;flex-wrap:wrap;grid-column:1/-1}
.intake-source select{max-width:100%;min-width:0}
</style>
