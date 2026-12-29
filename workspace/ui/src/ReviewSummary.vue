<script setup>
import { computed } from 'vue'
import { CircleAlert, Files, Search } from 'lucide-vue-next'

const props = defineProps({
  task: Object, selected: String, disabled: Boolean, regression: Object, matchedDocument: Boolean,
})
defineEmits(['inspect'])
const report = computed(() => props.task.deliveryReview)
const run = computed(() => props.task.status.run)
const contract = computed(() => props.task.status.plan?.deliveryContract)
const outcome = computed(() => contract.value?.objective || props.task.spec.brief?.outcome)
const model = computed(() => props.task.status.plan?.components?.find(c => c.category === 'Model'))
const original = computed(() => run.value?.checks?.find(c => c.label === 'Original · ' + props.task.status.plan?.check?.module))
const documentChecked = computed(() => props.matchedDocument &&
  ['Confirmed inputs', 'Document format', 'Saved proposal'].every(label =>
    run.value?.checks?.some(c => c.label === label && c.passed === true)))
const failed = computed(() => run.value?.checks?.filter(check => check.passed === false) || [])
const responses = computed(() => run.value?.evidence?.filter(item => item.httpStatus) || [])
const mismatch = computed(() => report.value.inputs?.some(input => input.role === 'mismatch'))
const verifiers = {
  'owner-review': 'Owner review', 'authorized-runner': 'Authorized runner', 'confirm-test-scope': 'Clarify test scope',
}
const rows = computed(() => report.value.criteria.map(criterion => {
  const signal = criterion.signal || { kind: 'unavailable' }
  const item = report.value.items.find(entry => entry.criterion === criterion.id && entry.id === signal.item)
  const kind = signal.kind === 'missing' && props.regression ? 'regression'
    : signal.kind === 'missing' && documentChecked.value ? 'document' : signal.kind
  const comparison = item?.content.kind === 'test' ? excerpts(item.content) : null
  const [view, source] = inspection(criterion, kind, item)
  return { criterion, item, kind, view, source, comparison, rank: states[kind][0] }
}).sort((a, b) => a.rank - b.rank))

// Order exceptions first while keeping the original criterion numbers for cross-reference.
const states = {
  'text-differs': [0, 'Text differs'],
  'unexpected-lab': [0, 'Unexpected result'],
  unavailable: [1, 'Unavailable'],
  missing: [1, 'No evidence attached'],
  'links-only': [1, 'Unverified links'],
  observation: [2, 'Review observation'],
  material: [2, 'Review material'],
  regression: [2, 'Regression check'],
  document: [2, 'Review content'],
}
function preview(text) {
  const value = text.replace(/\s+/g, ' ').trim()
  return value.length > 160 ? value.slice(0, 159) + '…' : value
}
function excerpts({ expected, observed }) {
  // Keep the first difference visible even when both reports start with a long log prefix.
  const a = Array.from(expected), b = Array.from(observed)
  const limit = Math.min(a.length, b.length)
  let common = 0, tail = 0
  while (common < limit && a[common] === b[common]) common++
  while (tail < limit - common && a.at(-tail - 1) === b.at(-tail - 1)) tail++
  const start = expected !== observed && Math.max(a.length, b.length) > 160 ? Math.max(0, common - 32) : 0
  function part(label, text) {
    const end = Math.min(text.length, start + 160)
    const left = Math.min(common, end)
    const right = Math.min(text.length - tail, end)
    const snippet = (from, to) => text.slice(from, to).join('').replace(/\n/g, '↵').replace(/\t/g, '⇥')
    return {
      label, prefix: (start ? '…' : '') + snippet(start, left),
      difference: snippet(left, right), suffix: snippet(right, end) + (end < text.length ? '…' : ''),
    }
  }
  return [part('Expected', a), part('Observed', b)]
}
function inspection(criterion, kind, item) {
  if (kind === 'unavailable') return ['source', 'Receipt']
  if (kind === 'regression') return ['checks', 'Runtime']
  if (!item) {
    if (props.matchedDocument && criterion.passage?.text) return ['passage', 'Read passage']
    if (kind === 'document' || (props.matchedDocument && criterion.expected?.includes('document')))
      return ['result', 'Read document']
    return ['support', 'Inspect gap']
  }
  if (item.runner) return ['support', 'Evidence Runner']
  if (item.content.kind === 'lab') return ['support', 'Owner import']
  if (item.content.kind === 'test') return ['support', 'Owner report']
  return ['support', 'Owner attachment']
}
</script>

