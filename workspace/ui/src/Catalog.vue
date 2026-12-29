<script setup>
import { computed, nextTick, ref, onMounted, watch } from 'vue'
import { ArrowLeft, ListChecks, Cable, ArrowUpRight } from 'lucide-vue-next'
import { t } from './locale.js'
import { stateName } from './CatalogFields.js'
import CatalogList from './CatalogList.vue'
import CatalogProfile from './CatalogProfile.vue'
import './Catalog.css'
import { api, catalogLink, useAction } from './shared.js'
import CatalogEditor from './CatalogEditor.vue'
import ObsBuildHistory from './ObsBuildHistory.vue'

const props = defineProps({ id: String, localReview: Boolean, codexPilot: Boolean })
const localSnapshot = computed(() => props.localReview || props.codexPilot)
const entries = ref([]), settings = ref({ types: {}, guard: false }), access = ref({})
const loaded = ref(false), category = ref('All'), query = ref(''), editor = ref(false), notice = ref('')
const { busy, error, act } = useAction()
const byName = computed(() => new Map(entries.value.map(e => [e.name, e])))
const selected = computed(() => byName.value.get(props.id))
const root = ref(null)
const parentName = ref('')
let listOrigin = ''
const parent = computed(() => byName.value.get(parentName.value))
watch(() => props.id, (name, previous) => {
  const origin = byName.value.get(previous)
  const version = selected.value?.spec.version
  parentName.value = version && origin?.spec.componentVersions?.[name] === version ? previous : ''
  if (!previous) listOrigin = name
  editor.value = false
  notice.value = ''
  error.value = ''
  loadAccess(name)
  if (!name && listOrigin) nextTick(() => {
    const links = root.value?.querySelectorAll('.cat-collection a') || []
    Array.from(links).find(link => link.hash === catalogLink(listOrigin))?.focus()
  })
})
const showObs = computed(() => !localSnapshot.value && settings.value.obsReadEnabled === true &&
  selected.value?.spec.category === 'Tool' && selected.value.spec.settings?.operation === 'read_obs_build_result')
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
        ? t('Forbidden (403). The downstream cluster denied this account access to the binding.', 'Acesso negado (403). O cluster de destino recusou o acesso desta conta ao vínculo.')
        : (e.status ? '(' + e.status + ') ' : '') + e.message
    }
  } finally { checking.value = false }
}
function bindingValue(value) {
  if (Array.isArray(value)) return value.join(', ') || t('None', 'Nenhum')
  return value ?? t('Unspecified', 'Não informado')
}
function setEntry(e) {
  entries.value = [...entries.value.filter(prev => prev.name !== e.name), e]
}
async function loadAccess(name) {
  access.value = {}
  if (!name || localSnapshot.value) return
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
  if (localSnapshot.value) return
  settings.value = await api('catalog/registration')
  await loadAccess(props.id)
}
onMounted(() => act(load))
function cancelEditor() {
  editor.value = false
  nextTick(() => root.value?.querySelector('[data-catalog-edit]')?.focus())
}
function saved(e) {
  editor.value = false
  setEntry(e)
  if (props.id !== e.name) window.location.hash = catalogLink(e.name)
  else notice.value = t('Saved. Inspect the current generation before recording a review.', 'Alterações salvas. Confira a geração atual antes de registrar a revisão.')
}
function review(decision) {
  act(async () => {
    const { name, uid, generation, revision } = selected.value
    const updated = await api('catalog/' + encodeURIComponent(name) + '/review', { decision, uid, generation, revision })
    setEntry(updated)
    if (props.id === name) notice.value = t(decision + ' generation ' + generation + '.', 'Geração ' + generation + ' ' + stateName(decision).toLowerCase() + '.')
  })
}
</script>
<template>
  <div ref="root" class="catalog-view">
    <div v-if="error" class="error" role="alert">
      {{ error }} <button class="btn" :disabled="busy" @click="act(load)">{{ t('Reload catalog', 'Recarregar catálogo') }}</button>
    </div>
    <p v-if="notice" class="notice" role="status">{{ notice }}</p>
    <p v-if="!loaded && !error" role="status">{{ t('Loading catalog…', 'Carregando catálogo…') }}</p>
    <CatalogProfile v-else-if="id && selected" :key="selected.name" :entry="selected" :by-name="byName"
      :parent="parent" :codex-pilot="codexPilot" :local-review="localReview">
      <template v-if="editor" #editor>
        <CatalogEditor :key="selected.uid" :entry="selected" :entries="entries" :types="settings.types"
          @cancel="cancelEditor" @saved="saved" />
      </template>
      <template v-if="showObs" #history>
        <ObsBuildHistory :entry="selected" :key="JSON.stringify([selected.name, selected.uid, selected.generation, selected.revision])"
          @reload="act(load)" />
      </template>
      <template v-if="!localSnapshot && (bindingKind || selected.spec.reviewRequired)" #controls>
        <section v-if="bindingKind" class="cat-surface cat-controls">
          <h2><Cable :size="19" aria-hidden="true" />{{ t('Runtime binding', 'Vínculo de execução') }}</h2>
          <p v-if="bindingName">{{ bindingKind }} · <code>{{ bindingName }}</code></p>
          <p v-else>{{ t('Set the namespace/name of the installed', 'Informe namespace/nome do recurso instalado') }} {{ bindingKind }}
            {{ t('to verify this revision.', 'para verificar esta revisão.') }}</p>
          <button class="btn" :disabled="checking || !bindingName" @click="verifyBinding">
            {{ checking ? t('Reading binding…', 'Lendo vínculo…') : t('Verify runtime binding', 'Verificar vínculo de execução') }}
          </button>
          <p v-if="bindingError" class="error" role="alert">{{ bindingError }}</p>
          <div v-if="binding" role="status">
            <p><strong>{{ binding.state }}</strong> · {{ t('runtime generation', 'geração no ambiente') }} {{ binding.binding.generation }}</p>
            <dl class="cat-table">
              <div><dt>{{ t('Runtime UID', 'UID no ambiente') }}</dt><dd>{{ binding.binding.uid }}</dd></div>
              <div v-for="check in binding.checks" :key="check.field"><dt>{{ check.field }} · {{ check.result }}</dt>
                <dd v-if="check.result === 'Match'">{{ bindingValue(check.runtime) }}</dd>
                <dd v-else><strong>{{ t('Catalog', 'Catálogo') }}</strong> {{ bindingValue(check.catalog) }}<br />
                  <strong>{{ t('Runtime', 'Ambiente') }}</strong> {{ bindingValue(check.runtime) }}</dd>
              </div>
            </dl>
          </div>
          <p class="cat-note">{{ t('Compares settings with the Kubernetes object using your Rancher session. It does not test connections or inference.', 'Compara a configuração com o objeto Kubernetes usando sua sessão do Rancher. A verificação não testa conexões nem inferência.') }}</p>
        </section>
        <section v-if="selected.spec.reviewRequired" class="cat-surface cat-controls">
          <h2><ListChecks :size="19" aria-hidden="true" />{{ t('Revision review', 'Revisão do componente') }}</h2>
          <p><strong>{{ stateName(selected.reviewState) }}</strong> · {{ t('generation', 'geração') }} {{ selected.generation }}</p>
          <p v-if="selected.status?.decision">{{ t('Decision', 'Decisão') }} · {{ stateName(selected.status.decision) }} ·
            {{ t('generation', 'geração') }} {{ selected.status.observedGeneration }} · <strong>{{ selected.status.approvedBy }}</strong></p>
          <p v-if="!settings.guard" class="notice">{{ t('The project review policy is unavailable.', 'A política de revisão do projeto está indisponível.') }}</p>
          <p v-else-if="access.canReview === false" class="cat-note">{{ t('A project reviewer can record a decision for this generation.', 'Um revisor do projeto pode registrar uma decisão para esta geração.') }}</p>
          <div v-if="access.canReview || (access.canEdit && selected.registrationKind)" class="actions">
            <button v-if="access.canEdit && selected.registrationKind" class="btn" data-catalog-edit :disabled="busy || !settings.guard" @click="editor = true">{{ t('Edit revision', 'Editar revisão') }}</button>
            <button v-if="access.canReview && selected.reviewState !== 'Approved'" class="btn primary" :disabled="busy || !settings.guard" @click="review('Approved')">
              {{ t('Approve generation', 'Aprovar geração') }} {{ selected.generation }}</button>
            <button v-if="access.canReview && selected.reviewState !== 'Rejected'" class="btn" :disabled="busy || !settings.guard" @click="review('Rejected')">{{ t('Reject revision', 'Rejeitar revisão') }}</button>
          </div>
          <p v-if="['Model', 'Tool'].includes(selected.spec.category) || selected.registrationKind === 'gateway'" class="cat-note">
            {{ t('A runnable profile also needs compatible runtime bindings and destination access.', 'Para executar, o perfil também precisa de vínculos compatíveis e de acesso ao destino.') }}
          </p>
          <a v-if="selected.registrationKind === 'activity'" class="cat-back" href="#/connections">
            {{ t('Open project connections', 'Abrir conexões do projeto') }}<ArrowUpRight :size="16" aria-hidden="true" />
          </a>
        </section>
      </template>
    </CatalogProfile>
    <template v-else-if="id && loaded">
      <a href="#/catalog" class="cat-back"><ArrowLeft :size="17" aria-hidden="true"/>{{ t('Return to catalog', 'Voltar ao catálogo') }}</a>
      <p>{{ t('Entry unavailable.', 'Item indisponível.') }}</p>
    </template>
    <template v-else-if="loaded">
      <template v-if="editor">
        <h1>{{ t('Catalog', 'Catálogo') }}</h1>
        <CatalogEditor :entries="entries" :types="settings.types" @cancel="cancelEditor" @saved="saved" />
      </template>
      <CatalogList v-else v-model:category="category" v-model:query="query" :entries="entries" :by-name="byName"
        :settings="settings" :codex-pilot="codexPilot" :local-review="localReview" @register="editor = true" />
    </template>
  </div>
</template>
