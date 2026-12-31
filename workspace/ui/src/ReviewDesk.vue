<script setup>
import { ref, computed, defineAsyncComponent, nextTick, watch } from 'vue'
import {
  ArrowLeft, ArrowUpRight, ArrowRight, Check, ChevronLeft, ChevronRight, CircleAlert, CircleCheck,
  FileText, ClipboardCheck, Clock3, CodeXml, Command, Boxes, Cpu, FileCode2, FileSearch, Fingerprint, GitBranch,
  Layers3, Maximize2, Minimize2, PackageCheck, ScrollText, ShieldCheck, TestTube2, X, XCircle, Wrench, BookOpen,
  History, ExternalLink, Workflow, MessagesSquare
} from 'lucide-vue-next'
import { t } from './locale.js'
import { fieldValue } from './CatalogFields.js'
import { api, when, catalogLink, componentLabel, matchesAgentDestination, taskLink, taskTitle, validSourceRevision } from './shared.js'
import { historyLink, provider, sourceFileLink, sourceLink } from './traceLinks.js'
import { workType, evidenceType } from './taskTypes.js'
import DeliveryFlow from './DeliveryFlow.vue'
import CaptureExpiry from './CaptureExpiry.vue'
import IntakeAgent from './IntakeAgent.vue'
import AgentExecution from './AgentExecution.vue'
import ReviewText from './ReviewText.vue'
import CriterionEvidence from './CriterionEvidence.vue'
import AdditionalChecks from './AdditionalChecks.vue'
import { byPriority, comparisons, inFlight, testState, verifiedDecision } from './followupState.js'
import './review-desk.css'

const ProjectBundle = defineAsyncComponent(() => import('./ProjectBundle.vue'))
const ProjectRecheck = defineAsyncComponent(() => import('./ProjectRecheck.vue'))
const SecondOpinion = defineAsyncComponent(() => import('./SecondOpinion.vue'))
const DeliveryConversation = defineAsyncComponent(() => import('./DeliveryConversation.vue'))
const FollowupDesk = defineAsyncComponent(() => import('./FollowupDesk.vue'))
const TaskHistory = defineAsyncComponent(() => import('./TaskHistory.vue'))
const props = defineProps({ task: Object, opinion: Object, conversation: Object, followup: Object, eligible: Boolean, busy: Boolean, error: String, notice: String, query: Object })
const emit = defineEmits(['evaluate', 'editing', 'refresh'])
const verdict = defineModel('verdict', { type: String, required: true })
const comment = defineModel('comment', { type: String, required: true })
const report = computed(() => props.task.deliveryReview)
const status = computed(() => props.task.status)
const run = computed(() => status.value.run)
const plan = computed(() => status.value.plan || {})
const components = computed(() => plan.value.components || [])
const model = computed(() => components.value.find(c => c.category === 'Model'))
const harness = computed(() => components.value.find(c => c.category === 'Harness'))
const spec = computed(() => props.task.spec)
const brief = computed(() => spec.value.brief || status.value.brief || {})
const reviewTitle = computed(() => {
  const text = taskTitle(spec.value.request)
  if (!plan.value.projectCheck || !Intl.Segmenter) return text
  const sentences = new Intl.Segmenter(undefined, { granularity: 'sentence' }).segment(text)
  return sentences.containing(0)?.segment.trim() || text
})
const type = computed(() => workType(props.task))
const code = computed(() => run.value.codeChange)
const document = computed(() => run.value.document)
const summary = computed(() => document.value?.summary || run.value.result?.split('```')[0].trim())
const diff = computed(() => run.value.result?.match(/```diff\r?\n([\s\S]*)```\s*$/)?.[1] || '')
const fileIndex = ref(0)
const file = computed(() => code.value?.changedFiles?.[fileIndex.value])
const changes = computed(() => diff.value.split(/(?=^--- a\/[^\n]+\n\+\+\+ b\/[^\n]+\n@@ )/m)[fileIndex.value] || '')
const counts = computed(() => {
  const rows = changes.value.split('\n').slice(2)
  return { added: rows.filter(s => s.startsWith('+')).length, removed: rows.filter(s => s.startsWith('-')).length }
})
const matched = computed(() => matchesAgentDestination(status.value) && validSourceRevision(report.value.digest) && !report.value.unavailable &&
  !!status.value.executionId && run.value.executionId === status.value.executionId)
const check = name => (run.value.checks || []).find(c => c.label === name)
const module = computed(() => plan.value.check?.module)
const original = computed(() => check('Original · ' + module.value))
const candidate = computed(() => check('Candidate · ' + module.value))
const compared = computed(() => matched.value && !!module.value && original.value?.passed === true &&
  original.value.observed === 'Assertion failed' && typeof candidate.value?.passed === 'boolean')
