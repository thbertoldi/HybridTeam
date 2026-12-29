<script setup>
import { computed, onMounted, ref } from 'vue'
import { ArrowUpRight, BookOpen } from 'lucide-vue-next'
import { api, useAction } from './shared.js'

const props = defineProps({ task: Object })
const { act, busy, error } = useAction()
const result = ref(null)
const confirmed = ref(false)
const path = 'memory/learning/' + encodeURIComponent(props.task.metadata.name)
const draft = computed(() => result.value?.document)
const labels = {
  file: 'Module', test: 'Regression test', original: 'Original', candidate: 'Candidate',
  criterion: 'Scope criterion', summary: 'Summary', artifactExcerpt: 'Document excerpt',
  reviewCriteria: 'Review criteria', limits: 'Limits',
}
const receipt = () => ({ execution: props.task.status.executionId, receipt: props.task.deliveryReview.digest })
const count = value => value == null ? 'Unreported' : value.toLocaleString('en')

function request(action) {
  act(async () => {
    let body
    if (action === 'learn') {
      if (!confirmed.value) return
      body = { ...receipt(), confirm: true }
    } else if (action === 'save') {
      body = { ...receipt(), proposalDigest: result.value.proposalDigest }
    }
    confirmed.value = false
    const next = await api(path + (action === 'save' ? '/draft' : ''), body)
    if (next.execution !== receipt().execution || next.receipt !== receipt().receipt) {
      throw new Error('The delivery changed. Reload the task to check its evidence.')
    }
    result.value = next
  })
}
onMounted(() => request('read'))
</script>

<template>
  <section class="panel learning" aria-labelledby="learning-title">
    <div class="section-header">
      <h2 id="learning-title">Learning proposal</h2>
      <span v-if="result" class="meta">Requested model · {{ result.model }} · {{ result.effort }} effort</span>
    </div>
    <template v-if="error">
      <p class="error" role="alert">{{ error }}</p>
      <button class="btn" type="button" :disabled="busy" @click="request('read')">Check status</button>
    </template>
    <template v-else-if="result">
      <p v-if="result.state === 'ready'">
        Ask Codex what another task could reuse. It can suggest a skill, record a finding or explain why the evidence is too weak.
      </p>
      <p v-else-if="result.state === 'failed'" role="status">
        No verified proposal was saved. The call may have been billed and will not repeat.
      </p>
      <p v-else-if="result.state === 'running'" role="status">Codex is checking this delivery.</p>
      <div v-else-if="result.state === 'abstained'" role="status">
        <strong>Codex found no lesson to keep.</strong>
        <p>{{ result.reason }}</p>
      </div>
      <article v-else-if="draft">
        <span class="meta">{{ draft.kind }} · Original proposal</span>
        <h3>{{ draft.title }}</h3>
        <p>{{ result.reason }}</p>
        <p class="lesson">{{ draft.body }}</p>
        <dl class="bounds">
          <div><dt>When to reuse</dt><dd>{{ draft.applies }}</dd></div>
          <div><dt>Limits</dt><dd>{{ draft.exception }}</dd></div>
        </dl>
        <p class="citation"><strong>Evidence</strong> · {{ draft.source }}</p>
      </article>
      <p v-if="result.usage" class="usage">
        <strong>Learning call</strong> · Input tokens {{ count(result.usage.inputTokens) }}
        <span v-if="result.usage.cachedInputTokens != null"> (includes {{ count(result.usage.cachedInputTokens) }} cached)</span>
        · Output tokens {{ count(result.usage.outputTokens) }}
      </p>
      <details v-if="result.input" :open="result.state === 'ready'">
        <summary>{{ result.state === 'ready' ? 'Project data to send' : 'Project data for this call' }}</summary>
        <dl class="inputs" tabindex="0" aria-label="Project data">
          <div v-for="(value, key) in result.input" :key="key">
            <dt>{{ labels[key] }}</dt>
            <dd>{{ Array.isArray(value) ? value.join('\n') : value }}</dd>
          </div>
        </dl>
      </details>
      <template v-if="result.state === 'ready'">
        <label class="inline">
          <input v-model="confirmed" :disabled="busy" type="checkbox" />
          I can share this data with Codex for one additional call using the local account. Charges may apply.
        </label>
        <button type="button" class="btn" :disabled="!confirmed || busy" :aria-busy="busy" @click="request('learn')">
          <BookOpen :size="16" aria-hidden="true" />{{ busy ? 'Asking Codex…' : 'Ask Codex for a proposal' }}
        </button>
      </template>
      <button v-else-if="result.state === 'running'" class="btn" type="button" :disabled="busy" @click="request('read')">
        Check status
      </button>
      <template v-else-if="result.state === 'proposed'">
        <p>Saving creates a private draft. Reuse requires owner acceptance and a separate review in Curation.</p>
        <button type="button" class="btn" :disabled="busy" @click="request('save')">
          {{ busy ? 'Saving…' : 'Save ' + draft.kind.toLowerCase() + ' draft' }}
        </button>
      </template>
      <div v-else-if="result.state === 'saved'" class="actions">
        <span role="status">Saved as revision 1. Review the latest revision in Curation.</span>
        <a class="btn" :href="'#/curation?task=' + encodeURIComponent(task.metadata.name)">
          Open Curation <ArrowUpRight :size="15" aria-hidden="true" />
        </a>
      </div>
    </template>
    <p v-else role="status">Checking the execution receipt…</p>
  </section>
</template>

<style scoped>
.learning { overflow-wrap: anywhere; font-size: .92rem; line-height: 1.55 }
.learning h3 { margin: 4px 0 8px }
.learning p { margin-block: 6px }
.learning dt { font-weight: 650; color: var(--muted); font-size: .8rem }
.learning dd { margin: 0; white-space: pre-wrap; min-width: 0 }
.learning summary { color: var(--accent); font-weight: 650; cursor: pointer; padding-block: 10px }
.inputs, .lesson { padding: 14px; border-radius: 9px; background: var(--subtle); margin: 4px 0 14px }
.inputs { max-height: 20rem; overflow: auto }
.inputs > div { display: grid; grid-template-columns: minmax(7rem, 18%) 1fr; gap: 8px }
.inputs > div + div { margin-top: 6px }
p.lesson { white-space: pre-wrap; margin-block: 14px }
.bounds { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 19rem), 1fr)); gap: 12px; margin: 14px 0 }
.citation, .learning .usage { font-size: .84rem; color: var(--muted) }
.learning .usage { border-top: 1px solid var(--line); margin-top: 16px; padding-top: 12px }
.learning .inline { align-items: baseline; margin-bottom: 12px; cursor: pointer }
.learning .btn { min-height: 44px }
@media (max-width: 560px) {
  .inputs > div { display: block }
}
</style>
