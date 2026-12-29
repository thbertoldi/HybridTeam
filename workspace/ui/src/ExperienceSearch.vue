<script setup>
import { computed, ref, watch } from 'vue'
import { ArrowUpRight, Search } from 'lucide-vue-next'
import { api, catalogLink, taskLink, useAction } from './shared.js'

const props = defineProps({ request: String, local: Boolean })
const { act, busy, error } = useAction()
const result = ref(null)
const target = computed(() => props.local ? 'similar deliveries' : 'reviewed Cases')
const reason = computed(() => {
  const retrieval = result.value?.retrieval
  if (!retrieval) return ''
  if (retrieval.mode === 'hybrid') return 'Wording and meaning · ' + retrieval.model
  return ({
    negated: 'The request includes a negative condition. Specify the positive scope to search.',
    insufficient_context: 'Add a subject and the intended change.',
    scope_conflict: 'The request conflicts with a reviewed exception.',
    ambiguous: 'Several results are equally close. Specify which outcome matters.',
    configuration_mismatch: 'Search configuration does not match this project.',
    invalid_response: 'The service response could not be verified.',
    no_eligible_matches: 'There are no eligible records for this request.',
  })[retrieval.reason] || 'Word matches only · semantic search unavailable'
})
const evidence = { hybrid: 'Words and meaning', semantic: 'Similar meaning', lexical: 'Matching terms' }
const verdicts = { accepted: 'Accepted', 'needs-work': 'Changes requested' }
let generation = 0
watch(() => props.request, () => { generation++; result.value = null; error.value = '' })
function search() {
  const stamp = ++generation
  const text = props.request.trim()
  if (!text) return
  act(async () => {
    result.value = null
    try {
      const answer = await api('experience/search', { text })
      if (stamp === generation) result.value = answer
    } catch (e) {
      if (stamp === generation) throw e
    }
  })
}
</script>

<template>
  <section class="precedents" aria-label="Project experience">
    <button class="text-btn" type="button" :disabled="!request.trim() || busy" @click="search">
      <Search :size="16" aria-hidden="true" />{{ busy ? 'Searching…' : 'Find ' + target }}
    </button>
    <small>{{ local ? 'Search local requests and outcomes, including work awaiting review.' :
      'Check project experience before you start. Review the scope and exceptions.' }}</small>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <template v-if="result">
      <p role="status">{{ result.matches.length ? 'For comparison only. Nothing was added to this task.' :
        'No close match.' }} {{ reason }}</p>
      <article v-for="row in result.matches" :key="row.digest">
        <small v-if="local">Delivery · {{ verdicts[row.verdict] || (row.phase === 'Failed' ? 'Execution failed' : 'Awaiting review') }}</small>
        <small v-else>Case · {{ row.version }} · Reviewed by {{ row.approvedBy }}</small>
        <a :href="local ? taskLink(row.name) : catalogLink(row.name)" target="_blank" rel="noopener noreferrer">
          {{ row.title }} <ArrowUpRight :size="15" aria-label="Open separately" />
        </a>
        <p>{{ row.applies }}</p>
        <p v-if="row.exception"><strong>Limits</strong> {{ row.exception }}</p>
        <small><strong v-if="row.tentative">Possible connection · check the scope · </strong>{{ evidence[row.method] }}<template v-if="row.terms?.length"> · {{ row.terms.join(', ') }}</template></small>
      </article>
    </template>
  </section>
</template>

<style scoped>
.precedents { margin-top: 10px; overflow-wrap: anywhere; font-size: .93rem; line-height: 1.5 }
.precedents button { display: inline-flex; align-items: center; gap: 6px; margin-right: 10px }
.precedents article { border-top: 1px solid var(--line); padding: 12px 0 6px }
.precedents small { color: var(--muted); font-size: .85rem }
.precedents a { display: block; margin-top: 5px; font-weight: 690; color: var(--accent) }
.precedents p { margin: 6px 0 }
</style>
