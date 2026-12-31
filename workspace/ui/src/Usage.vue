<script setup>
import { computed, onMounted, ref } from 'vue'
import {
  ArrowDown, ArrowUpRight, ChartPie, ChevronDown, ChevronRight, CircleCheck, CircleDashed,
  ClipboardCheck, Clock3, Cpu, Database, FileQuestion, Info, Layers, ListFilter, MessageSquareDiff, MessageSquareText,
  RotateCw, Search, Server, Wrench, X,
} from 'lucide-vue-next'
import { api, taskLink, useAction, when } from './shared.js'
import { t } from './locale.js'
import Status from './Status.vue'
import UsageDesigns from './UsageDesigns.vue'
import UsageLearning from './UsageLearning.vue'

const receipts = ref(null)
const elicitation = ref([])
const designs = ref([])
const learning = ref(null)
const { busy, error, act } = useAction()
const query = ref(''), coverage = ref(''), model = ref(''), tool = ref('')
const evaluation = ref('')
const details = ref(null)
const guide = ref(false)
const allModels = ref(false), allTools = ref(false)
const number = computed(() => new Intl.NumberFormat(t('en', 'pt-BR')))
const measured = (value) => Number.isSafeInteger(value) && value >= 0
const count = (value) => value == null ? t('Missing', 'Ausente') : number.value.format(value)
const runs = (n) => count(n) + ' ' + (n === 1 ? t('run', 'execução') : t('runs', 'execuções'))
const calls = (n) => count(n) + ' ' + (n === 1 ? t('call', 'chamada') : t('calls', 'chamadas'))
const known = (value) => value && value !== 'unknown'
const named = (value) => known(value) ? value : t('Unknown', 'Desconhecido')
const openAI = ['OpenAI-compatible API', 'API compatível com OpenAI']
const apiLabel = (provider) => provider === 'OpenAI' ? t(...openAI) : named(provider)
const requestedLabel = computed(() => t('Requested · routing unverified', 'Solicitado · rota não confirmada'))
const pair = (run) => JSON.stringify([run.provider, run.model])
const levels = computed(() => ({
  Complete: t('Complete', 'Completa'), Partial: t('Partial', 'Parcial'), Unreported: t('Unreported', 'Sem dados'),
}))
const level = (run) => ['Complete', 'Partial', 'Unreported'][Number(run.inputTokens == null) + Number(run.outputTokens == null)]
const outcomes = computed(() => ({
  accepted: t('Accepted', 'Aceita'), 'needs-work': t('Needs work', 'Ajustes solicitados'), unreported: t('No verdict', 'Sem avaliação'),
}))
const icons = { accepted: CircleCheck, 'needs-work': MessageSquareDiff, unreported: CircleDashed }
const outcome = (run) => ['accepted', 'needs-work'].includes(run.evaluation) ? run.evaluation : 'unreported'
function elapsed(ms) {
  if (ms == null) return t('Unknown', 'Desconhecido')
  return ms < 1000 ? count(ms) + ' ms' : count(ms / 1000) + ' s'
}

function jobReadings(k) {
  if (!measured(k?.jobs) || !k.jobs) return null
  const coverage = n => measured(n) && n <= k.jobs ? count(n) + '/' + count(k.jobs) : null
  const timed = coverage(k.timedJobs)
  const duration = timed && k.timedJobs && measured(k.jobMs) ? elapsed(k.jobMs) : null
  return {
    jobs: count(k.jobs) + (k.jobs === 1 ? ' Job' : ' Jobs'),
    duration, partial: duration && k.timedJobs < k.jobs ? timed : null,
    cleaned: coverage(k.cleanedJobs), complete: k.cleanedJobs === k.jobs,
  }
}

function modelUsage(row) {
  const k = row.kubernetes
  if (!measured(k?.jobs) || !k.jobs || typeof k.modelAttempted !== 'boolean') return null
  const sampled = Number(measured(row.inputTokens)) + Number(measured(row.outputTokens))
  const expected = k.modelAttempted ? ['unreported', 'partial', 'complete'][sampled] :
    sampled ? null : 'not-attempted'
  return expected === k.usageStatus ? expected : null
}
const reconcile = run => ['Succeeded', 'Failed'].includes(run.phase) &&
  ['partial', 'unreported'].includes(run.modelUsage)
