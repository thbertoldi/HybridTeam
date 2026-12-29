<script setup>
import { computed } from 'vue'
import { ArrowUpRight, BookOpen, CirclePlus, CircleMinus, Info, Repeat2, Search } from 'lucide-vue-next'
import { taskLink } from './shared.js'
import { t } from './locale.js'
import ReviewedReference from './ReviewedReference.vue'

const props = defineProps({
  matches: Array, retrieval: Object, references: Array, selected: String, selectable: Boolean, busy: Boolean,
})
defineEmits(['choose'])

const offers = computed(() => (props.matches || []).map(match => ({
  ...match, entry: props.references?.find(r => r.digest === match.digest),
})).filter(offer => offer.entry))
const notice = computed(() => {
  const reason = props.retrieval?.reason
  if (props.retrieval?.degraded) {
    return ['service_unavailable', 'model_unavailable', 'not_configured'].includes(reason)
      ? t('Semantic search unavailable. Showing word matches only.', 'Busca semântica indisponível. Apenas palavras em comum foram consideradas.')
      : t('The search response could not be verified. Nothing was selected automatically.',
        'Não foi possível verificar a resposta da busca. Nada foi selecionado automaticamente.')
  }
  if (reason === 'ambiguous') return t('Several references fit equally well. Refine the request.',
    'Várias referências têm a mesma relevância. Refine o pedido.')
  if (reason === 'scope_conflict') return t('A reviewed exception conflicts with this request.',
    'Uma exceção revisada entra em conflito com este pedido.')
  if (reason === 'source_changed') return t('The source changed. Refresh the references before choosing.',
    'A origem mudou. Atualize as referências antes de escolher.')
  return ''
})
function action(digest) {
  if (digest === props.selected) return t('Remove selection', 'Remover seleção')
  return props.selected ? t('Replace selection', 'Substituir seleção') : t('Choose reference', 'Escolher referência')
}
function matchLabel(method) {
  if (method === 'semantic') return t('Similar meaning', 'Sentido semelhante')
  if (method === 'hybrid') return t('Wording and meaning', 'Palavras e sentido')
  return t('Matching words', 'Palavras em comum')
}
</script>

<template>
  <p v-if="notice" class="search-notice" role="status"><Info :size="17" aria-hidden="true" />{{ notice }}</p>
  <section v-if="offers.length" class="suggestions"
    :aria-label="t('Suggested project references', 'Referências sugeridas do projeto')">
    <h3><BookOpen :size="19" aria-hidden="true" />{{ t('From project memory', 'Da memória do projeto') }}</h3>
    <p class="hint">{{ selectable
      ? t('Choose one reference for the plan or continue without one.', 'Escolha uma referência para o plano ou continue sem nenhuma.')
      : t('Check when each reference applies and where its limits are.', 'Confira quando usar cada referência e quais são seus limites.') }}</p>
    <ReviewedReference v-for="{ entry, terms, sourceTask, match } in offers" :key="entry.digest"
      :entry="entry" suggestion :chosen="entry.digest === selected">
      <template #match>
        <p v-if="match?.method || terms?.length" class="reason">
          <Search :size="15" aria-hidden="true" />{{ matchLabel(match?.method) }}
          <span v-for="term in terms" :key="term">{{ term }}</span>
        </p>
      </template>
      <template #source>
        <p v-if="match?.citation" class="hint">{{ t('Source', 'Origem') }} · {{ match.citation }}</p>
        <p v-if="retrieval?.model" class="hint">{{ t('Search model', 'Modelo de busca') }} · {{ retrieval.model }}</p>
        <a v-if="sourceTask" class="source" :href="taskLink(sourceTask)" target="_blank" rel="noopener noreferrer">
          {{ t('Inspect source delivery', 'Ver entrega de origem') }} <ArrowUpRight :size="16" aria-hidden="true" />
        </a>
        <p v-else class="hint">{{ t('Manual submission · No linked delivery', 'Registro manual · Sem entrega vinculada') }}</p>
      </template>
      <button v-if="selectable" type="button" class="btn choose" :disabled="busy"
        :aria-pressed="entry.digest === selected" :aria-label="action(entry.digest) + ' · ' + entry.title"
        @click="$emit('choose', entry.digest === selected ? '' : entry.digest)">
        <component :is="entry.digest === selected ? CircleMinus : selected ? Repeat2 : CirclePlus" :size="17" aria-hidden="true" />
        {{ action(entry.digest) }}
      </button>
    </ReviewedReference>
  </section>
</template>

<style scoped>
.suggestions { min-width: 0; overflow-wrap: anywhere; margin-top: 12px }
.suggestions h3, .reason, .source, .search-notice { display: flex; align-items: center; gap: 7px }
.suggestions h3 { margin: 0; font-size: 1rem }
.suggestions h3 svg { color: var(--accent) }
.suggestions .hint, .reason, .search-notice { color: var(--muted); font-size: .9rem; margin-top: 6px }
.suggestions .reference { margin-top: 12px }
.reason { flex-wrap: wrap; font-size: .86rem }
.reason span { background: var(--accent-soft); color: var(--accent); border-radius: 8px; padding: 2px 8px; font-weight: 615 }
.source { width: fit-content; font-weight: 630; min-height: 44px }
.suggestions .choose { min-height: 44px; border-radius: 12px; color: var(--accent); border-color: var(--accent) }
.suggestions .choose:hover:not(:disabled) { background: var(--accent-soft) }
.suggestions .choose[aria-pressed=true] { color: var(--ink); border-color: var(--border) }
@container (max-width: 28rem) {
  .suggestions .choose { width: 100%; padding-inline: 8px }
}
</style>
