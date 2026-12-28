<script setup>
import { computed, ref, onMounted, watch } from 'vue'
import { ArrowLeft, ArrowUpRight, Layers3, Search, ChevronRight, Plus } from 'lucide-vue-next'
import { api, label, catalogLink, useAction } from './shared.js'
import CatalogEditor from './CatalogEditor.vue'
import ObsBuildHistory from './ObsBuildHistory.vue'

const props = defineProps({ id: String, localReview: Boolean, codexPilot: Boolean })
const localSnapshot = computed(() => props.localReview || props.codexPilot)
const entries = ref([]), settings = ref({ types: {}, guard: false }), access = ref({})
const loaded = ref(false), category = ref('Agent'), query = ref(''), editor = ref(false), notice = ref('')
const { busy, error, act } = useAction()
const categories = computed(() => ['All', ...new Set(entries.value.map(e => e.spec.category).sort())])
const selected = computed(() => entries.value.find(e => e.name === props.id))
const showObs = computed(() => !localSnapshot.value && settings.value.obsReadEnabled === true &&
  selected.value?.spec.category === 'Tool' && selected.value.spec.settings?.operation === 'read_obs_build_result')
const filtered = computed(() => entries.value.filter(e =>
  (category.value === 'All' || e.spec.category === category.value) &&
  [label(e), e.spec.description, e.name, ...(e.spec.capabilities || [])].join(' ').toLowerCase().includes(query.value.toLowerCase())))
