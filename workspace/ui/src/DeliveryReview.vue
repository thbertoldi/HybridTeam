<script setup>
import { computed, nextTick, ref, watch } from 'vue'
import { BookOpen, ClipboardCheck, FileCheck2, FileSearch, Layers3, Paperclip, Plus, Files, CircleAlert } from 'lucide-vue-next'
import { validSourceRevision, when } from './shared.js'
import { evidenceType } from './taskTypes.js'
import { evidenceLink } from './evidenceLinks.js'
import ReviewAttachment from './ReviewAttachment.vue'
import CaptureExpiry from './CaptureExpiry.vue'
import ReviewGallery from './ReviewGallery.vue'
import ReviewItem from './ReviewItem.vue'
import ReviewSummary from './ReviewSummary.vue'
import ReviewInputs from './ReviewInputs.vue'
import ReviewText from './ReviewText.vue'
import './delivery-review.css'

const props = defineProps({ task: Object, editable: Boolean })
const emit = defineEmits(['refresh', 'editing'])
const report = computed(() => props.task.deliveryReview)
const run = computed(() => props.task.status.run)
const has = key => report.value.profiles.includes(key)
const guidance = {
  ui: ['Interface', 'Compare the same interaction at the same viewport. Check focus, feedback and what the user can do next.', 'screenshots'],
  performance: ['Performance', 'Compare the same workload, environment and unit. Check the baseline and the sample size.', 'measurement'],
  infrastructure: ['Infrastructure', 'Trace the deployed components, identities and permission boundaries. Check the destination response.', 'flow'],
  review: ['Code review', 'Match findings to the supplied change. Check each consequence and proposed correction.', 'test'],
  change: ['Code change', 'Compare the supplied materials with the proposed change. Look for a regression check.', 'test'],
  design: ['Design', 'Trace the proposed flow. Check trade-offs, boundaries and failure modes.', 'flow'],
  docs: ['Documentation', 'Read from the intended audience’s perspective. Compare examples to the supplied interface.', 'test'],
  tests: ['Testing', 'Compare the expected and actual behavior. A proposed test is not an execution record.', 'test'],
  ci: ['CI report', 'Check the extracted values against the report. Inspect any recorded destination calls.', 'test'],
  general: ['Engineering', 'Compare the returned work to the confirmed criteria. Identify what still needs checking.', 'test'],
}
const profiles = computed(() => report.value.profiles.map(k => guidance[k] || guidance.general))
const firstDifference = report.value.criteria.find(c => ['text-differs', 'unexpected-lab'].includes(c.signal?.kind))
const criterionId = ref(firstDifference?.id || report.value.criteria[0]?.id || '')
const criterion = computed(() => report.value.criteria.find(c => c.id === criterionId.value))
const relevant = computed(() => {
  if (criterion.value?.topics?.length) return criterion.value.topics
  return report.value.profiles
})
const plannedChecks = computed(() => report.value.proposals
  .filter(p => p.kind === 'plan').flatMap(p => p.rows).filter(row => row[0] === criterionId.value))
const expected = computed(() => criterion.value?.expected || report.value.expected || [])
const suggested = computed(() => plannedChecks.value[0]?.[1] ||
  expected.value.find(type => ['screenshots', 'measurement', 'flow', 'test'].includes(type)) ||
  guidance[relevant.value[0]]?.[2] || 'test')
const attachments = computed(() => report.value.items.filter(i => i.criterion === criterionId.value))
const expired = computed(() => report.value.items.find(i => i.expired))
const matchedDocument = computed(() => Boolean(run.value?.document?.artifact && validSourceRevision(report.value.digest) &&
  !report.value.unavailable && run.value.executionId && run.value.executionId === props.task.status.executionId))
