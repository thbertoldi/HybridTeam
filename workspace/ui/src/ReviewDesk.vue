<script setup>
import { ref, computed, defineAsyncComponent, nextTick, watch } from 'vue'
import {
  ArrowLeft, ArrowUpRight, ArrowRight, Check, ChevronLeft, ChevronRight, CircleAlert, CircleCheck,
  FileText, ClipboardCheck, Clock3, CodeXml, Command, Boxes, Cpu, FileCode2, FileSearch, Fingerprint, GitBranch,
  Layers3, Maximize2, Minimize2, PackageCheck, ScrollText, ShieldCheck, TestTube2, X, XCircle, Wrench, BookOpen,
  History, ExternalLink
} from 'lucide-vue-next'
import { t } from './locale.js'
import { when, catalogLink, componentLabel, taskLink, taskTitle, validSourceRevision } from './shared.js'
import { historyLink, provider, sourceFileLink, sourceLink } from './traceLinks.js'
import { workType, evidenceType } from './taskTypes.js'
import IntakeAgent from './IntakeAgent.vue'
import ReviewText from './ReviewText.vue'
import CriterionEvidence from './CriterionEvidence.vue'
import './review-desk.css'

const TaskHistory = defineAsyncComponent(() => import('./TaskHistory.vue'))
const props = defineProps({ task: Object, eligible: Boolean, busy: Boolean, error: String, notice: String, query: Object })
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
const type = computed(() => workType(props.task))
const code = computed(() => run.value.codeChange)
const document = computed(() => run.value.document)
const summary = computed(() => document.value?.summary || run.value.result?.split('```')[0].trim())
const changes = computed(() => run.value.result?.match(/```diff\r?\n([\s\S]*)```\s*$/)?.[1] || '')
const counts = computed(() => {
  const rows = changes.value.split('\n').slice(2)
  return { added: rows.filter(s => s.startsWith('+')).length, removed: rows.filter(s => s.startsWith('-')).length }
})
const matched = computed(() => validSourceRevision(report.value.digest) && !report.value.unavailable &&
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
const staleReview = computed(() => evaluated.value && (!matched.value || report.value.reviewedDigest !== report.value.digest))
const decision = ref(null)
const viewer = ref(null)
const focusPage = ref(null)
const expanded = ref(false)
const current = ref(0)
const selected = computed(() => report.value.criteria[current.value])
const evidence = ref()
const attachment = kind => matched.value && report.value.items?.find(i => i.criterion === selected.value?.id && i.content.kind === kind)
const editing = ref(false)
const sourceUrl = computed(() => sourceLink(props.task.provenance))
const fileUrl = computed(() => {
  const input = report.value.inputs?.find(row => row.sourceFile?.path === code.value?.changedFiles?.[0])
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
  navigate('review')
  const index = report.value.criteria.findIndex(c => c.id === criterion)
  if (index >= 0) changedCriterion(index)
  await nextTick()
  if (attachment) return evidence.value?.open(attachment)
  selectItem(view === 'checks' && code.value ? 'test' : view === 'passage' && passage.value ? 'passage' : 'work')
  viewer.value?.scrollIntoView({ block: 'nearest' })
}
function editAttachment(active) {
  editing.value = active
  emit('editing', active)
}
const passage = computed(() => matched.value && selected.value?.passage)
function initialView() {
  return passage.value ? 'passage' : code.value && compared.value ? 'test' : 'work'
}
const item = ref(initialView())
const fullCriterion = ref(false)
const items = computed(() => code.value
  ? [['test', t('Tests','Testes'), TestTube2], ['work', t('View code','Ver código'), FileCode2]]
  : [...(passage.value ? [['passage', t('Passage','Trecho') + ' · ' + selected.value.id, FileSearch]] : []),
    ['work', t('Document','Documento'), FileText], ['materials', t('Materials','Materiais'), Layers3]])
const blocked = computed(() => !matched.value || props.busy || editing.value || !props.eligible)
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
  test: !!compared.value && report.value.criteria.length === 1,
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
        :title="task.provenance.source.title">{{ t('Source','Origem') }} · {{ provider(task.provenance.source) }}
        <ExternalLink :size="15" aria-hidden="true"/></a>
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
    <h1>{{ taskTitle(spec.request) }}</h1>
    <nav class="desk-tabs" :aria-label="t('Task views','Seções da tarefa')">
      <button v-for="[id,title,icon] in sections" :key="id" type="button" :aria-pressed="page === id"
        @click="navigate(id)"><component :is="icon" :size="17" />{{ title }}</button>
    </nav>
    <p v-if="!matched" class="error" role="alert">{{ t('The delivery cannot be verified. Refresh before deciding.','Não foi possível verificar a entrega. Atualize a tarefa antes de decidir.') }}</p>
    <p v-else-if="staleReview" class="error" role="alert">{{ t('The saved assessment cannot be linked to the current evidence.', 'O parecer salvo não foi vinculado às evidências atuais.') }}</p>
    <p v-if="evaluated && !staleReview" id="owner-evaluation" tabindex="-1" class="desk-evaluation"><b>{{ states[evaluated.verdict] }}</b> · <span>{{ evaluated.comment }}</span> · {{ when(evaluated.at) }}</p>

    <TaskHistory v-if="page==='history'" :task="task" :query="query" @inspect="inspect"
      :pinned-import="Boolean(code && source && validSourceRevision(originVersion))" />
    <div v-else-if="page==='review'" class="desk-body" role="region" :aria-label="t('Review by criterion','Avaliação por critério')" :class="{ expanded }">
      <section class="desk-result">
        <div class="desk-hero">
          <div class="desk-stamp"><component :is="code ? CodeXml : FileText" :size="27" /></div>
          <div>
            <h2>{{ code ? t('Proposed change','Alteração proposta') : t('Delivered document','Documento entregue') }}</h2>
            <p>{{ summary }}</p>
          </div>
        </div>
        <div v-if="compared" class="desk-compare">
          <button type="button" @click="selectItem('test')">
            <span class="desk-icon no"><XCircle :size="21" /></span>
            <span><small>{{ t('Original','Versão original') }}</small><b>{{ t('Test failed','Teste falhou') }}</b></span>
            <span class="desk-connector" aria-hidden="true"><ArrowRight :size="19"/></span>
            <span class="desk-icon" :class="candidate.passed?'yes':'no'"><component :is="candidate.passed ? CircleCheck : XCircle" :size="22" /></span>
            <span><small>{{ t('Proposed version','Com a alteração') }}</small><b>{{ candidate.passed ? t('Test passed','Teste passou') : t('Test failed','Teste falhou') }}</b></span>
          </button>
        </div>
        <div v-else-if="document && preserved" class="desk-validation">
          <ShieldCheck :size="22" /><span>{{ t('Format and inputs were checked. Compare the claims with your sources.','Formato e insumos conferidos. Compare o conteúdo com as fontes.') }}</span>
        </div>
        <div v-else class="desk-validation"><CircleAlert :size="22" />{{ t('Check the original results in technical details.','Confira os resultados originais nos detalhes técnicos.') }}</div>
        <div class="desk-switch">
          <button v-for="[id,title,icon] in items" :key="id" type="button" :aria-pressed="item===id" @click="selectItem(id)">
            <component :is="icon" :size="16"/>{{ title }}
          </button>
          <button type="button" class="toggle-size" :aria-label="expanded ? t('Restore','Restaurar') : t('Expand','Ampliar')"
            :aria-pressed="expanded" @click="expanded=!expanded"><component :is="expanded ? Minimize2 : Maximize2" :size="17" /></button>
        </div>
        <section ref="viewer" class="desk-view" tabindex="0"  :aria-label="items.find(x=>x[0]===item)?.[1]" :key="item+current">
          <template v-if="item==='work' && code">
            <div class="desk-file"><FileCode2 :size="17"/><b>{{ code.changedFiles?.[0]?.split('/').at(-1) }}</b>
              <span class="insert">+{{ counts.added }}</span><span class="remove">−{{ counts.removed }}</span>
              <a v-if="fileUrl" :href="fileUrl" target="_blank" rel="noopener noreferrer">{{ t('Original file', 'Arquivo original') }} <ExternalLink :size="15" /></a>
            </div>
            <pre v-if="changes" class="code-view"><span v-for="(line,i) in changes.split('\n').slice(2)" :key="i"
              :class="line.startsWith('+')?'insert':line.startsWith('-')?'remove':line.startsWith('@@')?'place':''">{{ line || ' ' }}</span></pre>
            <p v-else>{{ t('No patch recorded','Sem alteração registrada') }}</p>
          </template>
          <div v-else-if="item==='test'" class="desk-paper">
            <h3>{{ t('Regression check','Teste de regressão') }}</h3>
            <div class="test-summary">
              <TestTube2 :size="22" />
              <span><b>{{ module }}</b><small>{{ code.changedFiles?.[0]?.split('/').at(-1) }}</small></span>
              <span v-if="compared" class="test-status" :class="{failed: !candidate.passed}">
                <component :is="candidate.passed ? CircleCheck : XCircle" :size="17" />
                {{ candidate.passed ? t('Passed','Passou') : t('Failed','Falhou') }}
              </span>
            </div>
            <p v-if="compared">{{ t('Both versions ran the same test in isolation. Deployment was not checked.',
              'O executor rodou o mesmo teste em cada versão, de forma isolada. A publicação não foi verificada.') }}</p>
            <p v-else>{{ t('No verified comparison for this execution.', 'Não há comparação verificada para esta execução.') }}</p>
            <div v-for="a in selectedAdvice" :key="a" class="test-tip"><h3><FileSearch :size="17"/>{{ t('Agent suggestion to verify','O agente sugere conferir') }}</h3><p>{{ a.replace(/^C[0-9]+\s*[—:-]\s*/,'') }}</p></div>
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

      <aside class="desk-side" v-show="!expanded">
        <section class="criterion-box">
          <div class="criterion-bar"><span><ClipboardCheck :size="19"/>{{ t('Acceptance criteria','Critérios de aceite') }}</span>
            <small v-if="selected">{{ current+1 }} / {{ report.criteria.length }}</small>
          </div>
          <template v-if="selected">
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
            <template v-for="kind in expected" :key="kind">
              <button type="button" v-if="available[kind]" @click="selectItem(kind==='test'?'test':passage?'passage':'work')">
                <component :is="evidenceType(kind).icon" :size="19"/>{{ passage && kind==='document' ? t('Read passage','Ler trecho')+' · '+selected.id : evidenceType(kind).label }}<ArrowUpRight :size="16"/>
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
          <button v-if="selected" type="button" class="criterion-trace" @click="navigate('history','evidence')">
            <History :size="17" aria-hidden="true"/>{{ t('Trace this criterion','Rastrear este critério') }} <ArrowRight :size="16" aria-hidden="true"/>
          </button>
        </section>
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

    <section v-else-if="page==='agent'" class="desk-secondary">
      <div class="desk-hero"><div class="desk-stamp"><Boxes :size="28"/></div><div>
        <h2>{{ code ? t('Code agent','Agente de código') : t('Document author','Autor de documentos') }}</h2>
        <p>{{ t('The plan identifies the components. The receipt records the inputs sent to the executor.', 'O plano identifica os componentes. O recibo registra o que foi enviado ao executor.') }}</p>
      </div></div>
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
        <span v-if="model?.settings?.effort">{{ t('Reasoning','Esforço') }} · {{ model.settings.effort }}</span>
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
    <section v-else class="desk-secondary request-sheet">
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
    <dialog ref="decision" v-if="eligible" class="decision-window" aria-labelledby="decision-title" @cancel="busy && $event.preventDefault()">
      <form class="stack-form" @submit.prevent="emit('evaluate')">
        <div class="section-header"><h2 id="decision-title">{{ t('Review delivery','Avaliar entrega') }}</h2>
          <button type="button" class="icon" :aria-label="t('Close','Fechar')" @click="close" :disabled="busy"><X :size="20"/></button></div>
        <p>{{ t('Does this work meet the acceptance criteria?', 'A entrega atende aos critérios de aceite?') }}</p>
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
