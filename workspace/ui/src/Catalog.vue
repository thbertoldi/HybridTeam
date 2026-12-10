<script setup>
import { computed, ref, onMounted } from 'vue'
import { ArrowLeft, ArrowUpRight, Layers3, Search, ChevronRight } from 'lucide-vue-next'
import { api, label, catalogLink } from './shared.js'
const props = defineProps({ id: String })
const entries = ref([]),
  error = ref(''),
  loaded = ref(false),
  category = ref('Agent'),
  query = ref('')
const categories = computed(() => ['All', ...new Set(entries.value.map((e) => e.spec.category).sort())])
const selected = computed(() => entries.value.find((e) => e.name === props.id))
const filtered = computed(() =>
  entries.value.filter(
    (e) =>
      (category.value === 'All' || e.spec.category === category.value) &&
      [label(e), e.spec.description, e.name].join(' ').toLowerCase().includes(query.value.toLowerCase())
  )
)
const lookup = (name) => entries.value.find((e) => e.name === name)
const pins = (e) => Object.entries(e.spec.componentVersions || {})
onMounted(async () => {
  try {
    entries.value = await api('catalog')
  } catch (e) {
    error.value = e.message
  } finally {
    loaded.value = true
  }
})
</script>
<template>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <template v-if="id && selected"
    ><a href="#/catalog" class="back"><ArrowLeft :size="15" />Agent catalog</a>
    <header class="page-title">
      <div class="meta">{{ selected.spec.category }} · {{ selected.spec.version }}</div>
      <h1>{{ label(selected) }}</h1>
      <p>{{ selected.spec.description }}</p>
    </header>
    <div class="catalog-grid">
      <section class="panel">
        <h2>Configuration</h2>
        <dl class="brief-read">
          <div>
            <dt>Project state</dt>
            <dd>{{ selected.spec.enabled ? 'Enabled' : 'Disabled' }}</dd>
          </div>
          <div>
            <dt>Capabilities</dt>
            <dd>{{ selected.spec.capabilities?.join(', ') || 'None declared' }}</dd>
          </div>
          <div v-for="(value, key) in selected.spec.settings" :key="key">
            <dt>{{ key }}</dt>
            <dd>{{ typeof value === 'object' ? JSON.stringify(value) : value }}</dd>
          </div>
          <div>
            <dt>Reference</dt>
            <dd>{{ selected.spec.reference }}</dd>
          </div>
        </dl>
      </section>
      <section v-if="pins(selected).length" class="panel">
        <h2>Component revisions</h2>
        <a v-for="[name, rev] in pins(selected)" :key="name" class="profile-link" :href="catalogLink(name)"
          ><span class="agent-icon"><Layers3 :size="16" /></span
          ><span
            ><strong>{{ lookup(name) ? label(lookup(name)) : name }}</strong
            ><small>{{ lookup(name)?.spec.category }} · {{ rev }}</small></span
          ><ChevronRight :size="15"
        /></a>
      </section>
    </div>
  </template>
  <template v-else-if="id && loaded"
    ><a href="#/catalog" class="back">Return to catalog</a>
    <p>Entry unavailable.</p></template
  >
  <template v-else
    ><header class="page-title">
      <h1>Agent <em>catalog</em></h1>
      <p>Inspect project agents, their components and the revisions they use.</p>
    </header>
    <div class="tools">
      <label class="search"
        ><Search :size="17" /><input
          v-model="query"
          aria-label="Search catalog"
          type="search"
          placeholder="Search catalog" /></label
      ><label class="inline"
        >Category<select v-model="category">
          <option v-for="c in categories" :key="c">{{ c }}</option>
        </select></label
      >
    </div>
    <div class="cards">
      <a v-for="e in filtered" :key="e.name" :href="catalogLink(e.name)" class="catalog-card"
        ><span class="square-icon"><Layers3 :size="20" /></span
        ><small>{{ e.spec.category }} · {{ e.spec.version }}{{ e.spec.enabled ? '' : ' · Disabled' }}</small>
        <h2>{{ label(e) }}</h2>
        <p>{{ e.spec.description }}</p>
        <span class="text-link"
          >Inspect {{ e.spec.category === 'Agent' ? 'agent' : 'component' }} <ArrowUpRight :size="15" /></span
      ></a>
    </div>
    <p v-if="loaded && !filtered.length" class="empty">No entries match this filter.</p>
  </template>
</template>