const modelStatuses = computed(() => ({
  'not-attempted': t('Model call not attempted', 'Sem tentativa de chamada'),
  unreported: t('Call attempted · tokens missing', 'Chamada tentada · tokens ausentes'),
  partial: t('Call attempted · partial count', 'Chamada tentada · contagem parcial'),
  complete: t('Input and output reported', 'Entrada e saída informadas'),
}))

// Only reported counts contribute. A cache reading is a subset of the same input.
function readings(row) {
  const inputTokens = measured(row.inputTokens) ? row.inputTokens : null
  return {
    ...row, inputTokens, cluster: jobReadings(row.kubernetes), modelUsage: modelUsage(row),
    outputTokens: measured(row.outputTokens) ? row.outputTokens : null,
    cachedInputTokens: inputTokens != null && measured(row.cachedInputTokens) && row.cachedInputTokens <= inputTokens
      ? row.cachedInputTokens : null,
  }
}

const timing = computed(() => {
  const times = receipts.value.map((row) => row.durationMs).filter(measured).sort((a, b) => a - b)
  const n = times.length
  if (!n) return { known: 0 }
  const middle = Math.floor(n / 2)
  return {
    known: n,
    median: n % 2 ? times[middle] : (times[middle - 1] + times[middle]) / 2,
    p95: times[Math.ceil(n * .95) - 1],
  }
})

function refresh() {
  act(async () => {
    const result = await api('usage')
    if (!Array.isArray(result.receipts) || !Array.isArray(result.elicitation ?? []) ||
        !Array.isArray(result.designs ?? []) || !Array.isArray(result.learning ?? [])) {
      throw Error('Invalid usage response')
    }
    const next = result.receipts.map(readings)
    const turns = result.elicitation?.map(readings) ?? []
    const proposals = result.designs?.map(readings) ?? []
    learning.value = result.learning?.map(readings) ?? null
    designs.value = proposals
    elicitation.value = turns
    receipts.value = next
    if (model.value && !overview.value.models.some((row) => row.key === model.value)) model.value = ''
    if (tool.value && !overview.value.tools.some((row) => row.name === tool.value)) tool.value = ''
  })
}
onMounted(refresh)

// A direction stays missing until at least one receipt supplies it, including an explicit zero.
function totals(runs) {
  function sum(key) {
    const values = runs.map((run) => run[key]).filter((v) => v != null)
    return values.length ? values.reduce((a, b) => a + b, 0) : null
  }
  const input = sum('inputTokens'), output = sum('outputTokens')
  return {
    input, output, total: input == null && output == null ? null : (input ?? 0) + (output ?? 0),
    cached: sum('cachedInputTokens'), cacheRuns: runs.filter(run => run.cachedInputTokens != null).length,
  }
}

