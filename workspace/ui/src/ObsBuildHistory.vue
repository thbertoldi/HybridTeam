<script setup>
import { nextTick, ref } from 'vue'
import { History, Eye, Search } from 'lucide-vue-next'
import { api } from './shared.js'

const props = defineProps({ entry: Object })
defineEmits(['reload'])

// Catalog keys this component by entry and revision. Both requests use this same snapshot.
const { name, uid, revision, generation } = props.entry
const snapshot = { uid, revision, generation }
const path = 'catalog/' + encodeURIComponent(name) + '/obs-'
const preview = ref(null), receipt = ref(null), busy = ref(false)
const failure = ref(''), stale = ref(false)
const start = ref(null), heading = ref(null)
const segment = /^[A-Za-z0-9][A-Za-z0-9_+.-]{0,127}$/

function validTarget(target) {
  return target?.project === 'openSUSE:Factory' &&
    ['package', 'repository'].every(k => typeof target[k] === 'string' && segment.test(target[k])) &&
    typeof target.architecture === 'string' && /^[A-Za-z0-9][A-Za-z0-9_-]{0,31}$/.test(target.architecture) &&
    typeof target.sourceRevision === 'string' && /^[0-9a-f]{32}$/.test(target.sourceRevision)
}

function sameTarget(target, expected) {
  return validTarget(target) && ['project', 'package', 'repository', 'architecture', 'sourceRevision']
    .every(k => target[k] === expected[k])
}

function rejection(reason) {
  if (reason === 'denied') return 'Access denied. Check your project permission before trying again.'
  if (reason === 'revision_mismatch') return 'No verified result. The returned build revision differs from the requested source.'
  if (reason === 'unverified_history') return 'The returned history did not identify one verifiable job.'
  return 'Build history unavailable. Preview the target again before retrying.'
}

async function cancel() {
  preview.value = null
  await nextTick()
  start.value?.focus()
}

async function request(read) {
  if (busy.value || (read && (!preview.value || receipt.value))) return
  busy.value = true
  failure.value = ''
  stale.value = false
  receipt.value = null
  try {
    if (!read) {
      preview.value = null
      const plan = await api(path + 'plan', snapshot)
      if (!validTarget(plan?.target) || typeof plan.planId !== 'string' || !plan.planId.trim() ||
          plan.destination !== 'https://api.opensuse.org' || plan.operation !== 'read_obs_build_result') {
        failure.value = 'Unable to verify the public OBS target. No read was requested.'
      } else preview.value = plan
    } else {
      const { planId, target } = preview.value
      const result = await api(path + 'read', { ...snapshot, planId })
      if (result?.status === 'unknown') failure.value = rejection(result.reason)
      else if (result?.evidence !== 'finished_job' || !sameTarget(result.target, target) ||
          !['succeeded', 'failed', 'unchanged'].includes(result.status) ||
          !Number.isSafeInteger(result.finishedAtUnix) || result.finishedAtUnix < 1 || result.finishedAtUnix > 99999999999) {
        failure.value = 'Unable to verify this result against the preview. Check the target again.'
      } else {
        const finished = new Date(result.finishedAtUnix * 1000).toISOString()
        receipt.value = { status: result.status, finished }
      }
    }
  } catch (error) {
    // Never render arbitrary service messages, provider responses or plan identifiers.
    stale.value = error.status === 409
    if (stale.value) failure.value = 'The preview is out of date. Reload the catalog and check the new revision.'
    else if (error.status === 403) failure.value = rejection('denied')
    else failure.value = read ? rejection() : 'Preview unavailable. Check your access and try again.'
  } finally {
    busy.value = false
    if (failure.value) preview.value = null
    await nextTick()
    heading.value?.focus()
  }
}
</script>

<template>
  <section class="panel obs" aria-labelledby="obs-heading">
    <div class="section-header">
      <h2 id="obs-heading" ref="heading" tabindex="-1"><History :size="19" aria-hidden="true" /> Public OBS build history</h2>
      <span class="status" data-state="Planned"><Eye :size="14" aria-hidden="true" /> Read only</span>
    </div>
    <p>Check a finished job for an exact source revision. History cannot confirm the current build state or publication.</p>
    <div v-if="preview" class="target">
      <div class="meta">{{ receipt ? 'Observed target' : 'Planned target' }} · Tool generation {{ generation }}</div>
      <strong>{{ preview.target.project }} / {{ preview.target.package }}</strong>
      <dl>
        <div><dt>Repository</dt><dd>{{ preview.target.repository }}</dd></div>
        <div><dt>Architecture</dt><dd>{{ preview.target.architecture }}</dd></div>
        <div class="wide"><dt>Source revision · srcmd5</dt><dd><code>{{ preview.target.sourceRevision }}</code></dd></div>
        <div><dt>Destination</dt><dd>{{ preview.destination }}</dd></div>
        <div><dt>Operation</dt><dd><code>{{ preview.operation }}</code></dd></div>
      </dl>
    </div>
    <div v-if="receipt" class="result" :data-code="receipt.status" role="status">
      <strong>Finished job · {{ receipt.status }}</strong>
      <time :datetime="receipt.finished">{{ receipt.finished.slice(0, 19).replace('T', ' ') }} UTC</time>
    </div>
    <div v-if="failure" class="error" role="alert">{{ failure }}</div>
    <p v-if="!receipt && !failure" class="hint">
      {{ preview ? 'Read one public result from OBS. This request cannot start a build or publish changes.' :
        'Preview the target and permissions before contacting OBS.' }}
    </p>
    <div class="actions">
      <button v-if="stale" type="button" class="btn" @click="$emit('reload')">Reload catalog</button>
      <template v-else-if="preview && !receipt">
        <button type="button" class="btn primary" :disabled="busy" @click="request(true)">
          {{ busy ? 'Reading history…' : 'Read build history' }}
        </button>
        <button type="button" class="btn" :disabled="busy" @click="cancel">Cancel preview</button>
      </template>
      <button v-else ref="start" type="button" class="btn" :disabled="busy" @click="request(false)">
        <Search :size="16" aria-hidden="true" /> {{ busy ? 'Checking access…' : 'Preview OBS read' }}
      </button>
    </div>
  </section>
</template>

<style scoped>
.obs h2 { display: flex; align-items: center; gap: .5rem }
.obs h2 svg { flex: none; color: var(--accent) }
.obs .hint { margin-top: .75rem; font-size: .85rem }
.target { margin-top: 1rem; background: var(--paper); border: 1px solid var(--line); border-radius: 10px; padding: 1rem; overflow-wrap: anywhere }
.target strong { display: block; margin: .2rem 0 .75rem }
.target dl { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(14rem, 100%), 1fr)); gap: .7rem 1rem }
.target .wide { grid-column: 1 / -1 }
.target dt { font-size: .78rem; font-weight: 650; color: var(--muted) }
.target dd { margin: .15rem 0 0; font-size: .92rem }
.result { display: flex; justify-content: space-between; gap: .5rem; flex-wrap: wrap; padding: .75rem 1rem; margin-top: .75rem;
  color: var(--info); background: var(--info-soft); border-radius: 8px; font-size: .9rem }
.result[data-code="succeeded"] { color: var(--success); background: var(--success-soft) }
.result[data-code="failed"] { color: var(--danger); background: var(--danger-soft) }
.actions { margin-top: 1rem }
.actions button { min-height: 44px }
@media (max-width: 490px) { .actions button { width: 100% } }
</style>
