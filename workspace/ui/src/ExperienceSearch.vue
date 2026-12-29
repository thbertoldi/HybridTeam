<script setup>
import { computed, ref, watch } from 'vue'
import {
  ArrowUpRight, BookOpenCheck, CircleAlert, CircleCheck, Clock3, LoaderCircle, MessageSquareDiff, Search,
} from 'lucide-vue-next'
import { t } from './locale.js'
import { api, catalogLink, taskLink, useAction } from './shared.js'

const props = defineProps({ request: String, local: Boolean })
const { act, busy, error } = useAction()
const result = ref(null)
const errorStatus = ref(null)
const count = computed(() => result.value?.matches.length || 0)
const searchLabel = computed(() => props.local
  ? t('Find similar deliveries', 'Buscar entregas semelhantes')
  : t('Find reviewed Cases', 'Buscar casos revisados'))
const hint = computed(() => {
  if (!props.request.trim()) return t('Describe your request above to search.', 'Descreva o pedido acima para buscar.')
  return props.local
    ? t('Local history includes work awaiting review.', 'O histórico local inclui entregas ainda sem avaliação.')
    : t('Check where each Case applies and its limits.', 'Confira quando cada caso se aplica e quais são os limites.')
})
const feedback = computed(() => {
  if (count.value) {
    const total = count.value === 1 ? t('1 result', '1 resultado') : count.value + t(' results', ' resultados')
    return total + t(' · Your request is unchanged.', ' · Seu pedido continua igual.')
  }
  const reason = result.value?.retrieval?.reason
  return ({
    negated: t('The search found a negative condition. Describe what you want to achieve.',
      'A busca identificou uma negação. Descreva o resultado que você quer alcançar.'),
    insufficient_context: t('Add the subject and the change you want, then search again.',
      'Inclua o assunto e a mudança desejada e busque novamente.'),
    scope_conflict: t('A reviewed exception conflicts with this request. Check the scope before continuing.',
      'O pedido entra em conflito com uma exceção revisada. Confira o escopo antes de continuar.'),
    ambiguous: t('Several results are equally close. Specify which outcome matters.',
      'Há resultados igualmente próximos. Especifique qual resultado importa.'),
    configuration_mismatch: t('Search is configured for a different scope. Ask the operator to check the project.',
      'A configuração da busca não corresponde ao projeto. Peça ao operador para verificá-la.'),
    invalid_response: t('The search response could not be verified. Try again later.',
      'Não foi possível verificar a resposta da busca. Tente novamente mais tarde.'),
    no_eligible_matches: t('No records fit this scope. You can continue with your request.',
      'Não há registros para este escopo. Você pode continuar com o pedido.'),
  })[reason] || t('No close match. Add a specific detail or continue with your request.',
    'Nenhum resultado próximo. Acrescente um detalhe ou continue com o pedido.')
})
const searchMode = computed(() => {
  const search = result.value?.retrieval
  if (search?.mode === 'hybrid') return t('Search by words and meaning', 'Busca por palavras e significado') + ' · ' + search.model
  if (search?.degraded && search.mode === 'lexical' &&
      ['not_configured', 'model_unavailable', 'service_unavailable', 'ambiguous'].includes(search.reason))
    return t('Word matches only. Semantic search is unavailable.',
      'Busca apenas por palavras. A busca por significado está indisponível.')
  return ''
})
const failure = computed(() => {
  if (errorStatus.value === 403) return t('Check your access to this project before searching again.',
    'Confira seu acesso ao projeto antes de buscar novamente.')
  if (!props.local && errorStatus.value === 409) return t('The Case review policy is unavailable. No Cases were searched.',
    'A política de revisão está indisponível. Nenhum caso foi consultado.')
  return t(error.value, 'Não foi possível concluir a busca. Confira a conexão e tente novamente.')
})
const methods = computed(() => ({
  hybrid: t('Terms and meaning', 'Termos e significado'),
  semantic: t('Similar meaning', 'Significado semelhante'),
  lexical: t('Matching terms', 'Termos em comum'),
}))
const stages = computed(() => ({
  accepted: { icon: CircleCheck, label: t('Accepted', 'Aceita'), action: t('View delivery', 'Ver entrega') },
  'needs-work': { icon: MessageSquareDiff, label: t('Changes requested', 'Ajustes solicitados'),
    action: t('Review feedback', 'Ver avaliação') },
  failed: { icon: CircleAlert, label: t('Execution failed', 'Execução falhou'), action: t('Inspect failure', 'Ver falha') },
  pending: { icon: Clock3, label: t('Awaiting review', 'Aguardando avaliação'),
    action: t('Inspect result', 'Conferir resultado') },
  case: { icon: BookOpenCheck, label: t('Reviewed by', 'Revisado por'), action: t('View Case', 'Ver caso') },
}))
const rows = computed(() => (result.value?.matches || []).map(row => {
  const verdict = ['accepted', 'needs-work'].includes(row.verdict) ? row.verdict : null
  const stage = !props.local ? 'case' : verdict || (row.phase === 'Failed' ? 'failed' : 'pending')
  return { ...row, stage, display: stages.value[stage] }
}))

