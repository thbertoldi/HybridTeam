<script setup>
import { computed } from 'vue'
import { ArrowUpRight, BookOpen, ChevronDown, FileCode2, FileText } from 'lucide-vue-next'
import { t } from './locale.js'
import { taskLink, when } from './shared.js'

const props = defineProps({ rows: Array, usage: Object, count: Function })
const partial = computed(() => props.rows.some(row => row.inputTokens == null || row.outputTokens == null))
const states = computed(() => ({
  ready: t('Ready', 'Pronto'),
  running: t('Running', 'Em andamento'),
  failed: t('Failed', 'Falhou'),
  abstained: t('No proposal', 'Sem proposta'),
  proposed: t('Proposal ready', 'Proposta pronta'),
  saved: t('Draft saved', 'Rascunho salvo'),
}))
</script>

<template>
  <details class="panel learning">
    <summary>
      <BookOpen :size="19" aria-hidden="true" />
      <b>{{ t('Learning calls', 'Turnos de aprendizado') }}</b>
      <span>{{ count(rows.length) }}</span>
      <small>{{ t('Outside executor totals and Prometheus', 'Fora dos totais do executor e do Prometheus') }}</small>
      <ChevronDown :size="18" aria-hidden="true" />
    </summary>
    <template v-if="rows.length">
      <div class="reading">
        <strong>{{ t('Reported tokens', 'Tokens informados') }}</strong>
        <span v-if="partial && usage.total != null" class="partial">{{ t('Partial total', 'Total parcial') }}</span>
        <span>{{ t('Input', 'Entrada') }} <b>{{ count(usage.input) }}</b></span>
        <span>{{ t('Cache in input', 'Cache na entrada') }} <b>{{ count(usage.cached) }}</b>
          <template v-if="usage.cacheRuns && usage.cacheRuns < rows.length">
            ({{ count(usage.cacheRuns) }} {{ t('of', 'de') }} {{ count(rows.length) }})
          </template>
        </span>
        <span>{{ t('Output', 'Saída') }} <b>{{ count(usage.output) }}</b></span>
      </div>
      <small>{{ t('Each turn uses a requested model. The actual route and cost are unknown. Dates refer to source deliveries.',
        'Cada turno registra o modelo solicitado. A rota e o custo são desconhecidos. As datas são das entregas de origem.') }}</small>
      <div v-for="row in rows" :key="row.task" class="turn">
        <a :href="taskLink(row.task)">
          <component :is="row.delivery === 'document' ? FileText : FileCode2" :size="17" aria-hidden="true" />
          <span>{{ row.delivery === 'document' ? t('Document', 'Documento') : t('Code change', 'Alteração de código') }}
            <small>{{ row.task }} · {{ row.deliveredAt ? when(row.deliveredAt) : t('No date', 'Sem data') }}</small>
          </span>
          <ArrowUpRight :size="15" aria-hidden="true" />
        </a>
        <div>{{ states[row.state] || t('Unknown', 'Desconhecido') }}
          <small>{{ t('Requested', 'Solicitado') }} · {{ row.model && row.model !== 'unknown' ? row.model : t('Unknown', 'Desconhecido') }}</small>
        </div>
        <span><small>{{ t('Input', 'Entrada') }}</small>{{ count(row.inputTokens) }}</span>
        <span><small>Cache</small>{{ count(row.cachedInputTokens) }}</span>
        <span><small>{{ t('Output', 'Saída') }}</small>{{ count(row.outputTokens) }}</span>
      </div>
    </template>
    <p v-else>{{ t('No verifiable learning calls yet.', 'Ainda não há turnos de aprendizado verificáveis.') }}</p>
  </details>
</template>

<style scoped>
.panel.learning { padding-block: 10px; }
summary, a, .reading { display: flex; align-items: center; gap: 10px; }
summary { min-height: 44px; flex-wrap: wrap; list-style: none; border-radius: 10px; }
summary::-webkit-details-marker { display: none; }
summary svg { color: var(--accent); }
summary svg:last-child { margin-left: auto; }
.learning[open] summary svg:last-child { transform: rotate(180deg); }
summary span { color: var(--accent); background: var(--accent-soft); padding: 3px 9px; border-radius: 12px; font-size: .83rem; font-weight: 680; }
.reading { flex-wrap: wrap; padding: 14px; gap: 8px 20px; background: var(--subtle); border-radius: 12px; margin: 8px 0; }
.reading, .turn { font-size: .88rem; }
.reading span { color: var(--muted); }
.reading .partial { color: var(--warning); font-weight: 640; }
.reading b { color: var(--ink); }
.turn {
  display: grid;
  grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr) repeat(3, minmax(0, .55fr));
  gap: 12px;
  align-items: center;
  border-top: 1px solid var(--line);
  padding: 12px 0;
  margin-top: 8px;
}
.turn > span { text-align: right; }
.turn small { display: block; font-weight: 450; }
a { font-weight: 640; min-height: 44px; }
.turn a span { min-width: 0; }
p { padding-block: 12px; }
@container (max-width: 780px) {
  summary { display: grid; grid-template-columns: auto 1fr auto auto; gap: 4px 10px; }
  summary small { grid-row: 2; grid-column: 2 / -1; }
  .turn { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .turn > span { text-align: left; }
  .turn > :is(a, div) { grid-column: 1 / -1; }
}
</style>
