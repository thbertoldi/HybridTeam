<script setup>
import { ArrowUpRight, CircleAlert, CircleCheck, FlaskConical } from 'lucide-vue-next'
import { t } from './locale.js'
import { when } from './shared.js'
import { byPriority, runnerLabel, scores, testState } from './followupState.js'

defineProps({ records: Object, disabled: Boolean, compact: Boolean })
defineEmits(['inspect'])
</script>

<template>
  <section class="extra-checks" :class="{ compact }">
    <h3><FlaskConical :size="17"/>{{ t('Additional tests', 'Testes adicionais') }}</h3>
    <div v-if="records.items.length" class="extra-scroll">
      <button type="button" v-for="row in byPriority(records.items)" :key="row.id" class="icon extra-row"
        :disabled="disabled" :data-tone="testState(row).tone" aria-haspopup="dialog" @click="$emit('inspect',row)">
        <span>{{ row.criterion }} · {{ row.title || t('Test request', 'Pedido de teste') }}
          <small v-if="row.title">{{ runnerLabel(row.runner) }} · {{ when(row.created) }}
            <template v-if="row.observation"> · {{ t('Scenarios passed','Cenários que passaram') }} ·
              {{ scores(row.observation).map(s => s.label + ' ' + s.count).join(' → ') }}
            </template>
          </small>
        </span>
        <b><component :is="testState(row).tone==='pass' ? CircleCheck : testState(row).tone==='neutral' ? FlaskConical : CircleAlert"
          :size="16"/>{{ testState(row).text }}</b>
        <ArrowUpRight :size="16"/>
      </button>
    </div>
    <details v-if="!compact && records.previous?.length">
      <summary>{{ t('Earlier evidence revisions','Revisões anteriores das evidências') }} · {{ records.previous.length }}</summary>
      <p>{{ t('Excluded from the current decision.','Estes testes ficaram fora da avaliação atual.') }}</p>
      <p v-for="row in records.previous" :key="row.id">{{ row.criterion }} · {{ row.title || t('Test request', 'Pedido de teste') }}
        <template v-if="row.title"> · {{ runnerLabel(row.runner) }}</template> · {{ testState(row).text }}</p>
    </details>
  </section>
</template>

<style scoped>
.extra-checks {margin:0 var(--pad) 17px;line-height:1.4;overflow-wrap:anywhere}
.extra-checks.compact {margin:0}
.extra-checks h3 {display:flex;gap:8px;align-items:center;font-size:.94rem;margin:0 0 6px}
.extra-scroll {max-height:26dvh;overflow:auto;scrollbar-width:thin;padding:3px;display:grid;gap:4px}
.extra-checks button.icon.extra-row {
  display:grid;grid-template-columns:minmax(0,1fr) auto auto;
  align-items:center;text-align:left;line-height:1.4;gap:7px 12px;font-size:.91rem;
  font-weight:570;width:100%;min-height:49px;height:auto;padding:11px 13px;border-radius:12px;
  color:var(--ink);background:var(--subtle);white-space:normal;
}
.extra-row b {font-size:.83rem;font-weight:640;display:flex;gap:6px;align-items:center;color:var(--muted)}
.extra-row[data-tone="failure"] b {color:var(--danger)}
.extra-row[data-tone="warning"] b {color:var(--warning)}
.extra-row[data-tone="pass"] b {color:var(--success)}
.extra-checks button.icon.extra-row:hover {box-shadow:inset 0 0 0 1px var(--accent)}
.extra-row>svg {color:var(--accent)}
.extra-checks :is(p,summary){color:var(--muted);font-size:.9rem;padding:8px}
.extra-checks summary {cursor:pointer}
.extra-row span {min-width:0;overflow-wrap:anywhere}
.extra-row small {display:block;margin-top:4px;color:var(--muted);font-size:.83rem;font-weight:510}
@container (max-width:960px) {
  .extra-checks button.icon.extra-row {grid-template-columns:minmax(0,1fr) auto}
  .extra-row b {grid-column:1}
  .extra-row>svg {grid-column:2;grid-row:1/3}
}
</style>
