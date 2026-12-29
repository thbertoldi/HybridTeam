<script setup>
import { computed, onMounted, ref } from 'vue'
import { ArrowDown, ArrowUpRight, ChevronRight, RotateCw, Search, Wrench } from 'lucide-vue-next'
import { api, labels, taskLink, useAction, when } from './shared.js'

const receipts = ref(null)
const learning = ref([])
const { busy, error, act } = useAction()
const query = ref(''), coverage = ref(''), model = ref(''), tool = ref('')
const evaluation = ref('')
const details = ref(null)
const number = new Intl.NumberFormat('en')
const count = (value) => value == null ? 'Missing' : number.format(value)
const plural = (n, noun) => count(n) + ' ' + noun + (n === 1 ? '' : 's')
const apiLabel = (provider) => provider === 'OpenAI' ? 'OpenAI-compatible API' : provider
const pair = (run) => JSON.stringify([run.provider, run.model])
const levels = ['Complete', 'Partial', 'Unreported']
const level = (run) => levels[Number(run.inputTokens == null) + Number(run.outputTokens == null)]
const outcomes = { accepted: 'Accepted', 'needs-work': 'Needs work', unreported: 'No verdict' }
const outcome = (run) => ['accepted', 'needs-work'].includes(run.evaluation) ? run.evaluation : 'unreported'
const measured = (ms) => Number.isSafeInteger(ms) && ms >= 0
function elapsed(ms) {
  if (ms == null) return 'Unknown'
  if (ms < 1000) return number.format(ms) + ' ms'
  return number.format(ms / 1000) + ' s'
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
    if (!Array.isArray(result.receipts)) throw Error('Usage data is unavailable.')
    receipts.value = result.receipts
    learning.value = result.learning || []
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
    key, provider: runs[0].provider, name: runs[0].model, requested: runs.filter(run => run.modelSource === 'requested').length, runs: runs.length, ...totals(runs),
  })).sort((a, b) => (b.total ?? -1) - (a.total ?? -1))
  return {
    ...totals(receipts.value), counts, models, runsWithTools, events, evaluations,
    tools: Array.from(tools, ([name, calls]) => ({ name, calls })).sort((a, b) => b.calls - a.calls),
    incomplete: counts.Partial + counts.Unreported,
    percent: Math.floor(100 * counts.Complete / (receipts.value.length || 1)),
  }
})
const share = (amount, total) => (total ? 100 * amount / total : 0) + '%'
const filtered = computed(() => {
  const text = query.value.trim().toLowerCase()
  return receipts.value.filter((run) => {
    if (evaluation.value && outcome(run) !== evaluation.value) return false
    if (model.value && pair(run) !== model.value) return false
    if (tool.value && !run.tools.some((event) => event.name === tool.value)) return false
    if (coverage.value === 'Incomplete' && level(run) === 'Complete') return false
    if (coverage.value && coverage.value !== 'Incomplete' && coverage.value !== level(run)) return false
    return !text || [run.task, run.agent, apiLabel(run.provider), run.model, ...run.tools.map((t) => t.name)]
      .some((value) => value.toLowerCase().includes(text))
  })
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
      <h1>Usage metrics</h1>
      <div class="actions">
        <a class="text-link" href="/api/metrics" target="_blank" rel="noopener">
          Raw Prometheus <ArrowUpRight :size="15" />
        </a>
        <button class="btn" :disabled="busy" @click="refresh">
          <RotateCw :size="15" />{{ busy ? 'Refreshing…' : 'Refresh' }}
        </button>
      </div>
    </header>
    <p v-if="error" class="error" role="alert">
      {{ error }} {{ receipts ? 'Showing the last successful snapshot.' : '' }}
      <button class="text-btn" @click="refresh">Try again</button>
    </p>
    <details v-if="learning.length" class="panel">
      <summary>Learning calls · {{ learning.length }} outside the executor totals</summary>
      <p>Reported separately · {{ count(learningUsage.input) }} input · {{ count(learningUsage.output) }} output</p>
      <p v-for="row in learning" :key="row.task">
        <a :href="taskLink(row.task)">{{ row.delivery === 'document' ? 'Document' : 'Code change' }} · {{ when(row.deliveredAt) }}</a>
        · {{ row.state }} · {{ row.model }} requested ·
        {{ count(row.inputTokens) }} input · {{ count(row.outputTokens) }} output
      </p>
    </details>
    <p v-if="!receipts && busy" role="status">Loading executor receipts…</p>
    <div v-else-if="receipts && !receipts.length" class="panel empty-usage">
      <h2>No executor receipts yet</h2>
      <p>Usage appears when this project retains an executor run.</p>
      <a class="text-link" href="#/studio">Open Task studio <ChevronRight :size="16" /></a>
    </div>
    <template v-else-if="receipts">
      <div class="summary">
        <section class="panel tokens">
          <div class="heading">
            <h2>Reported tokens</h2>
            <small>{{ plural(receipts.length, 'retained executor run') }}</small>
          </div>
          <strong class="total">{{ overview.total == null ? 'Not reported' : count(overview.total) }}</strong>
          <div class="bar" aria-hidden="true">
            <i :style="{ width: share(overview.input, overview.total) }"></i>
            <i :style="{ width: share(overview.output, overview.total) }"></i>
          </div>
          <div class="legend">
            <span>Input <b>{{ count(overview.input) }}</b></span>
            <span>Output <b>{{ count(overview.output) }}</b></span>
          </div>
          <small v-if="overview.cacheRuns">
            Input includes {{ count(overview.cached) }} cached tokens · {{ overview.cacheRuns }} of {{ receipts.length }} runs reported cache usage
          </small>
          <h3>By provider and model</h3>
          <div class="breakdown columns" aria-hidden="true">
            <span>API label / model</span><span>Runs</span><span>Input</span><span>Output</span>
          </div>
          <button v-for="row in overview.models" :key="row.key" class="breakdown model-row"
            aria-controls="runs" aria-description="Filter run details by this provider and model"
            @click="showRuns({ model: row.key })">
            <span class="pair">
              <b>{{ apiLabel(row.provider) }}</b>
              <small>{{ row.name }}</small>
              <small v-if="row.requested">{{ row.requested }} requested · routing unverified</small>
            </span>
            <span><small>Runs </small>{{ count(row.runs) }}</span>
            <span><small>Input </small>{{ count(row.input) }}</span>
            <span><small>Output </small>{{ count(row.output) }}</span>
            <ChevronRight :size="15" aria-hidden="true" />
            <span class="bar" aria-hidden="true">
              <i :style="{ width: share(row.input, overview.total) }"></i>
              <i :style="{ width: share(row.output, overview.total) }"></i>
            </span>
          </button>
        </section>
        <section class="panel coverage">
          <h2>Token coverage</h2>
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
              <div v-for="key in levels" :key="key">
                <dt>{{ key }}</dt><dd>{{ count(overview.counts[key]) }}</dd>
              </div>
            </dl>
          </div>
          <small>Complete runs report both input and output, including zeros.</small>
          <button v-if="overview.incomplete" class="text-btn review" aria-controls="runs"
            @click="showRuns({ coverage: 'Incomplete' })">
            Review {{ plural(overview.incomplete, 'incomplete run') }} <ArrowDown :size="15" />
          </button>
        </section>
        <section class="panel events">
          <h2>Tool events</h2>
          <small v-if="overview.events">
            {{ plural(overview.events, 'call') }} in {{ plural(overview.runsWithTools, 'run') }}
          </small>
          <small v-else>No tool calls were recorded.</small>
          <button v-for="event in overview.tools" :key="event.name" aria-controls="runs"
            :aria-label="'Show runs with ' + event.name + ', ' + plural(event.calls, 'call')"
            @click="showRuns({ tool: event.name })">
            <Wrench :size="16" /><span>{{ event.name }}</span><b>{{ count(event.calls) }}</b>
            <ChevronRight :size="15" />
          </button>
        </section>
        <section class="panel delivery">
          <div class="timing">
            <div>
              <h2>Run time</h2>
              <small>Dispatch to finish · {{ timing.known }} of {{ receipts.length }} timed</small>
            </div>
            <dl>
              <div><dt>Median</dt><dd>{{ elapsed(timing.median) }}</dd></div>
              <div><dt><abbr title="95th percentile">P95</abbr></dt><dd>{{ elapsed(timing.p95) }}</dd></div>
            </dl>
          </div>
          <div class="verdicts">
            <h2>Owner evaluation</h2>
            <div class="choices">
              <button v-for="(title, key) in outcomes" :key="key" class="verdict"
                :aria-pressed="evaluation === key" aria-controls="runs"
                :disabled="!overview.evaluations[key] && evaluation !== key"
                @click="showRuns({ evaluation: evaluation === key ? '' : key })">
                {{ title }} <b>{{ count(overview.evaluations[key]) }}</b>
              </button>
            </div>
          </div>
        </section>
      </div>
      <section id="runs" aria-labelledby="run-details" class="runs">
        <div class="heading">
          <h2 id="run-details" ref="details" tabindex="-1">Run details</h2>
          <small role="status">{{ filtered.length }} of {{ plural(receipts.length, 'run') }}<template v-if="evaluation"> · {{ outcomes[evaluation] }}</template></small>
          <button v-if="query || coverage || model || tool || evaluation" class="text-btn" @click="showRuns()">Clear filters</button>
        </div>
        <div class="tools" :class="{ 'no-tools': !overview.tools.length }">
          <label class="search">
            <Search :size="16" />
            <input v-model="query" type="search" aria-label="Search runs" placeholder="Search runs"
              aria-description="Search by task, agent, API label, model or tool" />
          </label>
          <select v-model="model" aria-label="Provider and model">
            <option value="">All models</option>
            <option v-for="row in overview.models" :key="row.key" :value="row.key">{{ apiLabel(row.provider) }} · {{ row.name }}</option>
          </select>
          <select v-model="coverage" aria-label="Token coverage">
            <option value="">All coverage</option>
            <option>Incomplete</option>
            <option v-for="key in levels" :key="key">{{ key }}</option>
          </select>
          <select v-if="overview.tools.length" v-model="tool" aria-label="Tool">
            <option value="">All tools</option>
            <option v-for="event in overview.tools" :key="event.name">{{ event.name }}</option>
          </select>
        </div>
        <p v-if="!filtered.length" class="empty">No runs match these filters.</p>
        <table v-else aria-labelledby="run-details">
          <thead>
            <tr><th>Task / agent</th><th>API label / model</th><th>Input</th><th>Output</th><th>Tool events</th><th>Time / review</th><th>Finished</th></tr>
          </thead>
          <tbody>
            <tr v-for="run in filtered" :key="run.task">
              <th scope="row">
                <a :href="taskLink(run.task)" :title="run.task">{{ run.task }}</a>
                <small>{{ run.agent }}</small>
              </th>
              <td>{{ apiLabel(run.provider) }}<small>{{ run.model }}</small>
                <small v-if="run.modelSource === 'requested'">Requested · routing unverified</small>
              </td>
              <td :class="{ missing: run.inputTokens == null }">
                <small>Input</small>{{ count(run.inputTokens) }}
                <span v-if="run.cachedInputTokens != null" class="cache-count">{{ count(run.cachedInputTokens) }} cached</span>
              </td>
              <td :class="{ missing: run.outputTokens == null }"><small>Output</small>{{ count(run.outputTokens) }}</td>
              <td>
                <small>Tool events</small>
                <span v-if="!run.tools.length">None</span>
                <span v-for="event in run.tools" :key="event.name">{{ event.name }} ×&nbsp;{{ count(event.count) }}</span>
              </td>
              <td>
                <small class="mobile-label">Run time / review</small>
                {{ elapsed(measured(run.durationMs) ? run.durationMs : null) }}
                <small :class="outcome(run)">{{ outcomes[outcome(run)] }}</small>
              </td>
              <td>
                <small class="mobile-label">Finished</small>
                <time v-if="run.finishedAt" :datetime="run.finishedAt" :title="run.finishedAt">{{ when(run.finishedAt) }}</time>
                <span v-else>Not recorded</span>
                <small :class="{ failed: run.phase === 'Failed' }">{{ labels[run.phase] || run.phase }}</small>
              </td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>
  </div>
</template>

<style scoped src="./usage.css"></style>
