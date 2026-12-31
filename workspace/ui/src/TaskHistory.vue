<script setup>
import { computed, nextTick, onMounted, ref, watch } from 'vue'
import { Activity, ArrowRight, ArrowUpRight, BookOpen, Boxes, CheckCheck, CircleAlert, ClipboardCheck, CodeXml,
  Cpu, ExternalLink, FileSearch, FileText, GitBranch, GitCommitHorizontal, History, Hourglass, Link2, MessageSquareText,
  MonitorCheck, Paperclip, Play, Terminal, TestTube2, UserRound, Waypoints, Wrench } from 'lucide-vue-next'
import { catalogLink, componentLabel, matchesAgentDestination, queueMessage, validSourceRevision, when } from './shared.js'
import { t } from './locale.js'
import { evidenceType, workType } from './taskTypes.js'
import { evidenceLink, linkLabel } from './evidenceLinks.js'
import { historyLink, provider, sourceFileLink, sourceLink, sourceName } from './traceLinks.js'
import CaptureExpiry from './CaptureExpiry.vue'
import IntakeAgent from './IntakeAgent.vue'
import AgentExecution from './AgentExecution.vue'
import { byPriority, comparisons, runnerLabel, testState, verifiedDecision } from './followupState.js'
import './task-history.css'

const props = defineProps({ task: Object, query: Object, disabled: Boolean, pinnedImport: Boolean })
defineEmits(['inspect'])
const meta = computed(() => props.task.metadata)
const spec = computed(() => props.task.spec)
const status = computed(() => props.task.status || {})
const report = computed(() => props.task.deliveryReview || props.task.reviewPreview || {})
const plan = computed(() => status.value.plan)
const run = computed(() => status.value.run)
const queued = computed(() => status.value.phase === 'Queued')
const queueTime = computed(() => {
  const elapsed = Date.parse(status.value.startedAt) - Date.parse(status.value.queuedAt)
  if (!Number.isFinite(elapsed) || elapsed < 0) return
  if (elapsed < 1000) return '< 1 s'
  const seconds = Math.floor(elapsed / 1000)
  return (seconds >= 60 ? Math.floor(seconds / 60) + ' min ' : '') + (seconds % 60) + ' s'
})
const checked = computed(() => !!status.value.executionId && status.value.executionId === run.value?.executionId &&
  matchesAgentDestination(status.value) && validSourceRevision(report.value.digest) && !report.value.unavailable)
const decision = computed(() => status.value.evaluation || spec.value.evaluation)
const stale = computed(() => decision.value && (!checked.value || !verifiedDecision(report.value, decision.value)))
const assessment = computed(() => stale.value ? t('Unverified review','Parecer sem vínculo') :
  decision.value?.verdict === 'accepted' ? t('Accepted','Aceita') :
  decision.value?.verdict === 'needs-work' ? t('Changes requested','Ajustes solicitados') :
    run.value ? t('Awaiting review','Aguardando avaliação') : t('No review yet','Sem parecer'))
const trace = computed(() => props.task.provenance)
const origin = computed(() => trace.value?.source)
const direct = computed(() => trace.value?.state === 'direct' ||
  (!trace.value && !meta.value.annotations?.['hybridteam.local/source'] && !plan.value?.origin))
const originUrl = computed(() => sourceLink(trace.value))
const originTitle = computed(() => direct.value ? t('Direct request','Pedido direto') :
  origin.value ? provider(origin.value) + ' · ' + sourceName(origin.value) : t('Imported request','Pedido importado'))
const brief = computed(() => spec.value.brief || status.value.brief)
const inputs = computed(() => report.value.inputs || [])
const files = computed(() => inputs.value.flatMap(input => {
  const url = sourceFileLink(props.task, input)
  return url ? [{url, path: input.sourceFile.path}] : []
}))
const components = computed(() => plan.value?.components || [])
const agentTitle = computed(() => plan.value?.agent === 'codex-patch-author' ? t('Code agent','Agente de código') :
  plan.value?.agent === 'codex-document-author' ? t('Document author','Autor de documentos') : plan.value?.agent)