const passage = computed(() => matchedDocument.value && criterion.value?.passage?.text ? criterion.value.passage : null)
const section = ref(attachments.value.length ? 'support' : passage.value ? 'passage' : 'result')
const gallery = ref()
const selection = ref()
const views = ref()
const adding = ref(false)
const checks = computed(() => run.value?.checks || [])
const patch = computed(() => run.value?.codeChange)
const regression = computed(() => report.value.digest && patch.value && report.value.criteria.length === 1 &&
  checks.value.find(check => check.label === 'Candidate · ' + props.task.status.plan?.check?.module))
const destinations = computed(() => (run.value?.evidence || []).filter(e => e.httpStatus))
const tabs = computed(() => [
  ['result', 'Result', BookOpen],
  ...(passage.value ? [['passage', 'Passage · ' + criterionId.value, FileSearch]] : []),
  ['support', 'Criterion attachments', Paperclip, attachments.value.length],
  ['inputs', 'Inputs', Files, report.value.inputs?.length],
  ['checks', 'Run checks', FileCheck2, checks.value.length],
  ['source', 'Sources', Layers3],
])
const missing = computed(() => {
  const needs = (type, ...topics) => expected.value.length
    ? expected.value.includes(type) : topics.some(topic => relevant.value.includes(topic))
  const kinds = new Set(attachments.value.map(i => i.content.kind))
  if (kinds.has('lab')) {
    kinds.add('test')
    kinds.add('screenshots')
  }
  const gaps = []
  if (needs('screenshots', 'ui') && !kinds.has('screenshots')) gaps.push('No before and after captures attached.')
  if (needs('measurement', 'performance') && !kinds.has('measurement')) gaps.push('No measured comparison attached.')
  if (needs('test', 'tests', 'change') && !kinds.has('test') && !regression.value &&
      props.task.status.plan?.deliveryContract?.family !== 'test-proposal')
    gaps.push('No test observation attached.')
  if (needs('flow', 'infrastructure', 'design') && !kinds.has('flow'))
    gaps.push('No separate flow diagram attached.')
  return gaps.join(' ')
})
const materials = computed(() => props.task.spec.requirements?.materials)
const paired = computed(() => !patch.value && materials.value && ['change', 'review', 'docs'].some(has))
const canAdd = computed(() => props.editable && report.value.digest && criterion.value && report.value.items.length < report.value.limit)
const rawOutput = computed(() => run.value?.result || run.value?.state || 'No output recorded.')
// Replace only recognized, complete fences in place. Preserve all other text and code literally.
const parts = computed(() => {
  if (!report.value.proposals.length) return [{ text: rawOutput.value }]
  const chunks = rawOutput.value.split('```')
  const parts = []
  let start = 0
  for (const proposal of report.value.proposals) {
    const index = proposal.block * 2 + 1
    const text = chunks.slice(start, index).join('```')
    if (text.trim()) parts.push({ text })
    // The one check on a coding patch is already beside its acceptance criterion.
    if (!patch.value || proposal.kind !== 'plan' || report.value.criteria.length !== 1) parts.push(proposal)
    start = index + 1
  }
  const end = chunks.slice(start).join('```')
  if (end.trim()) parts.push({ text: end })
  return parts
})
const facts = computed(() => {
  if (!has('ci')) return []
  try {
    const parsed = JSON.parse(rawOutput.value.trim().replace(/^```(?:json)?\s*|\s*```$/gi, ''))
    return ['check', 'outcome', 'marker'].filter(k => typeof parsed?.[k] === 'string' && parsed[k]).map(k => [k,parsed[k]])
  } catch {
    return []
  }
})
function origin(item) {
  if (item.runner) return 'Evidence Runner'
  if (item.content.kind === 'lab') return 'Owner-imported lab result'
  if (evidenceLink(item.content.kind)) return 'Owner link · unverified'
  return 'Owner attachment'
}
function toAssessment() {
  document.getElementById('owner-evaluation')?.focus()
}
async function inspect(view, id, item) {
  if (adding.value) return
  if (id) criterionId.value = id
  section.value = view
  await nextTick()
  const card = item && document.getElementById('review-item-' + item)
  const context = id ? selection.value : views.value
  const target = card || context
  target?.focus({ preventScroll: true })
  const start = card && item !== attachments.value[0]?.id ? card : context
  start?.scrollIntoView({ block: 'start' })
}
defineExpose({ inspect })
function chooseCriterion() {
  const current = document.getElementById('review-criterion-' + criterionId.value)
  current?.focus({ preventScroll: true })
  current?.scrollIntoView({ block: 'center' })
}
function saved() {
  adding.value = false
  section.value = 'support'
  emit('refresh')
}
watch(() => report.value.digest, () => { adding.value = false })
watch(adding, value => emit('editing', value))
watch(passage, value => {
  if (!value && section.value === 'passage') section.value = 'result'
})
</script>

