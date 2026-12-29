<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { FilePenLine, Plus, Save } from 'lucide-vue-next'
import { t } from './locale.js'
import { fieldName, stateName, typeName } from './CatalogFields.js'
import { api, label, useAction } from './shared.js'
import { maxSkillBytes, utf8Bytes } from './skillText.js'
import SkillStarters from './SkillStarters.vue'

const props = defineProps({ types: Object, entries: Array, entry: Object })
const emit = defineEmits(['saved', 'cancel'])
const kind = ref(props.entry?.registrationKind || (props.types.skill ? 'skill' : Object.keys(props.types)[0]))
const form = ref({})
const sites = ref([])
const siteError = ref(false)
const heading = ref(null)
const registeredTypes = {
  skill: 'Skill', model: 'API de modelo', agent: 'Perfil de execução', gateway: 'Gateway MCP',
  tool: 'Operação MCP', activity: 'Fonte de atividade', knowledge: 'Fonte de conhecimento', permission: 'Permissão de destino',
}
const hints = {
  credentialSecret: 'Nome de um Secret do Kubernetes no namespace do vínculo. Configure o valor no destino.',
  scopeRequiredTerms: 'Separe as expressões por vírgulas. A primeira deve aparecer no resultado esperado. Deixe ambos os campos de escopo em branco para uma skill geral.',
  scopeExcludedTerms: 'Por exemplo, prévia, obsoleto. A verificação inclui o pedido e o material enviado.',
  provider: 'Use o provedor configurado no ModelConfig do ambiente.',
  executorBinding: 'Namespace/nome do vínculo do modelo no Kubernetes.',
  runtimeBinding: 'Namespace/nome do vínculo do gateway no Kubernetes.',
  evidenceSkill: 'Escolha uma skill com evidence.prepare para incluí-la em todas as entregas deste perfil.',
}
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
  const settings = Object.fromEntries(formType.value.fields.map(f => [f.key, spec.settings?.[f.key] ?? f.options?.[0] ?? '']))
  form.value = { name: entry?.name || '', displayName: spec.displayName || '', version: spec.version || '1.0.0',
    reference: spec.reference || '', description: spec.description || '', enabled: spec.enabled ?? true, settings,
    componentVersions: { ...spec.componentVersions } }
  caps.value = (spec.capabilities || []).join(', ')
}, { immediate: true })