const criteria = computed(() => report.value.criteria || [])
const selected = computed(() => criteria.value.find(c => c.id === props.query?.get('criterion')) || criteria.value[0])
const followups = computed(() => report.value.followups?.items?.filter(i => i.criterion === selected.value?.id) || [])
const items = computed(() => checked.value ? (report.value.items || []).filter(i => i.criterion === selected.value?.id) : [])
const expired = computed(() => report.value.items?.find(i => i.expired))
const delivery = computed(() => checked.value && plan.value?.deliveryProtocol === 'studio-delivery-v1' && run.value?.delivery)
const perCriterion = id => delivery.value?.evidence?.find(e => e.criterion === id)
const differences = ['text-differs', 'unexpected-lab']
const difference = computed(() => {
  const signal = selected.value?.signal
  return differences.includes(signal?.kind) && items.value.find(i => i.id === signal.item)
})
const overview = computed(() => {
  if (!checked.value || criteria.value.length < 2) return []
  return criteria.value.map(c => {
    const linked = (report.value.items || []).filter(i => i.criterion === c.id)
    const signal = c.signal
    if (differences.includes(signal?.kind) && linked.some(i => i.id === signal.item))
      return [c, CircleAlert, t('Discrepancy', 'Divergência'), 'difference']
    const test = perCriterion(c.id)
    const extra = byPriority(comparisons(report.value,c.id))[0]
    if (extra && test?.candidatePassed !== false) {
      const state = testState(extra)
      return state.tone === 'pass' ? [c, TestTube2, state.text] : [c, CircleAlert, state.text, 'difference']
    }
    if (test && typeof test.candidatePassed === 'boolean')
      return test.candidatePassed ? [c, TestTube2, t('Test passed','Teste passou')] : [c, CircleAlert, t('Test failed','Teste falhou'), 'difference']
    if (c.passage && !linked.length) return [c, FileText, t('Linked passage','Trecho vinculado')]
    if (!linked.length) return [c, FileSearch, t('No attachment or passage','Sem anexo ou trecho'), 'gap']
    if (linked.every(i => evidenceLink(i.content.kind)))
      return [c, Link2, c.passage ? t('Passage and links','Trecho e links') : t('Links only','Apenas links')]
    if (signal?.kind === 'observation') return [c, Activity, t('Observation','Observação')]
    return [c, Paperclip, linked.length === 1 ? t('Attachment','Anexo') : t('Attachments','Anexos')]
  })
})
const preview = computed(() => items.value.find(i => ['screenshots','lab'].includes(i.content.kind))?.id)
const unavailable = ref('')
const captureUrl = side => '/api/tasks/' + encodeURIComponent(meta.value.name) + '/evidence/' + encodeURIComponent(preview.value) + '/' + side
const linkedChecks = computed(() => {
  if (!checked.value || !run.value.codeChange || !plan.value?.check?.module) return
  const observation = perCriterion(selected.value?.id)
  if (delivery.value) {
    if (typeof observation?.originalPassed === 'boolean' && typeof observation?.candidatePassed === 'boolean')
      return { original: observation.originalPassed, passed: observation.candidatePassed, module: plan.value.check.module }
    return
  }
  if (criteria.value.length !== 1) return
  const find = kind => run.value.checks?.find(c => c.label === kind + ' · ' + plan.value.check.module)
  const original = find('Original'), candidate = find('Candidate')
  if (original?.passed === true && original.observed === 'Assertion failed' && typeof candidate?.passed === 'boolean')
    return { passed: candidate.passed, module: plan.value.check.module }
})
const stage = computed(() => [
  ['origin', GitBranch, t('Source','Origem'), originTitle.value, meta.value.creationTimestamp],
  ['brief', MessageSquareText, t('Task definition','Definição da tarefa'),
    status.value.confirmedAt ? t('Brief confirmed','Escopo confirmado') : brief.value ? t('Proposed brief','Escopo proposto') :
    t('Initial request','Pedido inicial'), status.value.confirmedAt],
  ['agent', Boxes, t('Agent and inputs','Agente e insumos'),
    plan.value ? components.value.length + t(' components',' componentes') : t('No plan yet','Sem plano')],
  ['run', queued.value ? Hourglass : Play, t('Execution','Execução'), queued.value ? t('Queued','Na fila') :
    status.value.phase === 'Failed' ? t('Failed','Falhou') :
    status.value.phase === 'Running' ? t('In progress','Em andamento') :
    checked.value ? t('Receipt available','Recibo disponível') : run.value ? t('Check the receipt','Verifique o recibo') :
    t('Not started','Não iniciada'), status.value.startedAt],
  ['evidence', FileSearch, t('Evidence','Evidências'), run.value ? workType(props.task).label :
    t('Expected for review','Previstas para o aceite'), status.value.finishedAt],
  ['decision', ClipboardCheck, t('Owner review','Parecer'), assessment.value, decision.value?.at],
])
const active = computed(() => stage.value.find(r => r[0] === props.query?.get('step')) || stage.value[0])
const step = computed(() => active.value[0])
const href = (target, id = selected.value?.id) => historyLink(props.task, target, id)
function selectCriterion(id) { window.location.hash = href(step.value, id) }
const title = ref()
const frame = ref()
const indexPanel = ref()
function revealSelectedCriterion() {
  const panel = indexPanel.value
  const row = panel?.querySelector('[aria-current]')
  if (!row || panel.scrollHeight <= panel.clientHeight) return
  const offset = row.getBoundingClientRect().top - panel.getBoundingClientRect().top
  if (offset < 0 || offset + row.offsetHeight > panel.clientHeight)
    panel.scrollTop += offset - (panel.clientHeight - row.offsetHeight) / 2
}
const linkBox = ref()
const showingLink = ref(false)
const external = computed(() => t('Opens in a new tab','Abre em outra aba'))
const partIcon = { Model: Cpu, Runtime: MonitorCheck, Skill: BookOpen, Tool: Wrench, Harness: Terminal }
const deepLink = computed(() => window.location.href.split('#')[0] + href(step.value))
async function revealLink() {
  showingLink.value = !showingLink.value
  if (showingLink.value) {
    await nextTick()
    linkBox.value?.select()
  }
}
watch([step, () => selected.value?.id], async () => {
  showingLink.value = false
  await nextTick()
  revealSelectedCriterion()
  title.value?.focus({ preventScroll: true })
  const top = title.value?.getBoundingClientRect().top
  if (top < 0 || top >= window.innerHeight - 120) title.value.scrollIntoView({ block: 'center' })
})
onMounted(() => {
  revealSelectedCriterion()
  const top = frame.value?.getBoundingClientRect().top
  if (top < 0 || top > window.innerHeight * .42) frame.value.scrollIntoView({ block: 'start' })
})
function roleOf(part) {
  const row = inputs.value.find(r => r.entry === part.name)
  if (row?.role === 'mismatch') return t('Different revision', 'Revisão divergente')
  if (checked.value && row?.role === 'sent') return t('Sent', 'Enviado')
  if (checked.value && row?.role === 'read') return t('Read', 'Lido')
  if (part.category === 'Model' && run.value?.modelSource === 'requested') return t('Requested','Solicitado')
  return t('Planned', 'No plano')
}
</script>
<template>
  <section ref="frame" class="trace" aria-labelledby="trace-heading">
    <header class="trace-head">
      <h2 id="trace-heading"><Waypoints :size="21" aria-hidden="true"/>{{ t('Task history','Histórico da tarefa') }}</h2>
      <label v-if="criteria.length > 1">{{ t('Criterion','Critério') }}
        <select :value="selected.id" @change="selectCriterion($event.target.value)">
          <option v-for="c in criteria" :key="c.id" :value="c.id">{{ c.id }}</option>
        </select>
      </label>
      <button class="icon" type="button" :aria-expanded="showingLink" @click="revealLink">
        <Link2 :size="17" aria-hidden="true"/>{{ t('Link to this step','Link desta etapa') }}
      </button>
    </header>
    <div v-if="showingLink" class="trace-link">
      <label>{{ t('Copy this address. Project access is still required.', 'Copie o endereço. O acesso ao projeto continua necessário.') }}
        <input ref="linkBox" readonly :value="deepLink" @click="$event.target.select()" />
      </label>
    </div>
    <div class="trace-layout">
      <nav :aria-label="t('History steps','Etapas do histórico')" class="trace-nav">
        <a v-for="[id, icon, name, label] in stage" :key="id" :class="'trace-' + id" :href="href(id)"
          :aria-current="step===id?'step':undefined">
          <span class="trace-mark"><component :is="icon" :size="19" aria-hidden="true"/></span>
          <span><b>{{ name }}</b><small>{{ label }}</small></span>
          <ArrowRight v-if="step===id" class="trace-arrow" :size="17" aria-hidden="true"/>
        </a>
      </nav>
      <article class="trace-detail" :key="step" :aria-label="active[2]">
        <div class="trace-heading">
          <h3 ref="title" tabindex="-1">{{ active[2] }}</h3>
          <time v-if="active[4]">{{ when(active[4]) }}</time>
        </div>
        <template v-if="step==='origin'">
          <div class="trace-banner">
            <div class="trace-source-icon"><component :is="direct?UserRound:origin?.kind==='commit'?GitCommitHorizontal:GitBranch" :size="26" aria-hidden="true"/></div>
            <div><small>{{ originTitle }}<template v-if="origin?.project"> · {{ origin.project }}</template></small>
              <h4>{{ origin?.title || (direct ? spec.request : t('Original title unavailable','Título original indisponível')) }}</h4>
            </div>
          </div>
          <p v-if="trace?.state==='changed'" class="trace-warn"><CircleAlert :size="17"/>{{ t('The current import differs from the one used for this request.', 'A importação atual mudou desde a criação desta tarefa.') }}</p>
          <p v-else-if="trace?.state==='unavailable'">{{ t('The current import is no longer available.', 'A importação atual não está mais disponível.') }}</p>
          <p v-else-if="!direct && (!trace || trace.state==='unverified' || trace.binding==='annotations')" class="trace-warn">
            <CircleAlert :size="17"/>{{ t('Studio could not confirm this task’s original source.', 'O Studio não conseguiu confirmar a origem desta tarefa.') }}</p>
          <p v-else-if="trace?.state==='current'" class="trace-ok"><CheckCheck :size="18"/>{{ t('Matches the latest sync.', 'A revisão coincide com a última sincronização.') }}</p>
          <p v-if="trace?.enabled===false">{{ t('Connection paused', 'Conexão pausada') }}</p>
          <div v-if="!direct || originUrl" class="trace-actions">
            <a v-if="originUrl" :href="originUrl" target="_blank" rel="noopener noreferrer" :title="external">
              {{ (direct ? t('Open project revision on ','Abrir revisão do projeto no ') : t('Open in ','Abrir no ')) + provider(origin) }}<ExternalLink :size="16" aria-hidden="true"/>
            </a>
            <a v-if="origin?.id && trace?.state!=='unavailable'" :href="'#/activity?item='+encodeURIComponent(origin.id)">
              <Activity :size="16" aria-hidden="true"/>{{ t('Current import','Importação atual') }}
            </a>
          </div>
          <div v-if="!direct" class="trace-copy"><h4>{{ t('Request in Studio', 'Pedido no Studio') }}</h4><p>{{ spec.request }}</p></div>
          <small v-if="origin?.recorded">{{ t('Source timestamp','Data na origem') }} · {{ when(origin.recorded) }}</small>
        </template>

        <template v-else-if="step==='brief'">
          <div class="trace-copy"><h4>{{ t('Requested outcome','Resultado esperado') }}</h4><p>{{ brief?.outcome || spec.request }}</p></div>
          <div v-if="selected" class="trace-callout">
            <b>{{ selected.id }} · {{ status.confirmedAt || spec.brief ? t('Confirmed criterion','Critério confirmado') : t('Proposed criterion','Critério proposto') }}</b>
            <p>{{ selected.text }}</p>
          </div>
          <IntakeAgent v-if="status.elicitor" :info="status.elicitor" :turns="status.elicitationTurns" :pinned-import="pinnedImport" />
          <details v-if="status.acceptanceProposal"><summary>{{ t('Original acceptance proposal','Proposta de aceite original') }}</summary><p>{{ status.acceptanceProposal }}</p></details>
          <details v-if="status.dialogue?.length"><summary>{{ t('Conversation','Conversa') }}</summary>
            <div v-for="(message,i) in status.dialogue" :key="i" class="trace-copy">
              <small>{{ message.role==='user' ? t('Requester','Solicitante') : t('Clarification','Esclarecimento') }}</small><p>{{ message.text }}</p>
            </div>
          </details>
        </template>

        <template v-else-if="step==='agent'">
          <p v-if="!plan">{{ t('The task does not have a plan yet.', 'A tarefa ainda não tem plano.') }}</p>
          <template v-else>
            <a v-if="plan.agent" class="trace-row" :href="catalogLink(plan.agent)">
              <Boxes :size="18"/><span>{{ agentTitle }}<small>{{ t('Agent','Agente') }} · {{ plan.agentVersion || t('Version not recorded','Versão não registrada') }}</small></span><ArrowUpRight :size="16"/>
            </a>
            <p>{{ t('These versions belong to this task. Links open the current catalog.', 'Estas versões pertencem à tarefa. Os links abrem o catálogo atual.') }}</p>
            <a v-for="part in components" :key="part.name" class="trace-row" :href="catalogLink(part.name)">
              <component :is="partIcon[part.category] || Boxes" :size="18" aria-hidden="true"/>
              <span>{{ componentLabel(part) }}<small>{{ part.version }}</small></span>
              <b>{{ roleOf(part) }}</b><ArrowUpRight :size="16"/>
            </a>
            <a v-for="row in inputs.filter(r=>['planning','intake'].includes(r.role) && r.entry)" :key="row.role+row.entry"
              class="trace-row" :href="catalogLink(row.entry)">
              <History :size="18"/><span>{{ row.entry }} · {{ row.version }}<small>{{ row.role==='intake' ? t('Check adopted','Critério incorporado') : t('Case used for planning','Caso usado no plano') }}</small></span><ArrowUpRight :size="16"/>
            </a>
            <details v-if="plan.memoryReference"><summary>{{ t('Reviewed reference','Referência revisada') }} · {{ plan.memoryReference.title }}</summary>
              <small>{{ checked && inputs.some(i=>i.field==='memoryReference' && i.role==='sent') ? t('Sent to the executor','Enviada ao executor') : t('Selected in plan','Selecionada no plano') }}</small>
              <p>{{ plan.memoryReference.body }}</p>
            </details>
            <slot name="tools"/>
          </template>
        </template>
        <template v-else-if="step==='run'">
          <div v-if="status.queuedAt" class="trace-times">
            <div><small>{{ t('Queued at','Entrada na fila') }}</small><b>{{ when(status.queuedAt) }}</b></div>
            <div v-if="queueTime"><small>{{ t('Time in queue','Tempo na fila') }}</small><b>{{ queueTime }}</b></div>
          </div>
          <AgentExecution v-if="plan?.kubernetes && (run || status.phase==='Failed')" :status="status" :matched="checked" />
          <p v-if="queued">{{ queueMessage() }}</p>
          <p v-else-if="status.phase==='Running'">{{ t('The task is running.','A tarefa está em execução.') }}</p>
          <p v-else-if="!run">{{ t('No execution recorded.','Nenhuma execução registrada.') }}</p>
          <CaptureExpiry v-else-if="expired" :item="expired" />
          <p class="trace-warn" v-else-if="!checked"><CircleAlert :size="18"/>{{ t('This receipt cannot be matched to the delivery.','Não foi possível vincular o recibo à entrega.') }}</p>
          <template v-else>
            <div class="trace-copy">
              <small>{{ run.modelSource==='requested' ? t('Requested model','Modelo solicitado') : t('Model','Modelo') }}</small>
              <h4>{{ run.model || t('Not recorded','Sem registro') }}</h4><p>{{ run.harness }}</p>
            </div>
            <div class="trace-times">
              <div><small>{{ t('Started','Início') }}</small><b>{{ when(status.startedAt) || '—' }}</b></div>
              <ArrowRight :size="19" aria-hidden="true"/>
              <div><small>{{ t('Finished','Término') }}</small><b>{{ when(status.finishedAt) || '—' }}</b></div>
            </div>
            <small v-if="Array.isArray(run.toolCalls)">{{ t('Recorded tool calls','Chamadas de ferramentas registradas') }} · {{ run.toolCalls.length }}</small>
            <h4 v-if="files.length">{{ t('Files sent to the agent','Arquivos enviados ao agente') }}</h4>
            <a v-for="file in files" :key="file.path" :href="file.url" class="trace-row" target="_blank" rel="noopener noreferrer" :title="external">
              <CodeXml :size="18"/><span>{{ file.path }}<small>{{ t('Open the exact source revision','Abrir a revisão original enviada') }}</small></span><ExternalLink :size="16"/></a>
            <p v-if="inputs.some(r => r.role==='mismatch')" class="trace-warn"><CircleAlert :size="17"/>{{ t('Some inputs differ from the plan.', 'Há insumos diferentes dos previstos no plano.') }}</p>
            <a v-for="row in inputs.filter(r=>r.role==='read')" :key="row.receipt" class="trace-row" :href="catalogLink(row.entry)">
              <BookOpen :size="18"/><span>{{ row.label }}<small>{{ t('Read at destination','Lido no destino') }} · {{ row.detail }}</small></span><ArrowUpRight :size="16"/></a>
            <details v-if="run.checks?.length"><summary>{{ t('Execution checks','Verificações da execução') }} · {{ run.checks.length }}</summary>
              <div v-for="c in run.checks" :key="c.label"><small>{{ c.label }}</small><p>{{ c.observed }}</p></div>
            </details>
          </template>
          <slot name="tools"/>
        </template>
        <template v-else-if="step==='evidence'">
          <nav v-if="overview.length" ref="indexPanel" class="trace-overview" :aria-label="t('Evidence by criterion','Evidências por critério')">
            <a v-for="[c, icon, caption, state] in overview" :key="c.id" :class="state" :href="href('evidence', c.id)"
              :aria-current="c.id === selected.id ? 'true' : undefined" :title="c.text">
              <component :is="icon" :size="17" aria-hidden="true"/>
              <strong>{{ c.id }}</strong>{{ caption }}
            </a>
          </nav>
          <div v-if="selected" class="trace-callout">
            <b>{{ t('Acceptance criterion','Critério de aceite') }} · {{ selected.id }}</b>
            <p>{{ selected.text }}</p>
            <button v-if="difference" type="button" class="icon trace-difference" :disabled="disabled"
              @click="$emit('inspect','support',selected.id,difference.id)">
              <CircleAlert :size="17" aria-hidden="true"/>
              {{ selected.signal.kind === 'unexpected-lab' ? t('Inspect unexpected lab result','Conferir resultado inesperado do laboratório') :
                t('Compare expected and observed values','Comparar o esperado com o observado') }}
              <ArrowRight :size="16" aria-hidden="true"/>
            </button>
          </div>
          <p v-if="!run">{{ t('No delivery yet.', 'Ainda não há entrega.') }}
            {{ selected?.expected?.map(kind => evidenceType(kind).label).join(' · ') }}</p>
          <CaptureExpiry v-else-if="expired" :item="expired" />
          <p v-else-if="!checked" class="trace-warn"><CircleAlert :size="17"/>{{ t('The evidence cannot be verified for this run.', 'Não foi possível conferir as evidências desta execução.') }}</p>
          <template v-else>
            <button v-if="delivery?.diagram && delivery.diagram.criterion === selected?.id" type="button" class="icon trace-row"
              :disabled="disabled" @click="$emit('inspect','diagram',selected.id)">
              <Waypoints :size="18" />
              <span>{{ delivery.diagram.title }}<small>{{ t('Diagram · agent explanation','Diagrama · explicação do agente') }}</small></span>
              <ArrowRight :size="16"/>
            </button>
            <button v-if="linkedChecks" type="button" class="icon trace-row" :disabled="disabled" @click="$emit('inspect','checks',selected?.id)">
              <TestTube2 :size="18"/>
              <span>{{ t('Regression test','Teste de regressão') }}<small>{{ linkedChecks.module }} ·
                {{ plan.kubernetes ? t('Separate Kubernetes Jobs','Jobs separados no Kubernetes') : t('Isolated run','Execução isolada') }}</small></span>
              <b :class="linkedChecks.passed ? 'trace-ok':'trace-warn'">{{ linkedChecks.original ? (linkedChecks.passed ? t('Passed twice','Passou nas duas') : t('Passed → Failed','Passou → Falhou')) :
                linkedChecks.passed ? t('Failed → Passed','Falhou → Passou') : t('Failed twice','Falhou nas duas') }}</b><ArrowRight :size="16"/>
            </button>
            <button type="button" class="icon trace-row" :disabled="disabled"
              @click="$emit('inspect',selected?.passage?'passage':'result',selected?.id)">
              <component :is="run.codeChange ? CodeXml : FileText" :size="18" />
              <span>{{ run.codeChange ? t('View proposed changes','Ver alterações propostas') :
                selected?.passage ? t('Read linked passage','Ler trecho relacionado') : t('Read the full result','Ler o resultado completo') }}
                <small>{{ selected?.passage ? t('Linked to this criterion','Vinculado ao critério') : t('Agent delivery · entire task','Entrega do agente · tarefa inteira') }}</small>
              </span><ArrowRight :size="16"/>
            </button>
            <a v-for="file in files" :key="file.path" :href="file.url" class="trace-row" target="_blank" rel="noopener noreferrer" :title="external">
              <GitBranch :size="18"/><span>{{ t('Original file','Arquivo original') }}<small>{{ file.path }}</small></span><ExternalLink :size="16"/></a>
            <h4 v-if="items.length">{{ t('Attachments for ','Anexos de ') + selected.id }}</h4>
            <button v-for="item in items" :key="item.id" type="button" class="icon trace-row" :disabled="disabled"
              @click="$emit('inspect','support',selected.id,item.id)">
              <component :is="evidenceLink(item.content.kind) ? Link2 : evidenceType(item.content.kind).icon" :size="18" aria-hidden="true"/>
              <span>{{ item.title }}
                <small>{{ item.runner ? 'Evidence Runner' : t('Owner attachment','Anexo do responsável') }} · {{ when(item.at) }} ·
                  {{ evidenceLink(item.content.kind) ? linkLabel(item.content.kind) + t(' · Unverified link',' · Link sem verificação') : evidenceType(item.content.kind).label }}
                </small>
                <CaptureExpiry :item="item" />
              </span>
              <span v-if="preview && item.id === preview && unavailable !== item.id" class="trace-pair" aria-hidden="true">
                <img v-for="side in ['before','after']" :key="side" alt="" :src="captureUrl(side)" loading="lazy"
                  @error="unavailable = item.id"/>
              </span>
              <ArrowRight :size="16"/>
            </button>
            <h4 v-if="followups.length">{{ t('Tests from the conversation', 'Testes da conversa') }}</h4>
            <button v-for="test in followups" :key="test.id" type="button" class="icon trace-row" :disabled="disabled"
              aria-haspopup="dialog" @click="$emit('inspect','followup',selected.id,test.id)">
              <TestTube2 :size="18"/><span>{{ test.title || t('Test request', 'Pedido de teste') }}
                <small>{{ runnerLabel(test.runner) }} · {{ testState(test).text }} · {{ when(test.finished || test.created) }}</small></span>
              <ArrowRight :size="16"/>
            </button>
            <p v-if="!items.length && !followups.length && selected && !linkedChecks && !selected.passage">{{ t('No separate evidence linked to this criterion.', 'Nenhum anexo ou trecho específico para este critério.') }}</p>
          </template>
        </template>
        <template v-else>
          <p v-if="stale" class="trace-warn">
            <CircleAlert :size="17"/>{{ t('The saved assessment cannot be linked to the current evidence.', 'O parecer salvo não foi vinculado às evidências atuais.') }}</p>
          <div class="trace-banner"><div class="trace-source-icon"><ClipboardCheck :size="24"/></div>
            <div><small>{{ t('Responsible for this task','Responsável pela tarefa') }} · {{ spec.requestedBy }}</small><h4>{{ assessment }}</h4></div>
          </div>
          <p v-if="decision">{{ decision.comment }}</p>
          <p v-else>{{ t('The task owner reviews the whole delivery.','O responsável avalia a entrega como um todo.') }}</p>
          <p v-if="decision && !stale" class="trace-ok"><CheckCheck :size="18"/>
            {{ t('This review covers the current evidence.', 'O parecer abrange as evidências atuais.') }}</p>
          <a v-if="checked" class="trace-row" :href="href('evidence')"><FileSearch :size="18"/>{{ t('Review the evidence','Conferir evidências') }}<ArrowRight :size="16"/></a>
        </template>
      </article>
    </div>
  </section>
</template>