<template>
  <section class="panel delivery" aria-labelledby="delivery-title">
    <div class="section-header">
      <div>
        <p class="ev-label">{{ run ? 'Owner review' : 'Review plan' }}</p>
        <h2 id="delivery-title">{{ run ? 'Execution result' : 'Evidence to look for' }}</h2>
      </div>
      <button v-if="editable" type="button" class="btn" :disabled="adding" @click="toAssessment">
        <ClipboardCheck :size="17" /> Owner evaluation
      </button>
    </div>
    <CaptureExpiry v-if="expired" :item="expired" />
    <p v-else-if="report.unavailable" class="error" role="alert">Some evidence is unavailable for this execution. Check the project store and reload before reviewing.</p>
    <p v-else-if="report.reviewedDigest && report.reviewedDigest !== report.digest" class="error" role="alert">The saved assessment refers to a different evidence revision.</p>
    <p v-else-if="run && !report.digest" class="notice">This receipt has no matching execution ID. Attachments are unavailable.</p>
    <ReviewSummary :task="task" :selected="criterionId" :disabled="adding" :regression="regression || undefined"
      :matched-document="matchedDocument" @inspect="inspect" />
    <details class="ev-help" :open="!run">
      <summary>Review guide</summary>
      <div v-for="([label, advice]) in profiles" :key="label" class="ev-guidance">
        <strong>{{ label }}</strong><span>{{ advice }}</span>
      </div>
    </details>
    <p v-if="!run" class="ev-muted">The current executor can return a proposal or a report. External captures and measurements require a separate source.</p>
    <template v-else>
      <div ref="selection" class="ev-question" role="group" tabindex="-1" aria-label="Selected criterion"
        :aria-describedby="criterion ? 'review-text-' + criterion.id : undefined">
        <div v-if="criterion && report.criteria.length > 1" class="ev-selected">
          <strong>{{ criterion.id }} · {{ criterion.text }}</strong>
          <button type="button" :disabled="adding" @click="chooseCriterion">
            Change criterion
          </button>
        </div>
        <p v-else-if="!criterion" class="ev-outcome">No confirmed acceptance criterion recorded.</p>
        <div v-if="expected.length" class="ev-expected">
          <strong>Expected evidence</strong>
          <span v-for="type in expected" :key="type">
            <component :is="evidenceType(type).icon" :size="17" aria-hidden="true" />{{ evidenceType(type).label }}
          </span>
        </div>
        <p v-for="([, type, advice], i) in plannedChecks" :key="i">
          <strong>Agent suggestion<template v-if="expected.length !== 1 || expected[0] !== type">
            · {{ evidenceType(type).label }}
          </template></strong> — {{ advice }}
        </p>
        <p v-if="missing" class="ev-missing" role="status"><CircleAlert :size="17" aria-hidden="true"/>{{ missing }}</p>
      </div>
      <div ref="views" class="ev-nav" :class="{ 'has-passage': passage }" role="group" tabindex="-1" aria-label="Review views">
        <button v-for="[id, label, icon, count] of tabs" :key="id" type="button" :class="'view-' + id" :aria-pressed="section === id"
          :disabled="adding && section !== id" @click="section = id">
          <component :is="icon" :size="16" aria-hidden="true" />{{ label }} <span v-if="count !== undefined">{{ count }}</span>
        </button>
      </div>

      <ReviewGallery ref="gallery" :key="report.digest" :task-name="task.metadata.name" :items="report.items" />
      <article v-if="section === 'passage' && passage" class="ev-card ev-passage" :aria-label="'Passage for ' + criterionId">
        <h3>{{ passage.source === 'heading' ? 'Section marked by the author' : 'Exact passage suggested by the agent' }}</h3>
        <ReviewText :text="passage.text" document />
        <button type="button" class="btn" @click="inspect('result')"><BookOpen :size="16" /> Read full result</button>
      </article>
      <div v-else-if="section === 'result'">
        <p v-if="run.missingInput" class="notice">The executor requested more input. The delivery is incomplete.</p>
        <div v-if="facts.length" class="ev-facts">
          <div v-for="[key, value] of facts" :key="key"><small>{{ key }}</small><strong>{{ value }}</strong></div>
        </div>
        <article v-else-if="run.document?.artifact" class="ev-card">
          <h3>Proposed document</h3>
          <p v-if="matchedDocument && !passage && criterion" class="ev-muted">No unique passage for {{ criterion.id }}. Showing the full document.</p>
          <ReviewText :text="run.document.artifact" document />
          <details>
            <summary>Suggested checks and limits from the author</summary>
            <ul><li v-for="(check,i) in run.document.reviewCriteria" :key="i">{{ check }}</li></ul>
            <ul><li v-for="(limit,i) in run.document.limits" :key="i">{{ limit }}</li></ul>
          </details>
        </article>
        <details v-else-if="patch" class="ev-code">
          <summary>Inspect proposed code and file changes</summary>
          <div class="ev-patch">
            <div>
              <strong>{{ patch.changedFiles?.join(', ') }}</strong>
              <small>Base {{ patch.baseCommit?.slice(0,12) }} · {{ run.harness }} · Requested {{ run.model }}</small>
            </div>
            <button class="btn" type="button" :disabled="adding" @click="section = 'checks'">
              <FileCheck2 :size="16" aria-hidden="true" />
              {{ regression ? (regression.passed === true ? 'Regression passed' : 'Regression failed') : 'Inspect checks' }}
            </button>
          </div>
          <template v-for="(part, i) of parts" :key="i">
            <ReviewItem v-if="part.kind" :content="part" />
            <ReviewText v-else :text="part.text" document />
          </template>
        </details>
        <template v-else>
          <div :class="{ 'ev-pair': paired }">
            <div v-if="paired"><small>Supplied materials</small><pre>{{ materials }}</pre></div>
            <div>
              <small>{{ run.missingInput ? 'Requested input' : has('docs') ? 'Proposed document' : 'Executor output' }}</small>
              <template v-for="(part, i) of parts" :key="i">
                <article v-if="part.kind" class="ev-card">
                  <h3>{{ part.kind === 'plan' ? 'Proposed verification plan' : part.kind === 'flow' ? 'Proposed flow' : 'Proposed tests · not run' }}</h3>
                  <ReviewItem :content="part" />
                </article>
                <ReviewText v-else-if="has('change') || has('docs')" :text="part.text" :document="has('docs')" />
                <div v-else class="preserve ev-output">{{ part.text }}</div>
              </template>
            </div>
          </div>
        </template>
        <p class="ev-muted">The result covers the entire task. Run checks describe execution. The owner assesses whether the work meets the brief.</p>
      </div>

      <div v-else-if="section === 'support'">
        <div class="section-header">
          <h3>Evidence for {{ criterion?.id || 'this delivery' }}</h3>
          <button v-if="canAdd && !adding" class="btn primary" type="button" @click="adding = true">
            <Plus :size="16" /> Add evidence
          </button>
        </div>
        <ReviewAttachment v-if="canAdd && adding" :task="task" :criterion="criterionId" :suggested="suggested"
          @cancel="adding = false" @refresh="emit('refresh')" @saved="saved" />
        <p v-if="!attachments.length && !adding" class="ev-muted">No supporting material attached to this criterion.</p>
        <article v-for="item in attachments" :id="'review-item-' + item.id" :key="item.id" class="ev-card"
          tabindex="-1" :aria-label="item.title">
          <h3>{{ item.title }}</h3>
          <small class="ev-origin">
            <strong>{{ origin(item) }}</strong><template v-if="!item.runner"> · {{ item.by }}</template> · {{ when(item.at) }}
          </small>
          <ReviewItem :task-name="task.metadata.name" :item="item.id" :title="item.title" :content="item.content" :capture="item"
            :runner="item.runner" @expand="(id, side) => gallery.open(id, side)" />
          <p class="preserve">{{ item.note }}</p>
          <small v-if="item.content.kind === 'test' && item.content.expected !== item.content.observed">
            Expected and observed text differ. Decide whether the difference matters for this criterion.
          </small>
        </article>
        <p v-if="attachments.length" class="ev-muted">Supporting material is separate from runtime checks and the owner’s decision.</p>
      </div>

      <ReviewInputs v-else-if="section === 'inputs'" :task="task" />
      <div v-else-if="section === 'checks'">
        <h3>Recorded by the runtime · whole task</h3>
        <p v-if="!checks.length">No checks recorded.</p>
        <div class="ev-rows">
          <div v-for="(check,i) in checks" :key="i">
            <div class="ev-check"><strong>{{ check.label }}</strong>
              <span :class="{ ok: check.passed === true, bad: check.passed === false }">{{ check.passed === true ? 'Passed' : check.passed === false ? 'Failed' : 'Unknown' }}</span>
            </div>
            <div class="ev-pair">
              <div><small>Expected</small>{{ check.expected ?? 'Not recorded' }}</div>
              <div><small>Observed</small>{{ check.observed ?? 'Not recorded' }}</div>
            </div>
          </div>
        </div>
        <h3 v-if="destinations.length">Destination responses</h3>
        <div v-for="(e, i) in destinations" :key="i" class="ev-operation">
          <strong>{{ e.operation }} · HTTP {{ e.httpStatus }} · {{ e.outcome }}</strong>
          <small>{{ e.namespace }} / {{ e.resource }} · {{ e.toolCallId }}</small>
        </div>
      </div>

      <div v-else>
        <h3>Execution evidence</h3>
        <dl class="ev-source">
          <template v-for="[label,value] in [
            ['Runtime agent', run.agent], ['Worker pool', run.workerPool], ['Observed tool calls', run.toolCalls?.length],
            ['Model provider', run.modelProvider], [run.modelSource === 'requested' ? 'Model requested' : 'Model label', run.model],
            ['Harness', run.harness], ...(run.document ? [['Document SHA-256', run.documentSha256]] : []),
            ...(patch ? [
              ['Git base commit', patch.baseCommit], ['Patch SHA-256', patch.patchSha256],
              ['Candidate file SHA-256', patch.candidateSha256],
              ['Batch SHA-256', task.status.plan?.batchSha256],
              ['Test module', task.status.plan?.check?.module], ['Test SHA-256', task.status.plan?.check?.sha256],
            ] : [['Source revision', task.metadata.annotations?.['hybridteam.local/source-revision']]]),
            ['Execution ID', task.status.executionId], ['Plan fingerprint', task.status.plan?.fingerprint],
            ['Evidence digest', report.digest], ['Reviewed digest', report.reviewedDigest]
          ]" :key="label"><dt>{{ label }}</dt><dd>{{ value ?? 'Not recorded' }}</dd></template>
        </dl>
        <details v-if="report.items.length"><summary>Attachment references</summary><pre>{{ JSON.stringify(report.items, null, 2) }}</pre></details>
        <details><summary>Original result and receipt</summary><pre>{{ JSON.stringify(run, null, 2) }}</pre></details>
      </div>
    </template>
  </section>
</template>