onMounted(() => heading.value.focus())
watch(formType, async type => {
  if (!type.fields.some(f => f.control === 'site') || sites.value.length) return
  siteError.value = false
  try { sites.value = (await api('connection-sites')).sites }
  catch { siteError.value = true }
}, { immediate: true })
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
      <h2 ref="heading" tabindex="-1">
        <component :is="entry ? FilePenLine : Plus" :size="20" aria-hidden="true" />
        {{ entry ? t('Edit revision', 'Editar revisão') : t('Register a component', 'Cadastrar componente') }}
      </h2>
    </div>
    <form class="stack-form" :aria-busy="busy" @submit.prevent="save">
      <div class="editor-pair">
        <label>{{ t('Type', 'Tipo') }}<select v-model="kind" :disabled="Boolean(entry)">
          <option v-for="(option, key) in types" :key="key" :value="key">{{ t(option.label, registeredTypes[key] || option.label) }}</option>
        </select></label>
        <label>{{ t('Version', 'Versão') }}<input v-model.trim="form.version" required maxlength="254" /></label>
      </div>
      <details v-if="blankSkill" class="templates">
        <summary>{{ t('Start from an engineering template', 'Usar um modelo de engenharia') }}</summary>
        <SkillStarters catalog :busy="busy" @copy="fillSkill" />
      </details>
      <div class="editor-pair">
        <label>{{ t('Display name', 'Nome de exibição') }}<input ref="displayName" v-model.trim="form.displayName" required maxlength="160" /></label>
        <label>{{ t('Catalog identifier', 'Identificador do catálogo') }}<input v-model.trim="form.name" :disabled="Boolean(entry)" required maxlength="253"
          pattern="[a-z0-9]([a-z0-9.\-]*[a-z0-9])?" :placeholder="t('project-component', 'componente-do-projeto')" /></label>
      </div>
      <label>{{ t('Purpose', 'Finalidade') }}<textarea v-model="form.description" rows="2" maxlength="4096"></textarea></label>
      <label v-for="f in formType.fields" :key="f.key">{{ fieldName(f.key, f.label) }}
        <textarea v-if="f.control === 'textarea'" v-model="form.settings[f.key]" :class="{ instructions: f.key === 'instructions' }" :required="f.required" rows="8"
          :maxlength="kind === 'skill' && f.key === 'instructions' ? undefined : 4096"></textarea>
        <select v-else-if="f.control === 'gateway' || f.control === 'permission'" :value="form.settings[f.key]"
          :required="f.required" @change="selectBinding(f, $event.target.value)">
          <option value="">{{ t('Select a revision', 'Selecione uma revisão') }}</option>
          <option v-for="e in selectable(f.control)" :value="e.name" :key="e.name">{{ label(e) }} · {{ e.spec.version }}</option>
        </select>
        <select v-else-if="f.control === 'site' && sites.length" v-model="form.settings[f.key]" required>
          <option value="">{{ t('Select a provider', 'Selecione um provedor') }}</option>
          <option v-for="site in sites" :key="site.id" :value="site.id">{{ site.name }}</option>
        </select>
        <select v-else-if="f.options?.length" v-model="form.settings[f.key]" :required="f.required">
          <option v-for="opt in f.options" :key="opt">{{ opt }}</option>
        </select>
        <input v-else v-model="form.settings[f.key]" :required="f.required" :type="f.control === 'url' ? 'url' : 'text'" maxlength="4096" />
        <small v-if="f.hint">{{ t(f.hint, hints[f.key] || f.hint) }}</small>
        <small v-if="f.control === 'site' && siteError">{{ t('The provider list is unavailable. Use a site ID configured for the project.', 'Lista indisponível. Use o ID de um site configurado no projeto.') }}</small>
      </label>
      <small v-if="kind === 'skill'">{{ t('Instructions use', 'Instruções') }} {{ instructionBytes }} {{ t('of', 'de') }} {{ maxSkillBytes }} {{ t('UTF-8 bytes. Model context limits apply separately.', 'bytes UTF-8. O modelo tem limites de contexto próprios.') }}</small>
      <p v-if="tooLarge" class="error" role="alert">{{ t('Instructions exceed the 256 KiB inline limit. Your text is intact.', 'As instruções ultrapassam o limite de 256 KiB. Seu texto foi preservado.') }}</p>
      <p v-if="kind === 'permission'" class="notice">{{ t('The destination administrator must grant this operation to the named identity. Registration records the intended scope.', 'O cadastro registra o escopo pretendido. O administrador do destino precisa conceder a operação à identidade indicada.') }}</p>
      <fieldset v-if="kind === 'agent'">
        <legend>{{ t('Component revisions', 'Versões dos componentes') }}</legend>
        <div v-for="group in agentParts" :key="group.category" class="pin-group">
          <strong>{{ typeName(group.category) }}</strong>
          <label v-for="e in group.entries" :key="e.name" class="inline">
            <input type="checkbox" :checked="e.name in form.componentVersions" @change="togglePin(e, $event.target.checked)" />
            <span>{{ label(e) }} · {{ e.spec.version }}<template v-if="e.reviewState"> · {{ stateName(e.reviewState) }}</template></span>
          </label>
        </div>
      </fieldset>
      <label>{{ t('Capabilities', 'Capacidades') }}<input v-model="caps" :required="kind === 'skill'" placeholder="docs.write, code.review" />
        <small>{{ kind === 'agent' ? t('Selected skills contribute their capabilities automatically.', 'As capacidades das skills selecionadas são incluídas automaticamente.') : t('Separate capability names with commas.', 'Separe as capacidades por vírgulas.') }}</small>
      </label>
      <label>{{ t('Artifact reference', 'Referência do artefato') }}<input v-model.trim="form.reference" maxlength="2048" />
        <small>{{ t('Optional revision URI or digest. An empty field uses the catalog identifier and version.', 'URI ou resumo criptográfico da revisão, opcional. Por padrão, são usados o identificador e a versão.') }}</small>
      </label>
      <label class="inline"><input type="checkbox" v-model="form.enabled" /> {{ t('Offer this revision after approval', 'Disponibilizar esta revisão após aprovação') }}</label>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <footer class="actions">
        <button class="btn" type="button" @click="emit('cancel')" :disabled="busy">{{ t('Cancel', 'Cancelar') }}</button>
        <button class="btn primary" :disabled="busy || tooLarge">
          <Save :size="17" aria-hidden="true" />{{ busy ? t('Saving…', 'Salvando…') : t('Save for review', 'Salvar para revisão') }}
        </button>
      </footer>
    </form>
  </section>
</template>
<style scoped>
.catalog-form { max-width: 54rem; margin: 1.25rem 0 }
.catalog-form .stack-form label, .catalog-form legend { font-size: .93rem }
.catalog-form :is(input:not([type=checkbox]), select, textarea) { border-radius: 12px; min-height: 44px; border-color: var(--cat-border) }
.catalog-form textarea { max-height: var(--cat-scroll); min-height: 5rem }
.catalog-form textarea.instructions { font-family: ui-monospace, monospace; overflow-wrap: anywhere }
.catalog-form small { font-size: .88rem; font-weight: 460; line-height: 1.5; color: var(--muted) }
.catalog-form .inline { min-height: 44px; cursor: pointer; display: grid; grid-template-columns: auto 1fr }
.catalog-form input[type=checkbox] { width: 1.2rem; height: 1.2rem }
.catalog-form fieldset { max-height: var(--cat-scroll); overflow: auto; border-radius: 12px }
.catalog-form .actions { justify-content: flex-end; flex-wrap: wrap; border-top: 1px solid var(--line); padding-top: 1rem }
.templates { padding: 0 .9rem; background: var(--paper); border-radius: 12px }
.templates > summary { min-height: 44px; padding: .75rem 0; font-weight: 600; color: var(--accent) }
.templates[open] { padding-bottom: 1rem }
.editor-pair { display: grid; grid-template-columns: repeat(auto-fit,minmax(min(100%,210px),1fr)); gap: 1rem }
.pin-group { margin: .65rem 0 }
.pin-group strong { display: block; margin-bottom: .25rem }
.pin-group .inline:has(input:checked) { color: var(--accent); background: var(--accent-soft); border-radius: 10px }
</style>