let generation = 0
watch(() => props.request, () => { generation++; result.value = null; error.value = '' })
function search() {
  const text = props.request.trim()
  if (!text || busy.value) return
  const stamp = ++generation
  act(async () => {
    result.value = null
    try {
      const answer = await api('experience/search', { text })
      if (stamp === generation) result.value = answer
    } catch (e) {
      if (stamp !== generation) return
      errorStatus.value = e.status
      throw e
    }
  })
}
</script>

<template>
  <section class="precedents" :aria-label="t('Project experience', 'Experiências do projeto')">
    <div class="lookup">
      <button class="text-btn" type="button" :disabled="!request.trim() || busy" @click="search">
        <component :is="busy ? LoaderCircle : Search" :size="18" aria-hidden="true" />
        {{ busy ? t('Searching…', 'Buscando…') : searchLabel }}
      </button>
      <span role="status" :aria-busy="busy">{{ result ? feedback : busy || error ? '' : hint }}</span>
    </div>
    <p v-if="error" class="error" role="alert">{{ failure }}</p>
    <article v-for="row in rows" :key="row.digest">
      <div class="stage" :data-stage="row.stage">
        <component :is="row.display.icon" :size="16" aria-hidden="true" />
        <span>{{ local ? t('Delivery', 'Entrega') : t('Case ', 'Caso ') + row.version }} ·
          {{ local ? row.display.label : row.display.label + ' ' + row.approvedBy }}
        </span>
      </div>
      <a :href="local ? taskLink(row.name) : catalogLink(row.name)" target="_blank" rel="noopener noreferrer"
        :aria-description="t('Opens in a new tab', 'Abre em outra aba')">
        <h3>{{ row.title }}</h3>
        <span class="step">{{ row.display.action }} <ArrowUpRight :size="17" aria-hidden="true" /></span>
      </a>
      <dl>
        <dt>{{ local ? t('Requested goal', 'Objetivo') : t('Applies when', 'Quando usar') }}</dt>
        <dd>{{ row.applies }}</dd>
        <template v-if="row.exception">
          <dt class="limits">{{ t('Limits', 'Limites') }}</dt>
          <dd>{{ row.exception }}</dd>
        </template>
      </dl>
      <div class="match">
        <span v-if="row.tentative" class="tentative">{{ t('Possible connection · check the scope', 'Possível relação · confira o escopo') }}</span>
        <span>{{ methods[row.method] }}<template v-if="row.terms?.length"> · {{ row.terms.join(', ') }}</template></span>
      </div>
    </article>
    <p v-if="searchMode" class="mode">{{ searchMode }}</p>
  </section>
</template>

<style scoped>
.precedents {
  container-type: inline-size;
  margin-top: 14px;
  padding-top: 12px;
  border-top: 1px solid var(--line);
  overflow-wrap: anywhere;
  font-size: .94rem;
  line-height: 1.5;
}
.lookup, .stage, .step, .match, a { display: flex; align-items: center; gap: 7px; }
.lookup, .match { flex-wrap: wrap; gap: 6px 14px; }
.lookup, .match, .mode { color: var(--muted); font-size: .89rem; }
.lookup > span { flex: 1 1 14rem; }
.lookup > span:empty { display: none; }
.lookup button {
  min-height: 44px;
  padding: 10px 13px;
  border-radius: 11px;
  font-size: .93rem;
  background: var(--accent-soft);
}
.lookup button:hover:not(:disabled) { background: color-mix(in srgb, var(--accent) 10%, var(--accent-soft)); }
.lookup button:disabled { opacity: 1; color: var(--muted); background: var(--subtle); }
article { padding: 18px 0 14px; }
article + article { border-top: 1px solid var(--line); }
.stage { color: var(--warning); font-size: .88rem; font-weight: 620; }
.stage[data-stage="accepted"], .stage[data-stage="case"] { color: var(--success); }
.stage[data-stage="failed"] { color: var(--danger); }
a { min-height: 44px; justify-content: space-between; gap: 6px 16px; border-radius: 5px; }
h3 { min-width: 0; font-size: 1.06rem; color: var(--ink); line-height: 1.35; letter-spacing: -.018em; }
a:hover { text-decoration: none; }
a:hover h3 { color: var(--accent); }
.step { flex: none; font-size: .91rem; font-weight: 650; gap: 4px; }
dl { display: grid; grid-template-columns: auto minmax(0, 1fr); gap: 6px 16px; margin-top: 3px; }
dt { font-weight: 630; color: var(--muted); }
dd { margin: 0; white-space: pre-line; }
.limits, .tentative { color: var(--warning); }
.match { margin-top: 9px; }
.tentative { font-weight: 620; }
.mode { border-top: 1px solid var(--line); padding-top: 10px; }
.lookup + .mode { border: 0; padding-top: 6px; }
@container (max-width: 440px) {
  .lookup button { width: 100%; padding-inline: 7px; font-size: .89rem; }
  .lookup > span { padding-inline: 2px; }
  a { flex-direction: column; align-items: flex-start; margin-block: 8px; }
  dl { grid-template-columns: minmax(0, 1fr); gap: 1px; }
  dd + dt { margin-top: 6px; }
  .match { gap: 4px; }
}
@media (prefers-reduced-motion: no-preference) {
  button:disabled .lucide-loader-circle { animation: searching 1s linear infinite; }
  @keyframes searching { to { transform: rotate(360deg); } }
}
</style>