const preserved = computed(() => matched.value && ['Confirmed inputs','Document format','Saved proposal'].every(k => check(k)?.passed === true))
const source = computed(() => props.task.metadata.annotations?.['hybridteam.local/source'])
const originVersion = computed(() => props.task.metadata.annotations?.['hybridteam.local/source-revision'])
const evaluated = computed(() => status.value.evaluation)
const staleReview = computed(() => evaluated.value && (!matched.value || !verifiedDecision(report.value, evaluated.value)))
const records = computed(() => report.value.followups)
const request = ref(null)
const drafts = new Map()
const inProgress = computed(() => records.value?.items.some(inFlight))
const awaitingResponse = ref(false)
const decision = ref(null)
const viewer = ref(null)
const focusPage = ref(null)
const expanded = ref(false)
const discussing = ref(false)
const visited = ref(false)
const chatButton = ref()
const guideAvailable = computed(() => !!props.conversation && matched.value && status.value.phase === 'Succeeded'
  && (!!document.value || (!!code.value && props.conversation.scope === (plan.value.projectPolicy || plan.value.scopeSha256))))
const canTest = computed(() => !!props.followup && props.eligible && guideAvailable.value)
let returnToDecision = false
function openTest(target) {
  if (editing.value || props.busy) return
  returnToDecision = decision.value?.open
  decision.value?.close()
  if (target.id && drafts.get(target.turn)?.pendingId === target.id) drafts.delete(target.turn)
  request.value = target.id ? target : { ...target, ...drafts.get(target.turn) }
}
function closeTest() {
  request.value = null
  if (returnToDecision && props.eligible) nextTick(() => decision.value?.showModal())
}
// Keep the original IDs and sequence. Open the strongest unresolved observation first.
const issues = computed(() => {
  if (!matched.value) return []
  const rows = new Map((run.value.delivery?.evidence || []).map(row => [row.criterion, row]))
  return report.value.criteria.flatMap((c, index) => {
    const row = rows.get(c.id)
    if (['text-differs','unexpected-lab'].includes(c.signal?.kind))
      return [{ index, priority: 0, label: t('Conflicting evidence','Evidências divergentes') }]
    if (row?.candidatePassed === false)
      return [{ index, priority: 1, label: t('Test failed','Teste falhou') }]
    const extra = byPriority(comparisons(report.value,c.id))[0]
    if (extra && testState(extra).tone !== 'pass')
      return [{ index, priority: 1, label: testState(extra).text }]
    if (!extra && row && row.candidatePassed === null)
      return [{ index, priority: 2, label: t('Human check','Verificação humana') }]
    return []
  }).sort((a,b) => a.priority - b.priority)
})
const current = ref(issues.value[0]?.index || 0)
const pending = computed(() => issues.value.find(i => i.index !== current.value) || issues.value[0])
const selected = computed(() => report.value.criteria[current.value])
const additional = computed(() => byPriority(comparisons(report.value, selected.value?.id)))
const evidence = ref()
const delivery = computed(() => matched.value && plan.value.deliveryProtocol === 'studio-delivery-v1' && run.value.delivery)
const explanation = computed(() => delivery.value?.evidence?.find(e => e.criterion === selected.value?.id))
const diagram = computed(() => delivery.value?.diagram?.criterion === selected.value?.id ? delivery.value.diagram : null)
const checked = computed(() => compared.value && (delivery.value ?
  typeof explanation.value?.candidatePassed === 'boolean' && typeof explanation.value?.originalPassed === 'boolean'
  : report.value.criteria.length === 1))