<template>
  <section v-if="run" class="ev-overview" aria-label="Review by criterion">
    <div v-if="outcome && outcome !== task.spec.request" class="ev-outcome-line">
      <strong>Expected outcome</strong>
      <span>{{ outcome }}</span>
    </div>
    <div class="ev-context">
      <button type="button" :disabled="disabled" @click="$emit('inspect', 'result')">
        Agent claims
      </button>
      <span v-if="run.missingInput">The agent requested more input.</span>
      <span v-else-if="run.document?.summary">{{ run.document.summary }}</span>
      <span v-else-if="run.result">{{ preview(run.result.split('```')[0].replace(/^#{1,6} /gm, '')) || 'The agent returned a proposal.' }}</span>
      <span v-else>No output recorded.</span>
    </div>
    <div v-if="regression || documentChecked" class="ev-context">
      <button type="button" :disabled="disabled" @click="$emit('inspect', 'checks')">
        Verification
      </button>
      <span v-if="documentChecked">The returned text matches the saved copy. Format and inputs were checked. The content still needs independent review.</span>
      <span v-else-if="original?.passed === true && original.observed === 'Assertion failed' && regression.passed === true">
        The original failed the same test that the proposed change passed. The check ran in isolation. Deployment is unverified.
      </span>
      <span v-else>Candidate check · {{ regression.passed === true ? 'Passed' : regression.passed === false ? 'Failed' : 'Unknown' }}. Check the baseline before judging the change.</span>
    </div>
    <div v-if="run.document?.limits?.length" class="ev-context">
      <button type="button" :disabled="disabled" @click="$emit('inspect', 'result')">Limits</button>
      <span>{{ run.document.limits[0] }}</span>
    </div>
    <div v-if="run.model" class="ev-context">
      <button type="button" :disabled="disabled" @click="$emit('inspect', 'source')">Execution</button>
      <span>{{ run.agent || task.status.plan?.agent }} · {{ run.modelProvider || 'Provider unknown' }} · {{ run.model }}
        <template v-if="model?.settings?.effort"> · {{ model.settings.effort }} effort</template>
        <template v-if="run.modelSource === 'requested'"> · Requested model, provider routing unverified</template>
      </span>
    </div>
    <div v-if="failed.length || responses.length" class="ev-context">
      <button type="button" :disabled="disabled" @click="$emit('inspect', 'checks')">
        Runtime
      </button>
      <span>
        <strong v-if="failed.length" class="ev-runtime-failure">Failed check · {{ failed[0].label }}{{ failed.length > 1 ? ' (+' + (failed.length - 1) + ')' : '' }}</strong>
        <template v-if="responses.length"> Destination only · HTTP {{ responses.map(item => item.httpStatus).join(', ') }}. The response does not verify the delivery.</template>
      </span>
    </div>
    <div v-if="mismatch" class="ev-context">
      <button type="button" :disabled="disabled" @click="$emit('inspect', 'inputs')">
        Inspect input
      </button>
      <strong class="ev-runtime-failure">An input differs from the execution receipt.</strong>
    </div>
    <h3 v-if="rows.length" class="ev-criteria-title">{{ rows.length > 1 ? 'Choose a criterion' : 'Acceptance criterion' }}</h3>
    <ol v-if="rows.length" class="ev-priorities" aria-label="Evidence by criterion">
      <li v-for="row in rows" :key="row.criterion.id">
        <button :id="'review-criterion-' + row.criterion.id" type="button" :disabled="disabled"
          :aria-current="selected === row.criterion.id ? 'true' : undefined"
          :class="{ current: selected === row.criterion.id }"
          @click="$emit('inspect', row.view, row.criterion.id, row.item?.id)">
          <span class="ev-criterion">
            <strong :id="'review-text-' + row.criterion.id">{{ row.criterion.id }} · {{ row.criterion.text }}</strong>
            <span v-if="row.comparison" class="ev-comparison">
              <span v-for="part in row.comparison" :key="part.label">
                <b>{{ part.label }}</b> <span class="ev-excerpt">{{ part.prefix }}<mark v-if="part.difference">{{ part.difference }}</mark>{{ part.suffix }}</span>
              </span>
            </span>
            <span v-else-if="row.item?.content.kind === 'lab'" class="ev-comparison">
              HTTP {{ row.item.content.httpStatus }} · Draft {{ row.item.content.draftPreserved ? 'preserved' : 'lost' }}
              · New tasks {{ row.item.content.submissions }}
            </span>
            <span v-else-if="row.kind === 'regression'" class="ev-comparison">{{ regression.observed || 'No result recorded' }}</span>
            <span v-else-if="row.kind === 'links-only'" class="ev-comparison">Open the source to check the result.</span>
            <span v-else-if="row.item" class="ev-comparison">Attached · {{ row.item.title }}</span>
          </span>
          <span class="ev-signal" :class="['priority-' + row.rank]">
            <component :is="row.rank === 0 ? CircleAlert : row.rank === 1 ? Search : Files" :size="16" aria-hidden="true" />
            {{ states[row.kind][1] }}
          </span>
          <span class="ev-inspect">{{ row.source }}</span>
        </button>
      </li>
    </ol>
    <p v-if="task.status.evaluation" class="ev-muted">Owner decision · {{ task.status.evaluation.verdict }} · {{ task.status.evaluation.by }}</p>
    <p v-else class="ev-muted">Owner decision pending. Compare the sources before accepting or requesting changes. Reuse requires a separate review.</p>
  </section>

  <details v-if="contract" class="ev-contract" :open="!run">
    <summary>Delivery contract · {{ contract.deliverable }}{{ contract.gaps?.length ? ' · Gaps recorded' : '' }}</summary>
    <dl class="ev-source">
      <dt>Objective</dt><dd>{{ contract.objective }}</dd>
      <dt v-if="contract.inputs?.length">Inputs</dt>
      <dd v-if="contract.inputs?.length"><div v-for="input in contract.inputs" :key="input.source">{{ input.label }}</div></dd>
      <dt>Requested operation</dt><dd>{{ contract.requestedOperation }}</dd>
      <dt>Allowed operations</dt><dd>{{ contract.allowedOperations?.join(', ') || 'None recorded' }}</dd>
      <dt v-if="contract.constraints">Constraints</dt><dd v-if="contract.constraints">{{ contract.constraints }}</dd>
      <dt>Acceptance criteria</dt><dd>{{ contract.acceptance || 'None recorded' }}</dd>
      <dt>Planned evidence</dt>
      <dd>
        <div v-for="(item, index) in contract.evidence" :key="index">{{ item.description }} · {{ verifiers[item.verifier] || item.verifier }}</div>
        <span v-if="!contract.evidence?.length">None specified</span>
      </dd>
      <dt v-if="contract.gaps?.length">Open questions</dt>
      <dd v-if="contract.gaps?.length"><div v-for="gap in contract.gaps" :key="gap">{{ gap }}</div></dd>
    </dl>
    <small>These checks describe the plan. Review the observations separately.</small>
  </details>
</template>