const binding = ref(null), bindingError = ref(''), checking = ref(false)
const bindingKind = computed(() => selected.value?.registrationKind === 'model' ? 'ModelConfig' : selected.value?.registrationKind === 'gateway' ? 'RemoteMCPServer' : '')
const bindingName = computed(() => selected.value?.spec.settings?.[bindingKind.value === 'ModelConfig' ? 'executorBinding' : 'runtimeBinding'])
watch(() => [props.id, selected.value?.revision], () => { binding.value = null; bindingError.value = '' })
async function verifyBinding() {
  const { name, uid, revision, generation } = selected.value
  checking.value = true
  bindingError.value = ''
  binding.value = null
  try {
    const result = await api('catalog/' + encodeURIComponent(name) + '/verify-binding', { uid, revision, generation })
    if (props.id === name && selected.value?.revision === revision) binding.value = result
  } catch (e) {
    if (props.id === name && selected.value?.revision === revision) {
      bindingError.value = e.status === 403
        ? 'Forbidden (403). The downstream cluster denied this account access to the binding.'
        : (e.status ? '(' + e.status + ') ' : '') + e.message
    }
  } finally { checking.value = false }
}
function bindingValue(value) {
  if (Array.isArray(value)) return value.join(', ') || 'None'
  return value ?? 'Unspecified'
}
const lookup = name => entries.value.find(e => e.name === name)
const pins = e => Object.entries(e.spec.componentVersions || {})
const instructions = computed(() => selected.value?.spec.category === 'Skill' ? (selected.value.spec.settings?.instructions || selected.value.spec.settings?.instruction) : '')
const componentSettings = computed(() => Object.entries(selected.value?.spec.settings || {}).filter(([key]) => !instructions.value || !['instructions', 'instruction'].includes(key)))
function setEntry(e) {
  entries.value = [...entries.value.filter(prev => prev.name !== e.name), e]
}
async function loadAccess(name) {
  access.value = {}
  if (!name || props.codexPilot) return
  try {
    const result = await api('catalog/' + encodeURIComponent(name) + '/access')
    if (props.id === name) access.value = result
  } catch (e) { if (props.id === name) error.value = e.message }
}
async function load() {
  // Drop any previous preview even when the grant changed without a new Tool revision.
  settings.value.obsReadEnabled = false
  // Catalog reading remains available when administration is unavailable.
  entries.value = await api('catalog')
  loaded.value = true
  if (props.codexPilot) return
  settings.value = await api('catalog/registration')
  await loadAccess(props.id)
}
onMounted(() => act(load))
watch(() => props.id, name => { editor.value = false; notice.value = ''; error.value = ''; loadAccess(name) })
function saved(e) {
  editor.value = false
  setEntry(e)
  if (props.id !== e.name) window.location.hash = catalogLink(e.name)
  else notice.value = 'Saved. Inspect the current generation before recording a review.'
}
function review(decision) {
  act(async () => {
    const { name, uid, generation, revision } = selected.value
    const updated = await api('catalog/' + encodeURIComponent(name) + '/review', { decision, uid, generation, revision })
    setEntry(updated)
    notice.value = decision + ' generation ' + generation + '.'
  })
}
</script>
<template>
  <div v-if="error" class="error" role="alert">
    {{ error }} <button class="btn" :disabled="busy" @click="act(load)">Reload catalog</button>
  </div>
  <p v-if="notice" class="notice" role="status">{{ notice }}</p>
  <template v-if="id && selected">
    <a href="#/catalog" class="back"><ArrowLeft :size="15" />Agent catalog</a>
    <header class="page-title">
      <div class="meta">{{ selected.spec.category }} · {{ selected.spec.version }}</div>
      <h1>{{ label(selected) }}</h1><p>{{ selected.spec.description }}</p>
    </header>
    <CatalogEditor v-if="editor" :key="selected.uid" :entry="selected" :entries="entries" :types="settings.types" @cancel="editor = false" @saved="saved" />
    <div v-else class="catalog-grid">
      <div>
        <ObsBuildHistory v-if="showObs" :entry="selected"
          :key="JSON.stringify([selected.name, selected.uid, selected.generation, selected.revision])"
          @reload="act(load)" />
        <section v-if="instructions" class="panel instruction-panel">
          <h2>Skill instructions</h2><pre>{{ instructions }}</pre>
          <small v-if="localSnapshot">Instructions captured in the local plan. Inspect Inputs on the task to verify dispatch.</small>
          <small v-else>Stored in this project's Kubernetes CatalogEntry. A managed run records the selected skill version and instruction digest.</small>
        </section>
        <section class="panel">
          <h2>Configuration</h2>
          <dl class="brief-read">
            <div v-if="localSnapshot"><dt>{{ codexPilot ? 'Local snapshot' : 'Batch snapshot' }}</dt><dd><code>{{ selected.name }}</code></dd></div>
            <template v-else>
              <div><dt>Catalog entry</dt><dd><code>{{ selected.namespace }}/{{ selected.name }}</code> · generation {{ selected.generation }}</dd></div>
              <div><dt>Project state</dt><dd>{{ selected.spec.enabled === undefined ? 'Unspecified' : selected.spec.enabled ? 'Enabled' : 'Disabled' }}</dd></div>
            </template>
            <div><dt>Capabilities</dt><dd>{{ selected.spec.capabilities?.join(', ') || 'None declared' }}</dd></div>
            <div v-for="[key, value] in componentSettings" :key="key"><dt>{{ key }}</dt>
              <dd>{{ typeof value === 'object' ? JSON.stringify(value) : value }}</dd></div>
            <div v-if="selected.spec.reference"><dt>Reference</dt><dd>{{ selected.spec.reference }}</dd></div>
          </dl>
        </section>
      </div>
      <div>
        <section v-if="bindingKind && !localSnapshot" class="panel instruction-panel">
          <h2>Runtime binding</h2>
          <p v-if="bindingName">{{ bindingKind }} · <code>{{ bindingName }}</code></p>
          <p v-else>Set the <code>namespace/name</code> of the installed {{ bindingKind }} to verify this revision.</p>
          <button class="btn" :disabled="checking || !bindingName" @click="verifyBinding">{{ checking ? 'Reading binding…' : 'Verify runtime binding' }}</button>
          <p v-if="bindingError" class="error" role="alert">{{ bindingError }}</p>
          <div v-if="binding" role="status">
            <p><strong>{{ binding.state }}</strong> · runtime generation {{ binding.binding.generation }}</p>
            <dl class="brief-read">
              <div><dt>Runtime UID</dt><dd>{{ binding.binding.uid }}</dd></div>
              <div v-for="check in binding.checks" :key="check.field"><dt>{{ check.field }} · {{ check.result }}</dt>
                <dd v-if="check.result === 'Match'">{{ bindingValue(check.runtime) }}</dd>
                <dd v-else><strong>Catalog</strong> {{ bindingValue(check.catalog) }}<br /><strong>Runtime</strong> {{ bindingValue(check.runtime) }}</dd>
              </div>
            </dl>
          </div>
          <small>Compares declared settings to the Kubernetes object using your Rancher session. Connection or inference traffic is outside this check.</small>
        </section>
        <section v-if="!codexPilot && selected.spec.reviewRequired" class="panel instruction-panel">
          <h2>Revision review</h2>
          <p><strong>{{ selected.reviewState }}</strong> · generation {{ selected.generation }}</p>
          <p v-if="selected.status.decision">Recorded {{ selected.status.decision.toLowerCase() }} for generation
            {{ selected.status.observedGeneration }} by <strong>{{ selected.status.approvedBy }}</strong>.</p>
          <p v-if="!settings.guard" class="notice">The project review policy is unavailable.</p>
          <p v-else-if="access.canReview === false" class="binding-hint">A project reviewer can record a decision for this generation.</p>
          <div class="actions">
            <button v-if="access.canEdit && selected.registrationKind" class="btn" :disabled="busy || !settings.guard" @click="editor = true">Edit revision</button>
            <button v-if="access.canReview && selected.reviewState !== 'Approved'" class="btn primary" :disabled="busy || !settings.guard" @click="review('Approved')">
              Approve generation {{ selected.generation }}</button>
            <button v-if="access.canReview && selected.reviewState !== 'Rejected'" class="btn" :disabled="busy || !settings.guard" @click="review('Rejected')">Reject revision</button>
          </div>
          <p v-if="['Model', 'Tool'].includes(selected.spec.category) || selected.registrationKind === 'gateway'" class="binding-hint">
            A runnable profile also needs compatible runtime bindings and destination access.
          </p>
          <p v-if="selected.registrationKind === 'activity'"><a href="#/connections">Open project connections</a></p>
        </section>
        <section v-if="pins(selected).length" class="panel">
          <h2>Component revisions</h2>
          <a v-for="[name, rev] in pins(selected)" :key="name" class="profile-link" :href="catalogLink(name)">
            <span class="agent-icon"><Layers3 :size="16" /></span>
            <span><strong>{{ lookup(name) ? label(lookup(name)) : name }}</strong>
              <small>{{ lookup(name)?.spec.category }} · {{ rev }}{{ lookup(name)?.spec.version === rev ? '' : ' · Pinned version unavailable' }}</small></span>
            <ChevronRight :size="15" /></a>
        </section>
      </div>
    </div>
  </template>
  <template v-else-if="id && loaded"><a href="#/catalog" class="back">Return to catalog</a><p>Entry unavailable.</p></template>
  <template v-else>
    <header class="page-title">
      <h1>Agent <em>catalog</em></h1>
      <p v-if="localReview">This batch records the local profile, model, harness, runtime and skills. Project approval is separate.</p>
      <p v-else-if="codexPilot">Inspect the profile and component versions pinned for this local Codex pilot.</p>
      <p v-else>Inspect project agents, configure components and review revisions for use.</p>
    </header>
    <div class="tools">
      <label class="search"><Search :size="17" /><input v-model="query" aria-label="Search catalog" type="search" placeholder="Search catalog" /></label>
      <label class="inline">Category<select v-model="category"><option v-for="c in categories" :key="c">{{ c }}</option></select></label>
      <button v-if="settings.canCreate && !editor" class="btn primary" :disabled="!settings.guard" @click="editor = true"><Plus :size="16" />Register component</button>
    </div>
    <p v-if="!localSnapshot && settings.canCreate === false" class="binding-hint">A project catalog curator can register a component.</p>
    <p v-if="settings.canCreate && !settings.guard" class="notice">Registration requires the project component review policy.</p>
    <CatalogEditor v-if="editor" :entries="entries" :types="settings.types" @cancel="editor = false" @saved="saved" />
    <div class="cards">
      <a v-for="e in filtered" :key="e.name" :href="catalogLink(e.name)" class="catalog-card">
        <span class="square-icon"><Layers3 :size="20" /></span>
        <small>{{ e.spec.category }} · {{ e.spec.version }}{{ e.spec.enabled === false ? ' · Disabled' : '' }}{{ e.reviewState ? ' · ' + e.reviewState : '' }}</small>
        <h2>{{ label(e) }}</h2><p>{{ e.spec.description }}</p>
        <span class="text-link">Inspect {{ e.spec.category === 'Agent' ? 'agent' : 'component' }} <ArrowUpRight :size="15" /></span>
      </a>
    </div>
    <p v-if="loaded && !filtered.length" class="empty">No entries match this filter.</p>
  </template>
</template>
<style scoped>
.instruction-panel { margin-bottom: 1rem }
.instruction-panel pre { font: inherit; line-height: 1.55; max-height: none }
.binding-hint { font-size: .85rem; margin-top: 1rem }
.actions { flex-wrap: wrap }
</style>
