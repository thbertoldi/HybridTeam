<script setup>
import { computed } from 'vue'
import { ArrowUpRight, FlaskConical } from 'lucide-vue-next'
import { t } from './locale.js'
import { taskLink } from './shared.js'

const props = defineProps({ rows: Array, usage: Object, count: Function })
const incomplete = row => row.inputTokens == null || row.outputTokens == null
const partial = computed(() => props.rows.some(incomplete))
const unreported = computed(() => props.rows.some(row => ['failed', 'interrupted'].includes(row.state) && incomplete(row)))
const known = value => typeof value === 'string' && value.trim() && value !== 'unknown'
const states = computed(() => ({
  ready: t('Proposal ready', 'Proposta pronta'),
  running: t('Running', 'Em andamento'),
  failed: t('Failed', 'Falhou'),
  interrupted: t('Interrupted', 'Interrompida'),
}))
</script>

<template>
  <section class="panel designs" aria-labelledby="design-usage">
    <div class="heading">
      <h2 id="design-usage"><FlaskConical :size="19" aria-hidden="true" />
        {{ t('Test designer tokens', 'Tokens do agente de testes') }}
      </h2>
      <strong>{{ usage.total == null ? t('Not reported', 'Sem dados') : count(usage.total) }}</strong>
      <span v-if="partial && usage.total != null" class="partial">{{ t('Partial total', 'Total parcial') }}</span>
    </div>
    <small>{{ t('These calls propose checks for project tasks. Executor and learning totals exclude them.',
      'Estas chamadas propõem verificações para as tarefas do projeto. Seus tokens ficam fora dos totais de execução e aprendizado.') }}</small>
    <small v-if="unreported" class="notice">{{ t('Failed or interrupted calls may have used tokens that went unreported.',
      'Chamadas com falha ou interrompidas podem ter consumido tokens sem informar a quantidade.') }}</small>
    <div class="context">
      <span>{{ t('Input', 'Entrada') }} <b>{{ count(usage.input) }}</b></span>
      <span>{{ t('Cache in input', 'Cache na entrada') }} <b>{{ count(usage.cached) }}</b>
        <template v-if="usage.cacheRuns && usage.cacheRuns < rows.length">
          ({{ count(usage.cacheRuns) }} {{ t('of', 'de') }} {{ count(rows.length) }})
        </template>
      </span>
      <span>{{ t('Output', 'Saída') }} <b>{{ count(usage.output) }}</b></span>
    </div>
    <details>
      <summary>{{ t('Calls by task', 'Chamadas por tarefa') }} ({{ count(rows.length) }})</summary>
      <div v-for="(row, index) in rows" :key="index" class="turn">
        <a v-if="known(row.task)" :href="taskLink(row.task)">{{ row.task }} <ArrowUpRight :size="14" aria-hidden="true" /></a>
        <span v-else>{{ t('Unknown task', 'Tarefa desconhecida') }}</span>
        <div>{{ t('Call', 'Chamada') }} {{ count(row.turn) }} · {{ states[row.state] || t('Unknown', 'Desconhecida') }}
          <small>{{ t('Requested model', 'Modelo solicitado') }} · {{ known(row.model) ? row.model : t('Unknown', 'Desconhecido') }}</small>
        </div>
        <span>{{ t('Input', 'Entrada') }} <b>{{ count(row.inputTokens) }}</b></span>
        <span>Cache <b>{{ count(row.cachedInputTokens) }}</b></span>
        <span>{{ t('Output', 'Saída') }} <b>{{ count(row.outputTokens) }}</b></span>
      </div>
    </details>
  </section>
</template>

<style scoped>
.heading, h2, a, .context { display: flex; align-items: center; gap: 10px }
.heading { flex-wrap: wrap; margin-bottom: 4px }
.designs h2 { margin: 0 auto 0 0; font-size: 1.06rem }
h2 svg, summary { color: var(--accent) }
.partial { background: var(--warning-soft); border-radius: 12px; font-size: .8rem; font-weight: 640; padding: 4px 10px }
.partial, .notice { color: var(--warning) }
small { display: block; margin-top: 4px }
.context { flex-wrap: wrap; gap: 8px 24px; margin-top: 17px; padding-top: 13px; border-top: 1px solid var(--line);
  font-size: .9rem; color: var(--muted) }
b { color: var(--ink) }
details { margin-bottom: -10px }
summary { min-height: 44px; padding-block: 12px }
.turn { display: grid; grid-template-columns: minmax(0, 1.5fr) minmax(0, 1.6fr) repeat(3, minmax(0, 1fr));
  align-items: center; gap: 8px 14px; padding-block: 10px; border-top: 1px solid var(--line);
  font-size: .9rem; overflow-wrap: anywhere }
a { min-height: 44px; font-weight: 620; gap: 4px }
@container (max-width: 800px) {
  .turn { grid-template-columns: repeat(3, minmax(0, 1fr)); padding-bottom: 16px }
  .turn > :nth-child(-n+2) { grid-column: 1 / -1 }
  .turn b { display: block }
}
</style>