const beforePass = computed(() => explanation.value?.originalPassed === true)
const afterPass = computed(() => explanation.value?.candidatePassed ?? candidate.value?.passed)
const expired = computed(() => report.value.items?.find(i => i.expired))
const attachment = kind => matched.value && report.value.items?.find(i => i.criterion === selected.value?.id && i.content.kind === kind)
const editing = ref(false)
const sourceUrl = computed(() => sourceLink(props.task.provenance))
const verification = ref(null)
watch(() => status.value.executionId, () => { verification.value = null })
async function inspectTest(event) {
  if (!event.target.open || verification.value?.test || verification.value?.loading) return
  const { executionId } = status.value
  verification.value = { loading: true }
  try {
    const item = await api('tasks/' + encodeURIComponent(props.task.metadata.name) + '/verification')
    if (executionId !== status.value.executionId) return
    if (!matched.value || item.execution !== executionId || item.digest !== plan.value.projectCheck ||
        !item.test?.trim()) throw Error()
    verification.value = item
  } catch {
    if (executionId === status.value.executionId) verification.value = { failed: true }
  }
}
const fileUrl = computed(() => {
  const input = report.value.inputs?.find(row => row.sourceFile?.path === file.value)
  return input ? sourceFileLink(props.task, input) : ''
})
const expected = computed(() => selected.value?.expected || report.value.expected || [code.value ? 'patch' : 'document'])
const sections = computed(() => [
  ['review', t('Result','Resultado'), PackageCheck],
  ['history', t('History','Histórico'), History],
  ['agent', t('Agent','Agente'), Boxes],
  ['request', t('Request','Pedido'), ScrollText],
  ['audit', t('Technical details','Detalhes técnicos'), Fingerprint],
])
const page = ref('review')
watch(page, () => { discussing.value = false })
watch([() => report.value.digest, guideAvailable], () => {
  discussing.value = false
  visited.value = false
  request.value = null
  drafts.clear()
  awaitingResponse.value = false
})
function focusCriterion(id) {
  const index = report.value.criteria.findIndex(c => c.id === id)
  if (index >= 0 && index !== current.value) changedCriterion(index)
}
function toggleConversation() {
  expanded.value = false
  discussing.value = !discussing.value
  visited.value = true
  if (!discussing.value) nextTick(() => chatButton.value?.focus())
}
async function followCitation(source) {
  const narrow = getComputedStyle(chatButton.value).getPropertyValue('--single-pane').trim() === '1'
  if (narrow || source.kind === 'attachment') discussing.value = false
  focusCriterion(source.criterion)
  if (source.kind === 'patch') {
    const path = code.value?.changedFiles?.indexOf(source.title)
    if (path >= 0) fileIndex.value = path
  }
  await nextTick()
  if (source.kind === 'summary') {
    hero.value?.focus()
    return
  }
  if (source.kind === 'attachment') return evidence.value?.open(source.id)
  const view = source.kind === 'test' ? 'test' : source.kind === 'diagram' ? 'diagram'
    : source.kind === 'document' && source.criterion && passage.value ? 'passage' : 'work'
  selectItem(view)
  await nextTick()
  if (viewer.value) viewer.value.scrollTop = 0
  viewer.value?.scrollIntoView({ block: 'nearest' })
}
const hero = ref()
const tracing = computed(() => props.query?.get('view') === 'history')
watch(tracing, active => {
  if (active) page.value = 'history'
  else if (page.value === 'history') page.value = 'review'
}, { immediate: true })
function navigate(id, stage) {
  if (editing.value) return
  expanded.value = false
  page.value = id
  if (id === 'history') window.location.hash = historyLink(props.task, stage, selected.value?.id)
  else if (tracing.value) window.location.hash = taskLink(props.task.metadata.name)
}
async function inspect(view, criterion, attachment) {
  if (view === 'followup') {
    const row = records.value?.items.find(r => r.id === attachment)
    if (row) openTest(row)
    return
  }
  navigate('review')
  const index = report.value.criteria.findIndex(c => c.id === criterion)
  if (index >= 0) changedCriterion(index)
  await nextTick()
  if (attachment) return evidence.value?.open(attachment)
  selectItem(view === 'diagram' && diagram.value ? 'diagram' : view === 'checks' && code.value ? 'test' : view === 'passage' && passage.value ? 'passage' : 'work')
  viewer.value?.scrollIntoView({ block: 'nearest' })
}
function editAttachment(active) {
  editing.value = active
  emit('editing', active)
}
const passage = computed(() => matched.value && selected.value?.passage)
function initialView() {
  return diagram.value ? 'diagram' : passage.value ? 'passage' : code.value && compared.value ? 'test' : 'work'
}
const item = ref(initialView())
const fullCriterion = ref(false)
const items = computed(() => code.value
  ? [...(diagram.value ? [['diagram', t('Decision flow','Diagrama'), Workflow]] : []),
    ['test', t('Tests','Testes'), TestTube2], ['work', t('View code','Ver código'), FileCode2]]
  : [...(passage.value ? [['passage', t('Passage','Trecho') + ' · ' + selected.value.id, FileSearch]] : []),
    ['work', t('Document','Documento'), FileText], ['materials', t('Materials','Materiais'), Layers3]])
const blocked = computed(() => !matched.value || props.busy || editing.value || !props.eligible || inProgress.value || awaitingResponse.value)
const states = computed(() => ({
  accepted: t('Accepted', 'Aceita'), 'needs-work': t('Changes requested','Ajustes solicitados'),
}))
const labels = computed(() => ({
  outcome: t('Expected outcome','Resultado esperado'), context: t('Context','Contexto'),
  constraints: t('Constraints','Restrições'), acceptance: t('Acceptance criteria','Critérios de aceite'),
}))
const typeNames = computed(() => ({
  Skill: t('Skill','Habilidade'), Model: t('Model','Modelo'), Runtime: t('Runtime','Ambiente'),
  Tool: t('Tool','Ferramenta'), Knowledge: t('Knowledge','Conhecimento'), Harness: t('Harness','Interface de execução'),
}))
const partIcon = { Skill: BookOpen, Model: Cpu, Runtime: Layers3, Tool: Wrench, Knowledge: FileSearch, Harness: Command }
const selectedAdvice = computed(() => (report.value.proposals || []).flatMap(p => p.kind === 'plan' ? p.rows : [])
  .filter(row => row[0] === selected.value?.id).map(row => row[2]))
const available = computed(() => ({
  patch: !!code.value && !!changes.value, document: Boolean(document.value?.artifact),
  test: checked.value, flow: Boolean(diagram.value),
}))
function changedCriterion(index) {
  fullCriterion.value = false
  current.value = index
  item.value = initialView()
  nextTick(() => {
    if (focusPage.value) focusPage.value.scrollTop = 0
    if (viewer.value) viewer.value.scrollTop = 0
    const rail = focusPage.value?.closest('.criterion-box')?.querySelector('.criterion-track')
    const active = rail?.querySelector('[aria-current]')
    if (active) rail.scrollLeft += active.getBoundingClientRect().left - rail.getBoundingClientRect().left - rail.clientWidth / 2 + active.clientWidth / 2
  })
}
function selectItem(id) {
  item.value = id
  nextTick(() => viewer.value?.focus())
}
function openDecision() {
  if (!blocked.value) decision.value?.showModal()
}
function close() {
  if (!props.busy) decision.value?.close()
}
watch(evaluated, evaluation => { if (evaluation) decision.value?.close() })
watch(() => props.query?.get('criterion'), id => {
  if (!tracing.value || !id) return
  const index = report.value.criteria.findIndex(c => c.id === id)
  if (index >= 0 && index !== current.value) changedCriterion(index)
}, { immediate: true })
watch(() => report.value.digest, () => {
  if (!selected.value) current.value = 0
  item.value = initialView()
})
function sent(skill) {
  return report.value.inputs?.some(i => i.entry === skill.name && i.role === 'sent')
}
</script>

