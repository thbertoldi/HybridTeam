<script setup>
import { computed } from 'vue'
import { BookOpen, BookmarkCheck, ChevronDown, CircleCheck, Fingerprint, Send } from 'lucide-vue-next'
import { kindName } from './CurationDocuments.js'
import { t } from './locale.js'

const props = defineProps({ entry: Object, planned: Boolean, sent: Boolean, suggestion: Boolean, chosen: Boolean })
const state = computed(() => {
  if (props.sent) return t('Included in the recorded prompt', 'Incluída na mensagem enviada')
  if (props.planned) return t('Planned reference', 'Referência do plano')
  if (props.chosen) return t('Selected for the brief', 'Selecionada para a tarefa')
  return props.suggestion ? '' : t('Reference preview', 'Prévia da referência')
})
</script>

<template>
  <article class="reference" :class="{ suggestion, chosen, planned }" :aria-label="entry.title">
    <div class="reference-top">
      <span v-if="state" class="state">
        <component :is="sent ? Send : chosen ? CircleCheck : BookmarkCheck" :size="17" aria-hidden="true" />
        {{ state }}
      </span>
      <span>{{ kindName(entry.kind) }} · R{{ entry.revision }}</span>
    </div>
    <strong class="reference-title">{{ entry.title }}</strong>
    <slot name="match" />
    <p v-if="!suggestion && !sent" class="effect">
      {{ planned
        ? t('Running this plan sends the full reference to Codex as context. It grants no tools or permissions.',
          'A execução envia a referência completa ao Codex como contexto. A referência não concede acesso a ferramentas ou recursos.')
        : t('Selection alone sends nothing to Codex. Running the plan will share the full reference as context.',
          'Selecionar não envia nada ao Codex. Ao executar o plano, a referência completa será enviada como contexto.') }}
    </p>
    <dl class="bounds">
      <div v-if="entry.applies"><dt>{{ t('When to use', 'Quando usar') }}</dt><dd>{{ entry.applies }}</dd></div>
      <div v-if="entry.exception"><dt>{{ t('Limits', 'Limites') }}</dt><dd>{{ entry.exception }}</dd></div>
    </dl>
    <div class="reference-actions">
      <details :key="entry.digest" class="read" :open="!planned && !suggestion">
        <summary :aria-label="t('Read reference', 'Ler referência') + ' · ' + entry.title">
          <BookOpen :size="17" aria-hidden="true" />{{ t('Read reference', 'Ler referência') }}
          <ChevronDown class="chevron" :size="16" aria-hidden="true" />
        </summary>
        <p class="credit">{{ entry.name }} · {{ entry.version }}
          <template v-if="entry.reviewedBy"> · {{ t('Reviewed by', 'Revisão por') }} {{ entry.reviewedBy }}</template>
        </p>
        <div class="body" role="region" tabindex="0"
          :aria-label="t('Reference text', 'Texto da referência') + ' · ' + entry.title">{{ entry.body }}</div>
        <slot name="source" />
        <details v-if="!suggestion && entry.digest" class="identifier">
          <summary>
            <Fingerprint :size="16" aria-hidden="true" />{{ t('Revision identifier', 'Identificador da revisão') }}
            <ChevronDown class="chevron" :size="16" aria-hidden="true" />
          </summary>
          <code>{{ entry.digest }}</code>
        </details>
      </details>
      <slot />
    </div>
  </article>
</template>

<style scoped>
.reference {
  container-type: inline-size;
  border: 1px solid var(--line);
  border-radius: 14px;
  padding: 16px;
  background: var(--surface);
  color: var(--ink);
  font-size: .93rem;
  min-width: 0;
  overflow-wrap: anywhere;
  line-height: 1.5;
}
.reference.planned { margin-bottom: 16px; box-shadow: var(--shadow) }
.reference:not(.suggestion), .reference.chosen { border-inline-start: 3px solid var(--accent) }
.reference.chosen { background: color-mix(in srgb, var(--aqua) 26%, var(--surface)); border-inline-start-color: var(--success) }
.reference-top, .reference-top .state, .reference summary, .reference-actions {
  display: flex;
  align-items: center;
  gap: 7px;
}
.reference-top, .credit { font-size: .86rem; color: var(--muted) }
.reference-top { flex-wrap: wrap; justify-content: space-between; gap: 6px 12px }
.state { font-weight: 670; color: var(--accent) }
.chosen .state { color: var(--success) }
.reference-title { display: block; margin-top: 4px; font-size: 1.03rem; line-height: 1.35; letter-spacing: -.014em }
.effect { color: var(--muted); margin-top: 5px }
.bounds { display: grid; gap: 6px; margin: 12px 0 8px }
.bounds > div { display: grid; grid-template-columns: 7.5rem minmax(0, 1fr); gap: 6px }
.bounds dt { color: var(--muted); font-weight: 610 }
.bounds dd { margin: 0; white-space: pre-line }
.reference-actions { justify-content: space-between; flex-wrap: wrap; gap: 6px 14px }
.reference details { margin: 0; font-size: .91rem; min-width: 0 }
.reference .read { flex: 1 1 11rem }
.reference .read[open] { flex-basis: 100% }
.reference summary { color: var(--accent); width: fit-content; max-width: 100%; padding: 6px 0; list-style: none; min-height: 44px; border-radius: 8px }
.reference summary::-webkit-details-marker { display: none }
.reference summary:hover { text-decoration: underline; text-underline-offset: .2em }
.reference summary svg { margin: 0 }
.reference details[open] > summary .chevron { transform: scaleY(-1) }
.reference .body {
  margin-top: 9px;
  padding: 13px;
  background: var(--subtle);
  font-size: .94rem;
  line-height: 1.6;
  border-radius: 12px;
  max-height: min(38vh, 20rem);
  overflow: auto;
  white-space: pre-wrap;
  scrollbar-width: thin;
}
.reference .body:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px }
.reference code { font-size: .84rem; white-space: normal }
@container (max-width: 28rem) {
  .bounds > div { grid-template-columns: minmax(0, 1fr); gap: 1px }
  .reference-actions { align-items: stretch }
}
@media (prefers-reduced-motion: no-preference) {
  .reference { transition: border-color .15s, background-color .15s }
  .chevron { transition: transform .15s }
}
</style>
