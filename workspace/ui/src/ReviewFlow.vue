<script setup>
import { ArrowRight } from 'lucide-vue-next'
import { t } from './locale.js'

defineProps({ steps: Array, source: String })
</script>

<template>
  <figure class="review-flow">
    <figcaption>{{ t('Proposed flow · Not verified', 'Fluxo proposto · Sem comprovação') }}</figcaption>
    <ol :class="{ short: steps.length <= 4 }" :aria-label="t('Flow diagram', 'Diagrama do fluxo')">
      <li v-for="(step, i) in steps" :key="i">
        <ArrowRight v-if="i" :size="18" aria-hidden="true" />
        <span aria-hidden="true">{{ i + 1 }}</span>
        <bdi>{{ step }}</bdi>
      </li>
    </ol>
    <details>
      <summary>{{ t('Original text', 'Texto original') }}</summary>
      <pre>{{ source }}</pre>
    </details>
  </figure>
</template>

<style scoped>
.review-flow { container-type: inline-size; margin: 12px 0 }
figcaption { color: var(--muted); font-size: .88rem; font-weight: 620 }
ol { list-style: none; display: flex; flex-direction: column; gap: 20px; padding: 0; margin: 8px 0 }
li {
  position: relative; display: flex; align-items: center; gap: 8px; padding: 5px 11px;
  background: var(--subtle); border: 1px solid var(--line); border-radius: 12px;
  font-size: .94rem; font-weight: 600; line-height: 1.4; overflow-wrap: anywhere;
}
span {
  display: grid; place-items: center; flex: none; width: 1.5rem; height: 1.5rem;
  background: var(--surface); color: var(--accent); border-radius: 50%; font-size: .82rem;
}
svg { position: absolute; top: -20px; left: calc(50% - 9px); transform: rotate(90deg); color: var(--accent) }
details { margin: 0 }
summary { padding-block: 5px; color: var(--accent) }
pre { padding: 12px; border-radius: 10px; background: var(--paper) }
@container (min-width: 34rem) {
  ol.short { flex-direction: row; gap: 24px }
  .short li { min-width: 0; flex: 1; flex-direction: column; justify-content: center; text-align: center; padding-block: 9px }
  .short svg { top: calc(50% - 9px); left: -22px; transform: none }
}
</style>