const learningUsage = computed(() => totals(learning.value))
const designUsage = computed(() => totals(designs.value))
const intake = computed(() => ({
  ...totals(elicitation.value), partial: elicitation.value.some(turn => level(turn) !== 'Complete'),
}))
const overview = computed(() => {
  const groups = new Map(), tools = new Map()
  const counts = { Complete: 0, Partial: 0, Unreported: 0 }
  const evaluations = { accepted: 0, 'needs-work': 0, unreported: 0 }
  let events = 0, runsWithTools = 0
  for (const run of receipts.value) {
    counts[level(run)]++
    evaluations[outcome(run)]++
    const key = pair(run)
    if (!groups.has(key)) groups.set(key, [])
    groups.get(key).push(run)
    if (run.tools.length) runsWithTools++
    for (const { name, count } of run.tools) {
      events += count
      tools.set(name, (tools.get(name) || 0) + count)
    }
  }
  const models = Array.from(groups, ([key, runs]) => ({
    key, provider: runs[0].provider, name: runs[0].model,
    requested: runs.filter(run => run.modelSource === 'requested').length, runs: runs.length, ...totals(runs),
  })).sort((a, b) => (b.total ?? -1) - (a.total ?? -1))
  return {
    ...totals(receipts.value), counts, models, runsWithTools, events, evaluations,
    tools: Array.from(tools, ([name, calls]) => ({ name, calls })).sort((a, b) => b.calls - a.calls),
    incomplete: counts.Partial + counts.Unreported,
    reconcile: receipts.value.filter(reconcile).length,
    percent: Math.floor(100 * counts.Complete / (receipts.value.length || 1)),
  }
})
const share = (amount, total) => (total ? 100 * amount / total : 0) + '%'
const modelLabel = (row) => apiLabel(row.provider) + ' · ' + named(row.name)
const selectedModel = computed(() => {
  const group = overview.value.models.find(row => row.key === model.value)
  return group ? modelLabel(group) : null
})
const filtered = computed(() => {
  const text = query.value.trim().toLowerCase()
  return receipts.value.filter((run) => {
    if (evaluation.value && outcome(run) !== evaluation.value) return false
    if (model.value && pair(run) !== model.value) return false
    if (tool.value && !run.tools.some((event) => event.name === tool.value)) return false
    if (coverage.value === 'Reconcile') return reconcile(run) && matchesText(run, text)
    if (coverage.value === 'Incomplete' && level(run) === 'Complete') return false
    if (coverage.value && coverage.value !== 'Incomplete' && coverage.value !== level(run)) return false
    return matchesText(run, text)
  })
})
function matchesText(run, text) {
    return !text || [run.task, run.agent, run.provider, run.model, ...(run.provider === 'OpenAI' ? openAI : []), ...run.tools.map((t) => t.name)]
      .some((value) => value?.toLowerCase().includes(text))
}
const hasFilters = computed(() => Boolean(query.value || coverage.value || model.value || tool.value || evaluation.value))
const selection = computed(() => totals(filtered.value))
const reviewLabel = computed(() => {
  const n = overview.value.incomplete
  if (n === 1) return t('Review 1 incomplete run', 'Ver 1 execução com dados incompletos')
  return t('Review ' + count(n) + ' incomplete runs', 'Ver ' + count(n) + ' execuções com dados incompletos')
})

function showRuns(selection = {}) {
  query.value = ''
  model.value = selection.model || ''
  tool.value = selection.tool || ''
  evaluation.value = selection.evaluation || ''
  coverage.value = selection.coverage || ''
  details.value.focus()
  details.value.scrollIntoView({ block: 'start' })
}
</script>

