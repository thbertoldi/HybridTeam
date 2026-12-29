<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { api, label, useAction } from './shared.js'
import { maxSkillBytes, utf8Bytes } from './skillText.js'
import SkillStarters from './SkillStarters.vue'

const props = defineProps({ types: Object, entries: Array, entry: Object })
const emit = defineEmits(['saved', 'cancel'])
const kind = ref(props.entry?.registrationKind || 'skill')
const form = ref({})
const sites = ref([])
const siteMessage = ref('')
const caps = ref('')
const formType = computed(() => props.types[kind.value])
const instructionBytes = computed(() => kind.value === 'skill' ? utf8Bytes(form.value.settings.instructions || '') : 0)
const tooLarge = computed(() => instructionBytes.value > maxSkillBytes)
const { busy, error, act } = useAction()
const groups = ['Model', 'Harness', 'Runtime', 'Skill', 'Tool', 'KnowledgeSource', 'Permission']
const agentParts = computed(() => groups.map(category => ({
  category, entries: props.entries.filter(e => e.spec.category === category && (e.spec.enabled || e.name in form.value.componentVersions))
})).filter(group => group.entries.length))
const byName = computed(() => new Map(props.entries.map(e => [e.name, e])))
const displayName = ref(null)
const blankSkill = computed(() => !props.entry && kind.value === 'skill' && !caps.value &&
  !form.value.name && !form.value.displayName && !form.value.description && !form.value.reference &&
  form.value.version === '1.0.0' && !Object.values(form.value.settings).some(Boolean))
function fillSkill({ document, instructions }) {
  if (!blankSkill.value) return
  Object.assign(form.value, {
    name: document.name, displayName: document.title, version: document.version,
    description: document.applies, settings: { instructions }, enabled: false,
  })
  caps.value = document.capability
  displayName.value.focus()
}
watch(kind, () => {
  const entry = props.entry
  const spec = entry?.spec || {}
  const settings = Object.fromEntries(formType.value.fields.map(f => [f.key, spec.settings?.[f.key] || f.options[0] || '']))
  form.value = { name: entry?.name || '', displayName: spec.displayName || '', version: spec.version || '1.0.0',
    reference: spec.reference || '', description: spec.description || '', enabled: spec.enabled ?? true, settings,
    componentVersions: { ...spec.componentVersions } }
  caps.value = (spec.capabilities || []).join(', ')
}, { immediate: true })