<template>
  <section class="review-desk" @keydown.esc="expanded = false">
    <header class="desk-tools">
      <a class="desk-back" href="#/studio"><ArrowLeft :size="18" />{{ t('Task studio','Tarefas') }}</a>
      <span class="desk-divider">/</span>
      <span class="desk-type"><component :is="type.icon" :size="17"/>{{ type.label }}</span>
      <a v-if="sourceUrl" class="origin-badge" :href="sourceUrl" target="_blank" rel="noopener noreferrer"
        :title="task.provenance.source.title">{{ task.provenance.binding === 'project' ? t('Project revision','Revisão do projeto') : t('Source','Origem') }} · {{ provider(task.provenance.source) }}
        <ExternalLink :size="15" aria-hidden="true"/></a>
      <a v-if="plan.kubernetes" class="origin-badge" :href="historyLink(task,'run',selected?.id)">
        <History :size="16" aria-hidden="true"/>Kubernetes · {{ t('View execution','Ver execução') }}
      </a>
      <div class="desk-actions">
        <span v-if="staleReview" class="desk-state"><CircleAlert :size="16" />{{ t('Unverified review','Parecer sem vínculo') }}</span>
        <span v-else-if="evaluated" class="desk-state done"><CircleCheck :size="16" />{{ states[evaluated.verdict] }}</span>
        <span v-else-if="matched && status.phase === 'Succeeded'" class="desk-state"><Clock3 :size="16" />{{ t('Awaiting owner review','Aguardando avaliação') }}</span>
        <span v-else class="desk-state"><CircleAlert :size="16" />{{ status.phase==='Failed' ? t('Execution failed','Execução falhou') : t('Review unavailable','Avaliação indisponível') }}</span>
        <button v-if="eligible" type="button" class="btn primary" :disabled="blocked" @click="openDecision">
          <ClipboardCheck :size="18" />{{ t('Review delivery','Avaliar entrega') }}
        </button>
      </div>
    </header>
    <h1 :title="spec.request">{{ reviewTitle }}</h1>
    <nav class="desk-tabs" :aria-label="t('Task views','Seções da tarefa')">
      <button v-for="[id,title,icon] in sections" :key="id" type="button" :aria-pressed="page === id"
        @click="navigate(id)"><component :is="icon" :size="17" />{{ title }}</button>
      <button v-if="guideAvailable && page === 'review'" type="button" class="discuss-delivery" ref="chatButton"
        :disabled="editing" :aria-expanded="discussing" :aria-controls="visited ? 'delivery-conversation' : undefined"
        @click="toggleConversation">
        <MessagesSquare :size="18" aria-hidden="true" />{{ t('Discuss delivery','Conversar sobre a entrega') }}
      </button>
    </nav>
    <CaptureExpiry v-if="expired && page!=='history'" :item="expired" />
    <p v-else-if="!matched && !expired" class="error" role="alert">{{ t('The delivery cannot be verified. Refresh before deciding.','Não foi possível verificar a entrega. Atualize a tarefa antes de decidir.') }}</p>
    <p v-else-if="staleReview" class="error" role="alert">{{ t('The saved assessment cannot be linked to the current evidence.', 'O parecer salvo não foi vinculado às evidências atuais.') }}</p>
    <p v-if="evaluated && !staleReview" id="owner-evaluation" tabindex="-1" class="desk-evaluation"><b>{{ states[evaluated.verdict] }}</b> · <span>{{ evaluated.comment }}</span> · {{ when(evaluated.at) }}</p>

    <TaskHistory v-if="page==='history'" :task="task" :query="query" @inspect="inspect"
      :pinned-import="Boolean(code && source && validSourceRevision(originVersion))" />
    <div v-if="page==='review' || visited" v-show="page==='review'" class="desk-body" role="region" :aria-label="t('Review by criterion','Avaliação por critério')" :class="{ expanded, discussing }">
      <section class="desk-result">
        <div class="desk-hero" tabindex="-1" ref="hero">
          <div class="desk-stamp"><component :is="code ? CodeXml : FileText" :size="27" /></div>
          <div>
            <h2>{{ code ? t('Proposed change','Alteração proposta') : t('Delivered document','Documento entregue') }}</h2>
            <p>{{ summary }}</p>
          </div>
        </div>
        <p v-if="delivery?.suitePassed === false" class="error" role="alert">{{ t('The complete test suite failed. Inspect the execution before deciding.','O conjunto completo de testes falhou. Revise a execução antes de decidir.') }}</p>
        <div v-if="checked" class="desk-compare">
          <button type="button" @click="selectItem('test')">
            <span class="desk-icon" :class="beforePass?'yes':'no'"><component :is="beforePass ? CircleCheck : XCircle" :size="21" /></span>
            <span><small>{{ t('Original','Versão original') }}{{ delivery ? ' · '+selected.id : '' }}</small><b>{{ beforePass ? t('Test passed','Teste passou') : t('Test failed','Teste falhou') }}</b></span>
            <span class="desk-connector" aria-hidden="true"><ArrowRight :size="19"/></span>
            <span class="desk-icon" :class="afterPass?'yes':'no'"><component :is="afterPass ? CircleCheck : XCircle" :size="22" /></span>
            <span><small>{{ t('Proposed version','Com a alteração') }}</small><b>{{ records?.items.length
              ? (afterPass ? t('Initial test passed','Teste inicial passou') : t('Initial test failed','Teste inicial falhou'))
              : (afterPass ? t('Test passed','Teste passou') : t('Test failed','Teste falhou')) }}</b></span>
          </button>
        </div>
        <div v-else-if="explanation" class="desk-validation"><CircleAlert :size="22"/>{{ additional.length ?
          t('The initial run had no check for this criterion. See the additional tests below.', 'A execução inicial não cobriu este critério. Confira os testes adicionais abaixo.') :
          t('This criterion needs a reviewer. No automated check is linked.', 'Este critério precisa de revisão humana. Não há teste automático vinculado.') }}</div>
        <div v-else-if="document && preserved" class="desk-validation">
          <ShieldCheck :size="22" /><span>{{ t('Format and inputs were checked. Compare the claims with your sources.','Formato e insumos conferidos. Compare o conteúdo com as fontes.') }}</span>
        </div>
        <div v-else class="desk-validation"><CircleAlert :size="22" />{{ t('Check the original results in technical details.','Confira os resultados originais nos detalhes técnicos.') }}</div>
        <AdditionalChecks v-if="records" :records="records" :disabled="busy || editing" @inspect="openTest" />
        <div class="desk-switch">
          <button v-for="[id,title,icon] in items" :key="id" type="button" :aria-pressed="item===id" @click="selectItem(id)">
            <component :is="icon" :size="16"/>{{ title }}
          </button>
          <button v-if="!discussing" type="button" class="toggle-size" :aria-label="expanded ? t('Restore','Restaurar') : t('Expand','Ampliar')"
            :aria-pressed="expanded" @click="expanded=!expanded"><component :is="expanded ? Minimize2 : Maximize2" :size="17" /></button>
        </div>
        <section ref="viewer" class="desk-view" tabindex="0"  :aria-label="items.find(x=>x[0]===item)?.[1]" :key="item+current">
          <DeliveryFlow v-if="item==='diagram' && diagram" :diagram="diagram" />
          <template v-else-if="item==='work' && code">
            <div class="desk-file"><FileCode2 :size="17"/><select v-if="code.changedFiles?.length>1" v-model="fileIndex" :aria-label="t('Changed file','Arquivo alterado')">
                <option v-for="(path,index) in code.changedFiles" :key="path" :value="index">{{ path.split('/').at(-1) }}</option>
              </select>
              <b v-else>{{ file?.split('/').at(-1) }}</b>
              <span class="insert">+{{ counts.added }}</span><span class="remove">−{{ counts.removed }}</span>
              <a v-if="fileUrl" :href="fileUrl" target="_blank" rel="noopener noreferrer">{{ t('Original file', 'Arquivo original') }} <ExternalLink :size="15" /></a>
            </div>
            <ProjectBundle v-if="matched && plan.projectCheck && spec.projectCheck === plan.projectCheck && status.phase === 'Succeeded'" :task="task"/>
            <pre v-if="changes" class="code-view"><span v-for="(line,i) in changes.split('\n').slice(2)" :key="i"
              :class="line.startsWith('+')?'insert':line.startsWith('-')?'remove':line.startsWith('@@')?'place':''">{{ line || ' ' }}</span></pre>
            <p v-else>{{ t('No patch recorded','Sem alteração registrada') }}</p>
          </template>
          <div v-else-if="item==='test'" class="desk-paper">
            <template v-if="explanation">
              <h3>{{ selected.id }} · {{ t('What changes','O que muda') }}</h3>
              <p>{{ explanation.change }}</p>
            </template>
            <h3 v-if="!explanation || checked">{{ t('Regression check','Teste de regressão') }}</h3>
            <div v-if="!explanation || checked" class="test-summary">
              <TestTube2 :size="22" />
              <span><b>{{ module }}</b><small>{{ code.changedFiles?.map(p => p.split('/').at(-1)).join(' · ') }}</small></span>
              <span v-if="checked" class="test-status" :class="{failed: !afterPass}">
                <component :is="afterPass ? CircleCheck : XCircle" :size="17" />
                {{ afterPass ? t('Passed','Passou') : t('Failed','Falhou') }}
              </span>
            </div>
            <p v-if="checked && plan.kubernetes">{{ t('Separate Kubernetes Jobs ran the same Python unittest module on both versions. Deployment was not checked.',
              'Jobs separados no Kubernetes rodaram o mesmo módulo Python unittest nas duas versões. A publicação não foi verificada.') }}</p>
            <p v-else-if="checked">{{ t('Both versions ran the same test in isolation. Deployment was not checked.',
              'O executor rodou o mesmo teste em cada versão, de forma isolada. A publicação não foi verificada.') }}</p>
            <p v-else>{{ t('No verified comparison for this execution.', 'Não há comparação verificada para esta execução.') }}</p>
            <details v-if="matched && plan.projectCheck" class="review-test-source" @toggle="inspectTest">
              <summary>{{ t('Inspect the approved test', 'Ver o teste autorizado') }}</summary>
              <p v-if="verification?.failed" role="alert">{{ t('Could not verify the saved test.', 'Não foi possível validar o teste salvo.') }}</p>
              <template v-else-if="verification?.test">
                <p>{{ verification.summary }}</p>
                <pre tabindex="0" :aria-label="t('Test source code','Código do teste')"><code>{{ verification.test }}</code></pre>
              </template>
              <p v-else role="status">{{ t('Verifying the test…','Verificando o teste…') }}</p>
            </details>
            <ProjectRecheck v-if="matched && plan.projectCheck && spec.projectCheck === plan.projectCheck && status.phase === 'Succeeded'" :task="task"/>
            <div v-if="explanation" class="test-tip">
              <h3><FileSearch :size="17"/>{{ t('How to check · agent suggestion','Como conferir · sugestão do agente') }}</h3>
              <p>{{ explanation.verify }}</p>
            </div>
            <div v-for="a in (explanation ? [] : selectedAdvice)" :key="a" class="test-tip"><h3><FileSearch :size="17"/>{{ t('Agent suggestion to verify','O agente sugere conferir') }}</h3><p>{{ a.replace(/^C[0-9]+\s*[—:-]\s*/,'') }}</p></div>
          </div>
          <div v-else-if="item==='passage' && passage" class="desk-paper linked-passage">
            <small><FileSearch :size="16"/>{{ passage.source==='heading' ? t('Section marked by the author','Seção identificada pelo autor') : t('Exact passage suggested by the agent','Trecho literal sugerido pelo agente') }}</small>
            <ReviewText :text="passage.text" document />
            <button type="button" @click="selectItem('work')">{{ t('Read the full document','Ler documento completo') }} <ArrowRight :size="16"/></button>
          </div>
          <div v-else-if="item==='materials'" class="desk-paper">
            <h3>{{ t('Supplied materials','Materiais fornecidos') }}</h3>
            <p class="preserve">{{ spec.requirements?.materials || t('No external material was supplied.','Nenhum material externo foi fornecido.') }}</p>
            <template v-if="brief.context"><h3>{{ labels.context }}</h3><p>{{ brief.context }}</p></template>
            <template v-if="plan.memoryReference"><h3>{{ t('Reviewed reference','Referência revisada') }}</h3><p>{{ plan.memoryReference.title }}</p><p class="preserve">{{ plan.memoryReference.body }}</p></template>
          </div>
          <div v-else class="desk-paper">
            <small v-if="!passage && report.criteria.length>1">{{ t('No unique passage for','Sem trecho específico para') }} {{ selected?.id }} · {{ t('Full document','Documento completo') }}</small>
            <ReviewText :text="document?.artifact||run.result" document />
          </div>
        </section>
      </section>

      <DeliveryConversation v-if="visited && guideAvailable" v-show="discussing"
        :key="report.digest" :task="task" :profile="conversation" :active="discussing"
        :allow-check="canTest && !inProgress && !awaitingResponse" @check="openTest"
        :criterion="selected?.id" @focus-criterion="focusCriterion" @close="toggleConversation"
        @inspect="followCitation" @refresh="emit('refresh')" />
      <aside class="desk-side" v-show="!expanded && !discussing">
        <section class="criterion-box">
          <div class="criterion-bar"><span><ClipboardCheck :size="19"/>{{ t('Acceptance criteria','Critérios de aceite') }}</span>
            <small v-if="selected">{{ current+1 }} / {{ report.criteria.length }}</small>
          </div>
          <template v-if="selected">
            <button v-if="pending" type="button" class="criterion-priority"
              @click="changedCriterion(pending.index)">
              <CircleAlert :size="16" />{{ pending.label }} · {{ report.criteria[pending.index].id }}
              <ArrowRight v-if="pending.index!==current" :size="16"/>
            </button>
            <div class="criterion-steps" v-if="report.criteria.length>1">
              <button type="button" :disabled="!current" :aria-label="t('Previous criterion','Critério anterior')" @click="changedCriterion(current-1)"><ChevronLeft :size="18"/></button>
              <div class="criterion-track">
                <button v-for="(c,i) in report.criteria" :key="c.id" type="button" :aria-label="c.id" :title="c.text"
                  :aria-current="i===current?'step':undefined" @click="changedCriterion(i)">{{ i+1 }}</button>
              </div>
              <button type="button" :disabled="current+1===report.criteria.length" :aria-label="t('Next criterion','Próximo critério')" @click="changedCriterion(current+1)"><ChevronRight :size="18"/></button>
            </div>
            <div class="criterion-copy" aria-live="polite" :class="{full:fullCriterion}" ref="focusPage" tabindex="0" :key="selected.id">{{ selected.text }}</div>
            <button v-if="selected.text.length>185" type="button" class="read-full" :aria-expanded="fullCriterion"
              @click="fullCriterion=!fullCriterion">
              <component :is="fullCriterion ? Minimize2 : Maximize2" :size="15"/>
              {{ fullCriterion ? t('Collapse','Recolher') : t('Read full criterion','Ler critério completo') }}
            </button>
          </template>
          <p v-else>{{ t('No criterion was recorded.','Nenhum critério registrado.') }}</p>
          <div class="expected-proof" :key="'e'+selected?.id">
            <h3>{{ t('Evidence to check','Evidências a conferir') }}</h3>
            <button v-if="passage && !expected.includes('document')" type="button" @click="selectItem('passage')"><FileText :size="19"/>{{ t('Read passage','Ler trecho') }} · {{ selected.id }}<ArrowUpRight :size="16" /></button>
            <button v-if="diagram && !expected.includes('flow')" type="button" @click="selectItem('diagram')">
              <Workflow :size="19"/>{{ t('Decision flow','Diagrama da decisão') }}<ArrowUpRight :size="16"/>
            </button>
            <template v-for="kind in expected" :key="kind">
              <button type="button" v-if="available[kind]" @click="selectItem(kind==='flow'?'diagram':kind==='test'?'test':passage?'passage':'work')">
                <component :is="evidenceType(kind).icon" :size="19"/>{{ passage && kind==='document' ? t('Read passage','Ler trecho')+' · '+selected.id : evidenceType(kind).label }}<ArrowUpRight :size="16"/>
              </button>
              <button type="button" v-else-if="kind==='test' && additional.length" @click="openTest(additional[0])">
                <TestTube2 :size="19"/>{{ t('Additional test','Teste adicional') }} · {{ testState(additional[0]).text }}<ArrowUpRight :size="16"/>
              </button>
              <button type="button" v-else-if="attachment(kind)" @click="evidence.open(attachment(kind).id)">
                <component :is="evidenceType(kind).icon" :size="19"/>{{ evidenceType(kind).label }} · {{ t('Attachment','Anexo') }}<ArrowUpRight :size="16"/>
              </button>
              <p v-else class="desk-gap">
                <CircleAlert :size="17"/>{{ evidenceType(kind).label }} · {{ t('Not verified','Sem comprovação') }}</p>
            </template>

          </div>
          <CriterionEvidence v-if="selected && Array.isArray(report.items)" ref="evidence" :task="task"
            :criterion="selected" :editable="eligible && !busy && matched" @editing="editAttachment" @refresh="emit('refresh')" />
          <SecondOpinion v-if="opinion && matched && selected && code && status.phase==='Succeeded' && (!opinion.scope || opinion.scope===(plan.projectPolicy || plan.scopeSha256))"
            :key="status.executionId + ':' + report.digest" :task="task" :criterion="selected.id" />
          <button v-if="selected" type="button" class="criterion-trace" @click="navigate('history','evidence')">
            <History :size="17" aria-hidden="true"/>{{ t('Trace this criterion','Rastrear este critério') }} <ArrowRight :size="16" aria-hidden="true"/>
          </button>
        </section>
        <div v-if="explanation" class="desk-limit"><CircleAlert :size="18" />
          <div><b>{{ t('Limit of this check','Limite da verificação') }}</b><p>{{ explanation.limitation }}</p></div>
        </div>
        <div v-if="document?.limits?.length || document?.reviewCriteria?.length" class="desk-limit"><CircleAlert :size="18" />
          <div><b>{{ t('Before accepting','Antes de aceitar') }}</b><p>{{ document.limits?.[0] }}</p>
          <details v-if="document.limits?.length>1"><summary>{{ t('Other limitations','Outras ressalvas') }}</summary>
            <p v-for="line in document.limits.slice(1)" :key="line">{{ line }}</p>
          </details>
          <details v-if="document.reviewCriteria?.length"><summary>{{ t('Author’s checklist','Pontos sugeridos pelo autor') }}</summary>
            <p v-for="line in document.reviewCriteria" :key="line">{{ line }}</p>
          </details></div>
        </div>
        <button type="button" class="desk-author" @click="page='agent'">
          <span class="desk-icon"><Boxes :size="21"/></span><span><small>{{ t('Executed by','Executado por') }}</small>
          <b>{{ code ? t('Code agent','Agente de código') : t('Document author','Autor de documentos') }}</b></span>
          <ChevronRight :size="19"/>
        </button>
      </aside>
    </div>

    <section v-if="page==='agent'" class="desk-secondary">
      <div class="desk-hero"><div class="desk-stamp"><Boxes :size="28"/></div><div>
        <h2>{{ code ? t('Code agent','Agente de código') : t('Document author','Autor de documentos') }}</h2>
        <p>{{ t('The plan identifies the components. The receipt records the inputs sent to the executor.', 'O plano identifica os componentes. O recibo registra o que foi enviado ao executor.') }}</p>
      </div></div>
      <AgentExecution v-if="plan.kubernetes" :status="status" :matched="matched" />
      <div class="agent-parts">
        <a v-for="part in components" :key="part.name" :href="catalogLink(part.name)">
          <span class="desk-icon"><component :is="partIcon[part.category] || Boxes" :size="20"/></span>
          <span class="part-name"><small>{{ typeNames[part.category] || part.category }}</small><b>{{ componentLabel(part) }}</b></span>
          <span class="agent-state" v-if="part.category==='Model'">{{ run.modelSource==='requested' ? t('Requested · routing unverified','Solicitado · rota não confirmada') : run.model }}</span>
          <span class="agent-state" v-else-if="part.category==='Skill'">{{ sent(part) ? t('Sent to agent','Enviada ao agente') : t('Planned','Planejada') }}</span>
          <span class="agent-state" v-else-if="part.category==='Harness'">{{ run.harness }}</span>
          <span class="agent-state" v-else>{{ part.version }}</span><ChevronRight :size="18"/>
        </a>
      </div>
      <div v-if="plan.memoryReference" class="desk-scope"><BookOpen :size="18"/>
        <span>{{ plan.memoryReference.title }} · {{ report.inputs?.some(i=>i.field==='memoryReference' && i.role==='sent') ? t('Sent to agent','Enviada ao agente') : t('Planned','Planejada') }}</span>
      </div>
      <div class="desk-scope"><Wrench :size="18"/>{{ t('Tool calls','Chamadas de ferramentas') }} · {{ run.toolCalls?.length ?? '—' }}
        <span v-if="harness?.settings?.shell==='disabled'">{{ t('Shell disabled','Shell desativado') }}</span>
        <span v-if="harness?.settings?.access==='read-only'">{{ t('Read only','Somente leitura') }}</span>
        <span v-if="model?.settings?.effort">{{ t('Reasoning','Esforço') }} · {{ fieldValue('effort', model.settings.effort) }}</span>
      </div>
    </section>
    <section v-else-if="page==='request'" class="desk-secondary request-sheet">
      <h2>{{ t('Original request','Pedido original') }}</h2>
      <p>{{ spec.request }}</p>
      <IntakeAgent v-if="status.elicitor" :info="status.elicitor" :turns="status.elicitationTurns"
        :pinned-import="Boolean(code && source && validSourceRevision(originVersion))" />
      <div v-for="(label,key) in labels" :key="key"><h3>{{ label }}</h3><p>{{ brief[key] }}</p></div>
      <a v-if="source" :href="'#/activity?item='+encodeURIComponent(source)"><GitBranch :size="17"/> {{ t('Imported activity','Atividade importada') }}</a>
      <details v-if="status.dialogue?.length"><summary>{{ t('Conversation','Conversa') }}</summary>
        <p v-for="(message,i) in status.dialogue" :key="i">{{ message.text }}</p>
      </details>
    </section>
    <section v-else-if="page==='audit'" class="desk-secondary request-sheet">
      <h2>{{ t('Execution record','Registro de execução') }}</h2>
      <p>{{ when(status.finishedAt) }} · {{ run.harness }} · {{ run.model }}</p>
      <a href="#/usage">{{ t('View usage','Ver consumo') }}</a>
      <h3>{{ t('Checks','Verificações') }}</h3>
      <p v-for="entry in run.checks" :key="entry.label">{{ entry.label }} · {{ entry.observed }}</p>
      <details><summary>{{ t('Original inputs and revisions','Entradas originais e revisões') }}</summary>
        <pre>{{ JSON.stringify({sourceRevision:originVersion, inputs:report.inputs, plan}, null, 2) }}</pre>
      </details>
      <details><summary>{{ t('Original result and receipt','Resultado e recibo originais') }}</summary>
        <pre>{{ JSON.stringify(run, null, 2) }}</pre>
      </details>
    </section>
    <FollowupDesk v-if="request" :key="report.digest" :target="request" :task="task"
      :profile="canTest ? followup : null" @refresh="emit('refresh')" @pending="awaitingResponse = $event"
      @draft="drafts.set(request.turn,$event)" @submitted="drafts.delete(request.turn)"
      @close="closeTest" />
    <dialog ref="decision" v-if="eligible" class="decision-window" aria-labelledby="decision-title" @cancel="busy && $event.preventDefault()">
      <form class="stack-form" @submit.prevent="emit('evaluate')">
        <div class="section-header"><h2 id="decision-title">{{ t('Review delivery','Avaliar entrega') }}</h2>
          <button type="button" class="icon" :aria-label="t('Close','Fechar')" @click="close" :disabled="busy"><X :size="20"/></button></div>
        <p>{{ t('Does this work meet the acceptance criteria?', 'A entrega atende aos critérios de aceite?') }}</p>
        <AdditionalChecks v-if="records?.items.length" compact :records="records" :disabled="busy" @inspect="openTest" />
        <p v-if="inProgress" role="status">{{ t('Wait for the additional test to finish.', 'Aguarde a conclusão do teste adicional.') }}</p>
        <div class="decision-choices">
          <button v-for="id in ['accepted','needs-work']" :key="id" :aria-pressed="verdict===id" type="button"
            @click="verdict=id" :disabled="busy"><component :is="id==='accepted'?Check:FileSearch" :size="18"/>
            {{ id==='accepted'?t('Accept','Aceitar'):t('Request changes','Pedir ajustes') }}</button>
        </div>
        <label>{{ t('Assessment','Justificativa') }}<textarea v-model="comment" required rows="4" maxlength="3000" :disabled="busy"></textarea></label>
        <small>{{ t('This decision only records your review. It cannot publish code or approve reuse.','A decisão registra seu parecer. Publicar código e autorizar reuso são ações separadas.') }}</small>
        <p v-if="notice" role="status" class="notice">{{ notice }}</p><p v-if="error" role="alert" class="error">{{ error }}</p>
        <button class="btn primary" :disabled="blocked || !verdict || !comment.trim()">{{ t('Save evaluation','Confirmar avaliação') }}</button>
      </form>
    </dialog>
  </section>
</template>
