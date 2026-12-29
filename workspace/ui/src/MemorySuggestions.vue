<script setup>
import { computed } from 'vue'
import { ArrowUpRight, BookOpen } from 'lucide-vue-next'
import { taskLink } from './shared.js'

const props = defineProps({
  matches: Array, retrieval: Object, references: Array, selected: String, selectable: Boolean, busy: Boolean,
})
defineEmits(['choose'])
const action = digest => digest === props.selected ? 'Remove selection' : props.selected ? 'Replace selection' : 'Choose reference'
const offers = computed(() => (props.matches || []).map(match => ({
  ...match, entry: props.references.find(r => r.digest === match.digest),
})).filter(offer => offer.entry))
</script>

<template>
  <p v-if="retrieval?.degraded" class="meta" role="status">
    {{ retrieval.reason === 'service_unavailable' || retrieval.reason === 'model_unavailable' || retrieval.reason === 'not_configured'
       ? 'Semantic search unavailable. Showing word matches only.' : 'Could not verify the search response. No automatic selection.' }}
  </p>
  <p v-else-if="retrieval?.reason === 'ambiguous'" class="meta">Several references fit equally well. Refine the request.</p>
  <p v-else-if="retrieval?.reason === 'scope_conflict'" class="meta">A reviewed exception conflicts with this request.</p>
  <section v-if="offers.length" class="suggestions" aria-label="Suggested project references">
    <h3><BookOpen :size="17" aria-hidden="true" /> From project memory</h3>
    <p v-if="selectable">Choose one reference for the plan or continue without one.</p>
    <p v-else>Does this guidance apply to your task? Check the limits before choosing a reference in the brief.</p>
    <article v-for="{entry, terms, sourceTask, match} in offers" :key="entry.digest" class="offer">
      <div class="meta">{{ entry.kind }} · R{{ entry.revision }} · Reviewed by {{ entry.reviewedBy }}</div>
      <strong>{{ entry.title }}</strong>
      <p v-if="match" class="meta">{{ ({ semantic: 'Similar meaning', hybrid: 'Wording and meaning', lexical: 'Matching words' })[match.method] }}
        <template v-if="retrieval?.model"> · {{ retrieval.model }}</template></p>
      <p v-if="terms.length" class="reason">Matched <span v-for="term in terms" :key="term">{{ term }}</span></p>
      <p>{{ entry.applies }}</p>
      <p><b>Limits</b> {{ entry.exception }}</p>
      <details>
        <summary>Read {{ entry.name }}</summary>
        <p class="body">{{ entry.body }}</p>
        <a v-if="sourceTask" :href="taskLink(sourceTask)" target="_blank" rel="noopener noreferrer">
          Inspect source delivery <ArrowUpRight :size="14" aria-hidden="true" />
        </a>
        <p v-else>Manual submission · No linked delivery</p>
      </details>
      <button v-if="selectable" type="button" class="btn" :disabled="busy"
        :aria-pressed="entry.digest === selected"
        :aria-label="action(entry.digest) + ' · ' + entry.title"
        @click="$emit('choose', entry.digest === selected ? '' : entry.digest)">
        {{ action(entry.digest) }}
      </button>
    </article>
  </section>
</template>

<style scoped>
.suggestions { background: var(--subtle); padding: 16px; border: 1px solid var(--line);
  border-radius: 14px; min-width: 0; font-size: .91rem; line-height: 1.5; overflow-wrap: anywhere; margin-top: 12px }
.suggestions h3, .reason { display: flex; flex-wrap: wrap; align-items: center; gap: 6px }
.suggestions h3 { font-size: 1rem; margin: 0 }
.suggestions p { margin: 5px 0 }
.offer { border-top: 1px solid var(--line); margin-top: 12px; padding-top: 12px }
.offer strong { font-size: .99rem }
.reason span { color: var(--accent); background: var(--accent-soft); border-radius: 6px;
  padding: 2px 7px; font-weight: 650; font-size: .83rem; min-width: 0 }
.offer .body { white-space: pre-wrap }
.offer summary { cursor: pointer; color: var(--accent); font-weight: 650; padding-block: 8px }
.offer a { display: inline-block; padding-block: 8px }
.offer button { margin-top: 6px }
.offer button[aria-pressed=true] { border-color: var(--accent); color: var(--accent) }
</style>
