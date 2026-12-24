<script setup>
import { ArrowUpRight } from 'lucide-vue-next'
import { catalogLink } from './shared.js'

const props = defineProps({ task: Object })
const roles = {
  origin: 'Imported for intake', intake: 'Check adopted', planning: 'Plan adapted',
  sent: 'Sent to executor', recorded: 'Recorded on task', planned: 'Selected in plan',
  mismatch: 'Digest mismatch', read: 'Read at destination',
}
function snapshot(item) {
  const { spec, status } = props.task
  const req = spec.requirements || {}
  if (item.skill) {
    const part = status.plan.components.find(c => c.name === item.entry)
    return part?.settings?.instructions || part?.settings?.instruction
  }
  if (item.field === 'brief') return spec.brief || status.brief
  if (item.field === 'request') return spec.request
  if (item.field === 'memoryReference') return JSON.stringify(status.plan.memoryReference, null, 2)
  return req[item.field === 'suppliedReport' ? 'report' : item.field]
}
</script>

<template>
  <div class="input-list">
    <h3>Inputs and provenance</h3>
    <p class="ev-muted">The receipt shows what was sent or read. It cannot tell us how much each input influenced the answer. Links open current records. Expand a snapshot to inspect the version on this task.</p>
    <article v-for="(item, index) in task.deliveryReview.inputs" :key="index" class="input-row">
      <div class="ev-identity">
        <span class="badge" :class="item.role">{{ roles[item.role] }}</span>
        <strong>{{ item.label }}</strong>
        <a v-if="item.entry" :href="catalogLink(item.entry)">Open {{ item.entry }} <ArrowUpRight :size="14" /></a>
        <a v-if="item.activity" :href="'#/activity?item=' + encodeURIComponent(item.activity)">Open current import <ArrowUpRight :size="14" /></a>
      </div>
      <p v-if="item.detail">{{ item.detail }}</p>
      <small v-if="item.version">Version {{ item.version }}<span v-if="item.generation"> · generation {{ item.generation }}</span></small>
      <small v-if="item.revision">Import revision · <code>{{ item.revision }}</code></small>
      <small v-else-if="item.activity">Import revision unavailable</small>
      <small v-if="item.call">Call {{ item.call }} · Receipt {{ item.receipt }}</small>
      <details v-if="item.field || item.skill || item.sha256 || item.uid">
        <summary>{{ item.field || item.skill ? 'Inspect snapshot' : 'Inspect reference' }}</summary>
        <dl v-if="item.field === 'brief'" class="ev-source">
          <template v-for="(field, key) in {outcome:'Outcome', context:'Context', constraints:'Constraints', acceptance:'Acceptance'}" :key="key">
            <dt>{{ field }}</dt><dd class="preserve">{{ snapshot(item)[key] || 'Not recorded' }}</dd>
          </template>
        </dl>
        <pre v-else-if="item.field || item.skill">{{ snapshot(item) }}</pre>
        <small v-if="item.uid">UID · <code>{{ item.uid }}</code></small>
        <small v-if="item.sha256">SHA-256 · <code>{{ item.sha256 }}</code></small>
      </details>
    </article>
    <p v-if="!task.deliveryReview.inputs.length">No inputs recorded on this delivery.</p>
  </div>
</template>

<style scoped>
.input-row { padding: 17px 0; border-bottom: 1px solid var(--line) }
.input-row:last-child { border: 0 }
.ev-identity { display: flex; align-items: center; gap: 8px 12px; flex-wrap: wrap }
.ev-identity a { margin-left: auto; font-size: .88rem; display: inline-flex; align-items: center; gap: 4px }
.badge { color: var(--ink); background: var(--subtle); font-size: .79rem; padding: 4px 9px; border-radius: 6px; font-weight: 650 }
.badge.sent { color: var(--accent); background: var(--accent-soft) }
.badge.read { color: var(--success); background: var(--success-soft) }
.badge.mismatch { color: var(--danger); background: var(--danger-soft) }
summary { font-size: .88rem; margin-top: 9px }
@container (max-width: 650px) {
  .ev-identity { align-items: start; flex-direction: column }
  .ev-identity a { margin-left: 0; min-height: 36px }
}
</style>
