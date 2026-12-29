<script setup>
import { computed, ref } from 'vue'
import { ArrowRight, ChevronRight, Cpu, Search, X, Plus, Blocks } from 'lucide-vue-next'
import { t } from './locale.js'
import { catalogLink, label } from './shared.js'
import { capabilityName, compactFacts, configuration, descriptionText, entryIcon, fieldValue, stateName, typeName } from './CatalogFields.js'

const props = defineProps({ entries: Array, byName: Map, settings: Object, localReview: Boolean, codexPilot: Boolean })
defineEmits(['register'])
const query = defineModel('query')
const category = defineModel('category')
const search = ref(null)
const normalize = text => text.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim()
const types = computed(() => ['All', ...[...new Set(props.entries.map(e => e.spec.category))]
  .sort((a, b) => typeName(a).localeCompare(typeName(b)))])
const typeLabel = key => key === 'All' ? t('All', 'Tudo') : typeName(key)
const matches = computed(() => {
  const term = normalize(query.value)
  return props.entries.filter(entry => {
    if (!term) return true
    const spec = entry.spec
    const caps = spec.capabilities || []
    return normalize([entry.name, label(entry), spec.description, descriptionText(spec), spec.category, typeName(spec.category),
      spec.version, ...caps, ...caps.map(capabilityName), ...compactFacts(spec),
      ...Object.keys(spec.componentVersions || {}), ...Object.entries(configuration(entry, props.byName))
        .filter(([key, value]) => !['instructions', 'instruction'].includes(key) && typeof value === 'string')
        .flatMap(([key, value]) => [value, fieldValue(key, value)])].join(' ')).includes(term)
  })
})
const count = type => type === 'All' ? matches.value.length : matches.value.filter(e => e.spec.category === type).length
const filtered = computed(() => matches.value.filter(e => category.value === 'All' || category.value === e.spec.category))
const agents = computed(() => filtered.value.filter(e => e.spec.category === 'Agent').map(entry => ({
  entry, settings: configuration(entry, props.byName), pins: Object.keys(entry.spec.componentVersions || {}).length,
})))
const components = computed(() => filtered.value.filter(e => e.spec.category !== 'Agent')
  .sort((a, b) => a.spec.category.localeCompare(b.spec.category) || label(a).localeCompare(label(b))))
function clearSearch() {
  query.value = ''
  search.value.focus()
}
</script>