<template>
  <div class="usage">
    <header class="page-title">
      <h1>{{ t('Usage metrics', 'Consumo') }}</h1>
      <div class="actions">
        <button class="text-btn" :aria-expanded="guide" aria-controls="usage-guide" @click="guide = !guide">
          <Info :size="16" aria-hidden="true" />{{ t('Sources and calculations', 'Fontes e cálculos') }}
        </button>
        <a class="text-link" href="/api/metrics" target="_blank" rel="noopener">
          {{ t('Raw Prometheus', 'Dados do Prometheus') }} <ArrowUpRight :size="15" aria-hidden="true" />
        </a>
        <button class="btn" :disabled="busy" @click="refresh">
          <RotateCw :size="16" aria-hidden="true" />{{ busy ? t('Refreshing…', 'Atualizando…') : t('Refresh', 'Atualizar') }}
        </button>
      </div>
    </header>
    <dl v-show="guide" id="usage-guide" class="panel guide">
      <div>
        <dt>{{ t('Project receipts', 'Recibos do projeto') }}</dt>
        <dd>{{ t('Totals cover retained executor runs, including failures. Filters apply to run details only. Tool counts record calls regardless of outcome.',
          'Os totais incluem as execuções registradas, mesmo com falha. Os filtros afetam só os detalhes. Cada chamada de ferramenta conta, mesmo se falhar.') }}</dd>
      </div>
      <div>
        <dt>{{ t('Tokens and cost', 'Tokens e custo') }}</dt>
        <dd>{{ t('We add reported inputs and outputs. Cached tokens are already in the input. Missing counts stay unknown. Receipts contain no rates or charges.',
          'Somamos as entradas e saídas informadas. O cache já faz parte da entrada. Valores ausentes ficam desconhecidos. Os recibos não informam tarifas nem cobranças.') }}</dd>
      </div>
      <div>
        <dt>{{ t('Agent and model', 'Agente e modelo') }}</dt>
        <dd>{{ t('The plan names the agent. The API label and requested model cannot confirm the host or actual route. Open a task to check the evidence and reviewer.',
          'O agente vem do plano. O nome da API e o modelo solicitado não confirmam a hospedagem nem a rota usada. Abra a tarefa para conferir as evidências e quem avaliou.') }}</dd>
      </div>
      <div>
        <dt>{{ t('Run time', 'Tempo de execução') }}</dt>
        <dd>{{ t('From dispatch to finish, including waits. Only measured runs count. The median is the midpoint. P95 is the first duration covering at least 95% of the sample.',
          'Do envio ao término, incluindo esperas. Só entram durações conhecidas. A mediana é o valor central. O P95 é a menor duração que abrange ao menos 95% da amostra.') }}</dd>
      </div>
      <div v-if="receipts?.some(run => run.cluster)">
        <dt>Kubernetes</dt>
        <dd>{{ t('Cumulative time sums measured Job intervals, even when they overlap. Cleanup counts confirmed removals. CPU usage and billing require separate measurements.',
          'O tempo acumulado soma os intervalos medidos dos Jobs, mesmo quando se sobrepõem. A limpeza conta remoções confirmadas. Uso de CPU e cobrança exigem medições próprias.') }}</dd>
      </div>
    </dl>
    <p v-if="error" class="error" role="alert">
      {{ t('Could not load usage metrics.', 'Não foi possível carregar o consumo.') }}
      {{ receipts ? t('Showing the last successful snapshot.', 'Exibindo a última consulta bem-sucedida.') : '' }}
      <button class="text-btn" :disabled="busy" @click="refresh">{{ t('Try again', 'Tentar novamente') }}</button>
    </p>
    <p v-if="!receipts && busy" role="status">{{ t('Loading executor receipts…', 'Carregando recibos de execução…') }}</p>
    <div v-else-if="receipts && !receipts.length" class="panel empty-usage">
      <h2><FileQuestion :size="20" aria-hidden="true" />{{ t('No executor receipts yet', 'Ainda não há recibos de execução') }}</h2>
      <p>{{ t('Executor totals appear when this project retains a run.', 'Os totais do executor aparecem quando o projeto registra uma execução.') }}</p>
      <a class="text-link" href="#/studio">{{ t('Open Task studio', 'Abrir tarefas') }} <ChevronRight :size="16" aria-hidden="true" /></a>
    </div>
    <div v-else-if="receipts" class="summary">
      <section class="panel tokens">
        <div class="heading">
          <h2><Layers :size="19" aria-hidden="true" />{{ t('Executor tokens', 'Tokens do executor') }}</h2>
          <small>{{ runs(receipts.length) }}</small>
        </div>
        <div class="headline">
          <strong class="total">{{ overview.total == null ? t('Not reported', 'Sem dados') : count(overview.total) }}</strong>
          <span v-if="overview.incomplete && overview.total != null" class="partial">{{ t('Partial total', 'Total parcial') }}</span>
        </div>
        <div class="bar" aria-hidden="true">
          <i :style="{ width: share(overview.input, overview.total) }"></i>
          <i :style="{ width: share(overview.output, overview.total) }"></i>
        </div>
        <div class="legend">
          <span>{{ t('Input', 'Entrada') }} <b>{{ count(overview.input) }}</b></span>
          <span>{{ t('Output', 'Saída') }} <b>{{ count(overview.output) }}</b></span>
        </div>
        <div class="context">
          <span><Database :size="15" aria-hidden="true" />
            <template v-if="overview.cacheRuns">
              {{ t('Cache in input', 'Cache na entrada') }} <b>{{ count(overview.cached) }}</b>
              · {{ t('reported in', 'informado em') }} {{ count(overview.cacheRuns) }} {{ t('of', 'de') }} {{ runs(receipts.length) }}
            </template>
            <template v-else>{{ t('Cache not reported', 'Cache não informado') }}</template>
          </span>
          <span>{{ t('Cost unknown', 'Custo desconhecido') }}</span>
        </div>
      </section>
      <section class="panel verdicts">
        <h2><ClipboardCheck :size="19" aria-hidden="true" />{{ t('Owner evaluation', 'Avaliação do responsável') }}</h2>
        <div class="choices">
          <button v-for="(title, key) in outcomes" :key="key" class="verdict"
            :aria-pressed="evaluation === key" aria-controls="runs"
            :disabled="!overview.evaluations[key] && evaluation !== key"
            @click="showRuns({ evaluation: evaluation === key ? '' : key })">
            <component :is="icons[key]" :class="key" :size="18" aria-hidden="true" />
            {{ title }} <b>{{ count(overview.evaluations[key]) }}</b>
            <ChevronRight :size="16" aria-hidden="true" />
          </button>
        </div>
        <small>{{ t('Only the current delivery review counts. Completion alone leaves the verdict open.',
          'Só vale a avaliação da versão atual. Concluir a execução não implica aceitar a entrega.') }}</small>
      </section>
      <section class="panel inventory">
        <h2><Cpu :size="19" aria-hidden="true" />{{ t('API and model', 'API e modelo') }}</h2>
        <div class="breakdown columns" aria-hidden="true">
          <span>{{ t('Receipt labels', 'Nomes no recibo') }}</span><span>{{ t('Runs', 'Execuções') }}</span>
          <span>{{ t('Input', 'Entrada') }}</span><span>{{ t('Output', 'Saída') }}</span>
        </div>
        <button v-for="row in allModels ? overview.models : overview.models.slice(0, 3)" :key="row.key"
          class="breakdown model-row" aria-controls="runs" :aria-pressed="model === row.key"
          :aria-description="t('Filter run details by this provider and model', 'Filtrar as execuções por API e modelo')"
          @click="showRuns({ model: model === row.key ? '' : row.key })">
          <span class="pair">
            <b>{{ apiLabel(row.provider) }}</b>
            <small>{{ named(row.name) }}</small>
            <small v-if="row.requested" class="requested">
              {{ requestedLabel }}<template v-if="row.requested !== row.runs"> ({{ count(row.requested) }} {{ t('of', 'de') }} {{ count(row.runs) }})</template>
            </small>
          </span>
          <span><small>{{ t('Runs', 'Execuções') }} </small>{{ count(row.runs) }}</span>
          <span><small>{{ t('Input', 'Entrada') }} </small>{{ count(row.input) }}</span>
          <span><small>{{ t('Output', 'Saída') }} </small>{{ count(row.output) }}</span>
          <ChevronRight :size="16" aria-hidden="true" />
          <span class="bar" aria-hidden="true">
            <i :style="{ width: share(row.input, overview.total) }"></i>
            <i :style="{ width: share(row.output, overview.total) }"></i>
          </span>
        </button>
        <button v-if="overview.models.length > 3" class="text-btn more" :aria-expanded="allModels" @click="allModels = !allModels">
          {{ allModels ? t('Show fewer models', 'Mostrar menos modelos') : t('All models', 'Todos os modelos') + ' (' + count(overview.models.length) + ')' }}
          <ChevronDown :size="16" aria-hidden="true" />
        </button>
        <div class="events">
          <div class="heading">
            <h2><Wrench :size="18" aria-hidden="true" />{{ t('Tool events', 'Ferramentas') }}</h2>
            <small v-if="overview.events">{{ calls(overview.events) }} {{ t('in', 'em') }} {{ runs(overview.runsWithTools) }}</small>
          </div>
          <small v-if="!overview.events">{{ t('No tool calls were recorded.', 'Nenhuma chamada registrada.') }}</small>
          <button v-for="event in allTools ? overview.tools : overview.tools.slice(0, 3)" :key="event.name"
            class="tool" aria-controls="runs" :aria-pressed="tool === event.name"
            :aria-label="t('Show runs with ', 'Ver execuções com ') + named(event.name) + ', ' + calls(event.calls)"
            @click="showRuns({ tool: tool === event.name ? '' : event.name })">
            <span>{{ named(event.name) }}</span><b>{{ count(event.calls) }}</b>
            <ChevronRight :size="16" aria-hidden="true" />
          </button>
          <button v-if="overview.tools.length > 3" class="text-btn more" :aria-expanded="allTools" @click="allTools = !allTools">
            {{ allTools ? t('Show fewer tools', 'Mostrar menos ferramentas') : t('All tools', 'Todas as ferramentas') + ' (' + count(overview.tools.length) + ')' }}
            <ChevronDown :size="16" aria-hidden="true" />
          </button>
        </div>
      </section>
      <div class="panel readings">
        <section class="coverage">
          <h2><ChartPie :size="19" aria-hidden="true" />{{ t('Token coverage', 'Cobertura de tokens') }}</h2>
          <div class="coverage-body">
            <div class="ring" aria-hidden="true">
              <svg viewBox="0 0 40 40">
                <circle cx="20" cy="20" r="17" />
                <circle cx="20" cy="20" r="17" pathLength="100"
                  :stroke-dasharray="overview.incomplete ? overview.percent + ' 100' : 'none'" />
              </svg>
              <b>{{ overview.percent }}%</b>
            </div>
            <dl>
              <div v-for="(title, key) in levels" :key="key">
                <dt>{{ title }}</dt><dd>{{ count(overview.counts[key]) }}</dd>
              </div>
            </dl>
          </div>
          <small>{{ t('Complete runs report both input and output, including zeros.', 'Cobertura completa exige entrada e saída informadas. Zero é válido.') }}</small>
          <button v-if="overview.incomplete" class="text-btn review" aria-controls="runs"
            @click="showRuns({ coverage: 'Incomplete' })">
            {{ reviewLabel }} <ArrowDown :size="15" aria-hidden="true" />
          </button>
        </section>
        <section class="timing">
          <h2><Clock3 :size="18" aria-hidden="true" />{{ t('Run time', 'Tempo de execução') }}</h2>
          <dl>
            <div><dt>{{ t('Median', 'Mediana') }}</dt><dd>{{ elapsed(timing.median) }}</dd></div>
            <div><dt><abbr :title="t('95th percentile', 'Percentil 95')">P95</abbr></dt><dd>{{ elapsed(timing.p95) }}</dd></div>
          </dl>
          <small>{{ t('Dispatch to finish', 'Do envio ao término') }} · {{ count(timing.known) }} {{ t('of', 'de') }} {{ count(receipts.length) }} {{ t('timed', 'com duração') }}</small>
        </section>
      </div>
    </div>
    <section v-if="elicitation.length" class="panel elicitation" aria-labelledby="elicitation-usage">
      <div class="heading">
        <h2 id="elicitation-usage"><MessageSquareText :size="19" aria-hidden="true" />
          {{ t('Elicitation tokens', 'Tokens de elicitação') }}
        </h2>
        <strong>{{ intake.total == null ? t('Not reported', 'Sem dados') : count(intake.total) }}</strong>
        <span v-if="intake.partial && intake.total != null" class="partial">{{ t('Partial total', 'Total parcial') }}</span>
      </div>
      <small>{{ t('Recorded clarification turns only. Executor, learning and Prometheus totals exclude these tokens.',
        'Só os turnos de elicitação registrados. Esses tokens ficam fora dos totais de execução, aprendizado e Prometheus.') }}</small>
      <div class="context">
        <span>{{ t('Input', 'Entrada') }} <b>{{ count(intake.input) }}</b></span>
        <span>{{ t('Cache in input', 'Cache na entrada') }} <b>{{ count(intake.cached) }}</b>
          <template v-if="intake.cacheRuns && intake.cacheRuns < elicitation.length">
            ({{ count(intake.cacheRuns) }} {{ t('of', 'de') }} {{ count(elicitation.length) }})
          </template>
        </span>
        <span>{{ t('Output', 'Saída') }} <b>{{ count(intake.output) }}</b></span>
      </div>
      <details>
        <summary>{{ t('Turns by task', 'Turnos por tarefa') }} ({{ count(elicitation.length) }})</summary>
        <div v-for="(row, index) in elicitation" :key="index" class="turn">
          <a v-if="known(row.task)" :href="taskLink(row.task)">{{ row.task }} <ArrowUpRight :size="14" aria-hidden="true" /></a>
          <span v-else>{{ t('Unknown task', 'Tarefa desconhecida') }}</span>
          <span>{{ t('Turn', 'Turno') }} {{ count(row.turn) }}
            <template v-if="row.result === 'question'"> · {{ t('Question', 'Pergunta') }}</template>
            <template v-else-if="row.result === 'draft'"> · {{ t('Proposed brief', 'Proposta de tarefa') }}</template>
          </span>
          <span>{{ t('Input', 'Entrada') }} <b>{{ count(row.inputTokens) }}</b></span>
          <span>Cache <b>{{ count(row.cachedInputTokens) }}</b></span>
          <span>{{ t('Output', 'Saída') }} <b>{{ count(row.outputTokens) }}</b></span>
        </div>
      </details>
    </section>
    <UsageDesigns v-if="designs.length" :rows="designs" :usage="designUsage" :count="count" />
    <UsageLearning v-if="learning" :rows="learning" :usage="learningUsage" :count="count" />
    <section v-if="receipts?.length" id="runs" aria-labelledby="run-details" class="panel runs">
      <div class="heading">
        <h2 id="run-details" ref="details" tabindex="-1">
          <ListFilter :size="19" aria-hidden="true" />{{ t('Run details', 'Detalhes das execuções') }}
        </h2>
        <small role="status">{{ count(filtered.length) }} {{ t('of', 'de') }} {{ runs(receipts.length) }}</small>
        <button v-if="hasFilters" class="text-btn" @click="showRuns()">
          <X :size="15" aria-hidden="true" />{{ t('Clear filters', 'Limpar filtros') }}
        </button>
      </div>
      <aside v-if="overview.reconcile" class="reconciliation">
        <FileQuestion :size="20" aria-hidden="true"/>
        <span>{{ t('Finished runs with an attempted model call and missing token counts. Check the provider statement before estimating cost.',
          'Execuções encerradas com tentativa de chamada e tokens sem medição. Confira a fatura do provedor antes de estimar o custo.') }}</span>
        <button class="text-btn" :aria-pressed="coverage==='Reconcile'"
          @click="showRuns({coverage: coverage==='Reconcile' ? '' : 'Reconcile'})">
          {{ t('Check usage', 'Conferir consumo') }} ({{ count(overview.reconcile) }})
        </button>
      </aside>
      <div class="tools" :class="{ 'no-tools': !overview.tools.length }">
        <label class="search">
          <Search :size="16" aria-hidden="true" />
          <input v-model="query" type="search" :aria-label="t('Search runs', 'Buscar execuções')"
            :placeholder="t('Search runs', 'Buscar execuções')"
            :aria-description="t('Search by task, agent, API label, model or tool', 'Busca por tarefa, agente, API, modelo ou ferramenta')" />
        </label>
        <select v-model="evaluation" :aria-label="t('Owner evaluation', 'Avaliação do responsável')">
          <option value="">{{ t('All evaluations', 'Avaliações') }}</option>
          <option v-for="(title, key) in outcomes" :key="key" :value="key">{{ title }}</option>
        </select>
        <select v-model="model" :aria-label="t('Provider and model', 'API e modelo')" :title="selectedModel">
          <option value="">{{ t('All models', 'Todos os modelos') }}</option>
          <option v-for="row in overview.models" :key="row.key" :value="row.key">{{ modelLabel(row) }}</option>
        </select>
        <select v-model="coverage" :aria-label="t('Token coverage', 'Cobertura de tokens')">
          <option value="">{{ t('All coverage', 'Cobertura') }}</option>
          <option value="Incomplete">{{ t('Incomplete', 'Incompleta') }}</option>
          <option v-if="overview.reconcile || coverage==='Reconcile'" value="Reconcile">{{ t('Check usage', 'Conferir consumo') }}</option>
          <option v-for="(title, key) in levels" :key="key" :value="key">{{ title }}</option>
        </select>
        <select v-if="overview.tools.length" v-model="tool" :aria-label="t('Tool', 'Ferramenta')" :title="tool ? named(tool) : null">
          <option value="">{{ t('All tools', 'Ferramentas') }}</option>
          <option v-for="event in overview.tools" :key="event.name" :value="event.name">{{ named(event.name) }}</option>
        </select>
      </div>
      <p v-if="!filtered.length" class="empty">{{ t('No runs match these filters.', 'Nenhuma execução corresponde aos filtros.') }}</p>
      <template v-else>
        <p v-if="hasFilters" class="selection">
          {{ t('Reported in selection', 'Dados informados na seleção') }} · {{ t('Input', 'Entrada') }}
          <b>{{ count(selection.input) }}</b> · {{ t('Output', 'Saída') }} <b>{{ count(selection.output) }}</b>
        </p>
        <table aria-labelledby="run-details">
          <thead>
            <tr>
              <th>{{ t('Task / agent', 'Tarefa / agente') }}</th><th>{{ t('API / model', 'API / modelo') }}</th>
              <th>{{ t('Input', 'Entrada') }}</th><th>{{ t('Output', 'Saída') }}</th><th>{{ t('Tool events', 'Ferramentas') }}</th>
              <th>{{ t('Time / review', 'Tempo / avaliação') }}</th><th>{{ t('Finished', 'Término') }}</th>
            </tr>
          </thead>
          <tbody v-for="(run, index) in filtered" :key="known(run.task) ? run.task : index">
            <tr :class="{ 'with-cluster': run.cluster }">
              <th :scope="run.cluster ? 'rowgroup' : 'row'">
                <a v-if="known(run.task)" :href="taskLink(run.task)">{{ run.task }}</a>
                <span v-else>{{ t('Unknown task', 'Tarefa desconhecida') }}</span>
                <small>{{ named(run.agent) }}</small>
              </th>
              <td>{{ apiLabel(run.provider) }}<small>{{ named(run.model) }}</small>
                <small v-if="run.modelSource === 'requested'" class="requested">{{ requestedLabel }}</small>
              </td>
              <td :class="{ missing: run.inputTokens == null }">
                <small class="mobile-label">{{ t('Input', 'Entrada') }}</small>{{ count(run.inputTokens) }}
                <small class="cache-count">{{ run.cachedInputTokens == null ? t('Cache unknown', 'Cache sem dados') : 'Cache ' + count(run.cachedInputTokens) }}</small>
              </td>
              <td :class="{ missing: run.outputTokens == null }">
                <small class="mobile-label">{{ t('Output', 'Saída') }}</small>{{ count(run.outputTokens) }}
              </td>
              <td>
                <small class="mobile-label">{{ t('Tool events', 'Ferramentas') }}</small>
                <span v-if="!run.tools.length">{{ t('None', 'Nenhuma') }}</span>
                <span v-for="event in run.tools" :key="event.name">{{ named(event.name) }} ×&nbsp;{{ count(event.count) }}</span>
              </td>
              <td>
                <small class="mobile-label">{{ t('Run time / review', 'Tempo / avaliação') }}</small>
                {{ elapsed(measured(run.durationMs) ? run.durationMs : null) }}
                <small :class="outcome(run)">{{ outcomes[outcome(run)] }}</small>
              </td>
              <td>
                <small class="mobile-label">{{ t('Finished', 'Término') }}</small>
                <time v-if="run.finishedAt" :datetime="run.finishedAt" :title="run.finishedAt">{{ when(run.finishedAt) }}</time>
                <span v-else>{{ t('Not recorded', 'Sem registro') }}</span>
                <Status :value="named(run.phase)" />
              </td>
            </tr>
            <tr v-if="run.cluster" class="job-row">
              <td colspan="7">
                <div class="job-usage">
                  <b><Server :size="16" aria-hidden="true" /> Kubernetes · {{ run.cluster.jobs }}</b>
                  <span v-if="run.cluster.duration">
                    {{ t('Cumulative time', 'Tempo acumulado') }} {{ run.cluster.duration }}
                    <template v-if="run.cluster.partial">({{ run.cluster.partial }} {{ t('timed', 'medidos') }})</template>
                  </span>
                  <span v-else>{{ t('Time unavailable', 'Tempo sem medição') }}</span>
                  <span v-if="run.modelUsage" class="model-usage">
                    <FileQuestion v-if="reconcile(run)" :size="15" aria-hidden="true"/>
                    {{ modelStatuses[run.modelUsage] }}
                  </span>
                  <span :class="run.cluster.complete ? 'accepted' : 'incomplete'">
                    <component :is="run.cluster.complete ? CircleCheck : CircleDashed" :size="15" aria-hidden="true" />
                    {{ t('Cleanup confirmed', 'Limpeza confirmada') }} {{ run.cluster.cleaned ?? t('Unknown', 'Sem dados') }}
                  </span>
                </div>
              </td>
            </tr>
          </tbody>
        </table>
      </template>
    </section>
  </div>
</template>

<style scoped src="./usage.css"></style>
<style scoped>
.elicitation h2 { margin-right: auto }
.elicitation .heading { margin-bottom: 4px }
.elicitation .context { justify-content: flex-start; gap: 8px 24px; font-size: .9rem }
.elicitation summary { color: var(--accent); min-height: 44px; padding-block: 12px }
.elicitation details { margin-bottom: -10px }
.turn { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(0, 1.3fr) repeat(3, minmax(0, 1fr)); gap: 8px 14px;
  border-top: 1px solid var(--line); align-items: center; overflow-wrap: anywhere; padding-block: 6px }
.turn a { font-weight: 620; padding-block: 12px; min-height: 44px }
@container (max-width: 800px) {
  .turn { grid-template-columns: repeat(3, minmax(0, 1fr)); padding-bottom: 16px }
  .turn > :nth-child(-n+2) { grid-column: 1 / -1 }
  .turn b { display: block }
}
</style>