onMounted(async () => {
  try { sites.value = (await api('connection-sites')).sites }
  catch { siteMessage.value = 'The provider list is unavailable. Use a site ID configured for the project.' }
})
function selectable(control) {
  return props.entries.filter(e => control === 'gateway'
    ? e.registrationKind === 'gateway'
    : e.spec.category === 'Permission')
}
function selectBinding(f, value) {
  const prev = form.value.settings[f.key]
  delete form.value.componentVersions[prev]
  form.value.settings[f.key] = value
  if (value && byName.value.has(value)) form.value.componentVersions[value] = byName.value.get(value).spec.version
}
function togglePin(entry, checked) {
  if (checked) form.value.componentVersions[entry.name] = entry.spec.version
  else delete form.value.componentVersions[entry.name]
}
function save() {
  if (tooLarge.value) return
  act(async () => {
    const draft = { ...form.value, kind: kind.value, capabilities: [...new Set(caps.value.split(',').map(s => s.trim()).filter(Boolean))] }
    let result
    if (props.entry) {
      const { name, uid, revision, generation } = props.entry
      result = await api('catalog/' + encodeURIComponent(name) + '/revision', { draft, uid, revision, generation })
    } else {
      result = await api('catalog', draft)
    }
    emit('saved', result)
  })
}
</script>
<template>
  <section class="panel catalog-form">
    <div class="section-header">
      <h2>{{ entry ? 'Edit revision' : 'Register a component' }}</h2>
      <button class="btn" type="button" @click="emit('cancel')" :disabled="busy">Cancel</button>
    </div>
    <form class="stack-form" @submit.prevent="save">
      <label>Type<select v-model="kind" :disabled="Boolean(entry)">
        <option v-for="(t, key) in types" :key="key" :value="key">{{ t.label }}</option>
      </select></label>
      <details v-if="blankSkill" class="templates">
        <summary>Start from an engineering template</summary>
        <SkillStarters catalog :busy="busy" @copy="fillSkill" />
      </details>
      <div class="editor-pair">
        <label>Display name<input ref="displayName" v-model.trim="form.displayName" required maxlength="160" /></label>
        <label>Catalog identifier<input v-model.trim="form.name" :disabled="Boolean(entry)" required maxlength="253"
          pattern="[a-z0-9]([a-z0-9.\-]*[a-z0-9])?" placeholder="project-component" /></label>
      </div>
      <label>Version<input v-model.trim="form.version" required maxlength="254" /></label>
      <label>Purpose<textarea v-model="form.description" rows="2" maxlength="4096"></textarea></label>
      <label v-for="f in formType.fields" :key="f.key">{{ f.label }}
        <textarea v-if="f.control === 'textarea'" v-model="form.settings[f.key]" :required="f.required" rows="8"
          :maxlength="kind === 'skill' && f.key === 'instructions' ? undefined : 4096"></textarea>
        <select v-else-if="f.control === 'gateway' || f.control === 'permission'" :value="form.settings[f.key]"
          :required="f.required" @change="selectBinding(f, $event.target.value)">
          <option value="">Select a revision</option>
          <option v-for="e in selectable(f.control)" :value="e.name" :key="e.name">{{ label(e) }} · {{ e.spec.version }}</option>
        </select>
        <select v-else-if="f.control === 'site' && sites.length" v-model="form.settings[f.key]" required>
          <option value="">Select a provider</option>
          <option v-for="site in sites" :key="site.id" :value="site.id">{{ site.name }}</option>
        </select>
        <select v-else-if="f.options.length" v-model="form.settings[f.key]" :required="f.required">
          <option v-for="opt in f.options" :key="opt">{{ opt }}</option>
        </select>
        <input v-else v-model="form.settings[f.key]" :required="f.required" :type="f.control === 'url' ? 'url' : 'text'" maxlength="4096" />
        <small v-if="f.hint">{{ f.hint }}</small>
        <small v-if="f.control === 'site' && siteMessage">{{ siteMessage }}</small>
      </label>
      <small v-if="kind === 'skill'">Instructions use {{ instructionBytes }} of {{ maxSkillBytes }} UTF-8 bytes. Model context limits apply separately.</small>
      <p v-if="tooLarge" class="error" role="alert">Instructions exceed the 256 KiB inline limit. Your text is intact.</p>
      <p v-if="kind === 'permission'" class="notice">The destination administrator must grant this operation to the named identity. Registration records the intended scope.</p>
      <fieldset v-if="kind === 'agent'">
        <legend>Component revisions</legend>
        <div v-for="group in agentParts" :key="group.category" class="pin-group">
          <strong>{{ group.category }}</strong>
          <label v-for="e in group.entries" :key="e.name" class="inline">
            <input type="checkbox" :checked="e.name in form.componentVersions" @change="togglePin(e, $event.target.checked)" />
            {{ label(e) }} · {{ e.spec.version }}<span v-if="e.reviewState"> · {{ e.reviewState }}</span>
          </label>
        </div>
      </fieldset>
      <label>Capabilities<input v-model="caps" :required="kind === 'skill'" placeholder="docs.write, code.review" />
        <small>{{ kind === 'agent' ? 'Selected skills contribute their capabilities automatically.' : 'Separate capability names with commas.' }}</small>
      </label>
      <label>Artifact reference<input v-model.trim="form.reference" maxlength="2048" />
        <small>Optional revision URI or digest. An empty field uses the catalog identifier and version.</small>
      </label>
      <label class="inline"><input type="checkbox" v-model="form.enabled" /> Offer this revision after approval</label>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <button class="btn primary" :disabled="busy || tooLarge">{{ busy ? 'Saving…' : 'Save for review' }}</button>
    </form>
  </section>
</template>
<style scoped>
.catalog-form { max-width: 780px; margin-bottom: 1.5rem }
.templates { padding: .9rem; background: var(--paper); border-radius: 10px }
.templates > summary { cursor: pointer; font-weight: 600 }
.templates[open] > summary { margin-bottom: .75rem }
.editor-pair { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,210px),1fr)); gap: 1rem }
.pin-group { margin: .65rem 0 }
.pin-group strong { display:block; margin-bottom:.25rem }
.pin-group label { margin: .3rem 0 }
</style>