<template>
  <header class="cat-toolbar">
    <h1>{{ t('Catalog', 'Catálogo') }}</h1>
    <div class="cat-tools">
      <div class="cat-search">
        <Search :size="19" aria-hidden="true"/>
        <input ref="search" v-model="query" type="search" :aria-label="t('Search catalog', 'Pesquisar no catálogo')"
          :placeholder="t('Search catalog', 'Pesquisar no catálogo')" />
        <button v-if="query" type="button" :aria-label="t('Clear search', 'Limpar pesquisa')" @click="clearSearch">
          <X :size="18" aria-hidden="true" />
        </button>
      </div>
      <button v-if="settings.canCreate" class="btn primary" data-catalog-edit :disabled="!settings.guard" @click="$emit('register')">
        <Plus :size="18" aria-hidden="true" />{{ t('Register component', 'Cadastrar componente') }}
      </button>
    </div>
  </header>
  <p v-if="localReview" class="cat-note">{{ t('This batch records the planned versions. Project approval is separate.', 'O lote registra as versões planejadas. A aprovação do projeto é separada.') }}</p>
  <p v-if="!localReview && !codexPilot && settings.canCreate === false" class="cat-note">{{ t('A project catalog curator can register a component.', 'A curadoria do projeto pode cadastrar componentes.') }}</p>
  <p v-if="settings.canCreate && !settings.guard" class="notice">{{ t('Registration requires the project component review policy.', 'O cadastro requer a política de revisão de componentes do projeto.') }}</p>
  <div class="cat-filters" role="group" :aria-label="t('Category', 'Categoria')">
    <button v-for="key in types" :key="key" :aria-pressed="key === category" @click="category = key">
      {{ typeLabel(key) }} <span>{{ count(key) }}</span>
    </button>
  </div>
  <select v-model="category" class="cat-select" :aria-label="t('Category', 'Categoria')">
    <option v-for="key in types" :key="key" :value="key">{{ typeLabel(key) }} ({{ count(key) }})</option>
  </select>
  <div class="cat-sr" role="status">{{ t('Results', 'Resultados') }} {{ filtered.length }}</div>
  <section v-if="agents.length" class="cat-collection" aria-labelledby="cat-agents">
    <h2 id="cat-agents">{{ t('Agents', 'Agentes') }}</h2>
    <div class="cat-agents">
      <a v-for="{entry, settings: config, pins} in agents" :key="entry.name" class="cat-agent cat-link" :href="catalogLink(entry.name)">
        <div class="cat-id">
          <span class="cat-icon" :class="{ mint: entry.spec.capabilities?.includes('docs.write') }">
            <component :is="entryIcon(entry.spec)" :size="24" aria-hidden="true" />
          </span>
          <div>
            <h3>{{ label(entry) }}</h3>
            <span class="cat-meta">{{ entry.spec.version }}
              <template v-if="entry.spec.enabled === false"> · {{ t('Disabled', 'Desativado') }}</template>
              <template v-if="entry.reviewState"> · {{ stateName(entry.reviewState) }}</template>
            </span>
          </div>
          <ArrowRight class="cat-arrow" :size="19" aria-hidden="true" />
        </div>
        <p v-if="entry.spec.description || entry.spec.capabilities?.length" class="cat-description">{{ descriptionText(entry.spec) || entry.spec.capabilities.map(capabilityName).join(' · ') }}</p>
        <div v-if="config.requestedModel || config.model || config.output || pins" class="cat-facts">
          <span v-if="config.requestedModel || config.model">
            <Cpu :size="16" aria-hidden="true" /><span class="cat-sr">{{ config.requestedModel ? t('Requested model', 'Modelo solicitado') : t('Model', 'Modelo') }}</span>
            {{ config.requestedModel || config.model }}
          </span>
          <span v-if="config.output || pins">
            <Blocks :size="16" aria-hidden="true" />{{ config.output ? fieldValue('output', config.output) : t('Components', 'Componentes') + ' · ' + pins }}
          </span>
        </div>
      </a>
    </div>
  </section>
  <section v-if="components.length" class="cat-collection" aria-labelledby="cat-components">
    <h2 id="cat-components">{{ t('Components', 'Componentes') }}</h2>
    <div class="cat-surface cat-rows">
      <a v-for="entry in components" :key="entry.name" :href="catalogLink(entry.name)" class="cat-row cat-link">
        <span class="cat-icon" :data-type="entry.spec.category">
          <component :is="entryIcon(entry.spec)" :size="20" aria-hidden="true" />
        </span>
        <div>
          <h3>{{ label(entry) }}</h3>
          <div class="cat-meta">{{ typeName(entry.spec.category) }}<template v-if="entry.spec.version && entry.spec.version !== label(entry)"> · {{ entry.spec.version }}</template></div>
        </div>
        <div class="cat-preview">{{ compactFacts(entry.spec).filter(Boolean).join(' · ') || descriptionText(entry.spec) }}</div>
        <span v-if="entry.spec.enabled === false || entry.reviewState" class="cat-state">
          {{ [entry.spec.enabled === false && t('Disabled', 'Desativado'), stateName(entry.reviewState)].filter(Boolean).join(' · ') }}
        </span>
        <ChevronRight class="cat-arrow" :size="18" aria-hidden="true" />
      </a>
    </div>
  </section>
  <div v-if="!filtered.length" class="cat-empty">
    <Search :size="25" aria-hidden="true" />
    <p>{{ entries.length ? t('No entries match this filter.', 'Nenhum item corresponde ao filtro.') : t('The catalog is empty.', 'O catálogo está vazio.') }}</p>
    <button v-if="query || category !== 'All'" class="btn" @click="category = 'All'; clearSearch()">{{ t('Clear filters', 'Limpar filtros') }}</button>
  </div>
</template>
