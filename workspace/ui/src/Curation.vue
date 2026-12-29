<script setup>
import { computed, nextTick, onActivated, ref, watch } from 'vue'
import {
  ArrowLeft, ArrowRight, ArrowUpRight, BookOpen, ChevronRight, CircleCheck, Copy, FileCode2,
  FilePenLine, FolderOpen, History, Layers, LibraryBig, PanelsTopLeft, Plus, RefreshCw, Search,
  Sparkles, SquarePen,
} from 'lucide-vue-next'
import { api, catalogLink, useAction } from './shared.js'
import { pt, t } from './locale.js'
import { templateTitle } from './CurationStarters.js'
import {
  blank, changed, duplicate, fromProfile, inProgress, keyFor, kindName, originLabel, publication, stateName,
} from './CurationDocuments.js'
import MemorySuggestions from './MemorySuggestions.vue'
import SkillStarters from './SkillStarters.vue'
import CurationEditor from './CurationEditor.vue'
import CurationDeliveries from './CurationDeliveries.vue'

const props = defineProps({ persistent: Boolean, task: String, canSuggest: Boolean, learning: Boolean, caseExport: Boolean, owner: String })
const { act, busy: loading, error } = useAction()
const writing = ref(false)
const busy = computed(() => loading.value || writing.value)
const catalog = ref([])
const skills = computed(() => catalog.value.filter(entry => entry.spec.category === 'Skill'))
const rows = ref([])
const library = computed(() => rows.value.filter(publication))
const drafts = computed(() => rows.value.filter(inProgress))
const archived = computed(() => rows.value.filter(row => !publication(row) && !inProgress(row)))
const linked = computed(() => rows.value.filter(row => props.task && row.saved?.origin?.task === props.task))
const canReview = computed(() => props.persistent && (props.learning || props.caseExport) && !!props.owner)
const tabs = computed(() => [
  { id: 'library', title: t('Library', 'Biblioteca'), icon: LibraryBig, count: library.value.length },
  { id: 'drafts', title: t('Drafts', 'Rascunhos'), icon: FilePenLine, count: drafts.value.length },
  ...(canReview.value ? [{ id: 'deliveries', title: t('Deliveries', 'Entregas'), icon: Sparkles }] : []),
  { id: 'templates', title: t('Templates', 'Modelos'), icon: PanelsTopLeft },
  { id: 'profiles', title: t('Profile skills', 'Skills de perfil'), icon: Layers },
])
const tab = ref('library')
const selected = ref(null)
const publishedView = ref(false)
const creating = ref(null)
const nameInput = ref(null)
const heading = ref(null)
const filter = ref('')
const query = ref('')
const result = ref(null)
const lookupError = ref('')
const refreshKey = ref(0)
const loaded = ref(false)
const deliveryOnly = computed(() => props.task && tab.value === 'deliveries' && !canReview.value)
const headingText = computed(() => ({
  library: t('Project library', 'Biblioteca do projeto'),
  drafts: t('Work in progress', 'Em andamento'),
  templates: t('Starting templates', 'Modelos de partida'),
  profiles: t('Skills in your profile', 'Skills do seu perfil'),
  deliveries: t('Learn from a delivery', 'Aprender com uma entrega'),
})[tab.value])
const matches = text => text.toLocaleLowerCase().includes(filter.value.trim().toLocaleLowerCase())
const list = computed(() => {
  const items = tab.value === 'library' ? library.value : deliveryOnly.value ? linked.value : drafts.value
  return items.map(row => {
    const active = tab.value === 'library' ? publication(row) : null
    const doc = active?.document || row.doc
    return { row, doc, revision: active?.revision || row.saved?.revision,
      title: doc.title.trim() || row.title, origin: originLabel(row, skills.value, doc) }
  })
})
const filtered = computed(() => list.value.filter(item => matches(item.title + ' ' + item.origin)))
const profileTitle = entry => entry.spec.displayName || entry.spec.description || t('Profile skill', 'Skill de perfil')
const filteredSkills = computed(() => skills.value.filter(entry => matches(profileTitle(entry))))
const showSearch = computed(() => (['library', 'drafts'].includes(tab.value) && list.value.length > 3) ||
  (tab.value === 'profiles' && skills.value.length > 3) || !!filter.value)
const viewTitle = computed(() => tabs.value.find(item => item.id === tab.value)?.title || t('Deliveries', 'Entregas'))

function focusTop() {
  nextTick(() => {
    heading.value?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
  })
}
function reset() {
  creating.value = selected.value = null
  error.value = ''
}
function navigate(id) {
  reset()
  filter.value = ''
  tab.value = id
  if (props.task) location.hash = '#/curation'
  focusTop()
}
function open(row, published = false) {
  reset()
  selected.value = row
  const active = publication(row)
  publishedView.value = published && !!active && (changed(row) || row.saved.digest !== active.digest)
  focusTop()
}
function back() {
  reset()
  focusTop()
}
function routeTask() {
  if (!props.task) return
  reset()
  tab.value = 'deliveries'
  filter.value = ''
  if (!canReview.value && linked.value.length === 1) open(linked.value[0])
}
watch(() => props.task, task => {
  if (task) routeTask()
  else if (tab.value === 'deliveries') {
    reset()
    if (!canReview.value) tab.value = 'drafts'
  }
})

// Keep the local document and the last server revision separate during navigation and refresh.
async function refreshMemory() {
  if (!props.persistent) return
  const entries = await api('memory')
  for (const saved of entries) {
    const row = rows.value.find(item => item.saved?.item === saved.item)
    if (!row) rows.value.push({ doc: { ...saved.document }, saved, title: saved.document.title })
    else {
      if (!changed(row)) row.doc = { ...saved.document }
      else if (row.saved.digest !== saved.digest) row.conflict = true
      row.saved = saved
      row.title = saved.document.title
      if (!changed(row)) row.conflict = false
    }
  }
}
function load() {
  result.value = null
  act(async () => {
    catalog.value = await api('catalog')
    await refreshMemory()
    refreshKey.value++
    if (!loaded.value) {
      if (props.task) routeTask()
      else if (!library.value.length && drafts.value.length) tab.value = 'drafts'
      loaded.value = true
    }
  })
}
onActivated(load)

function start(seed = blank('Skill'), from = '') {
  if (busy.value || creating.value) return
  reset()
  creating.value = { seed, from, kind: seed.kind, title: seed.title, version: seed.version }
  focusTop()
  nextTick(() => nameInput.value?.select())
}
function copyProfile(entry) {
  const title = profileTitle(entry)
  start(fromProfile(entry, (t('Copy of ', 'Cópia de ') + title).slice(0, 160)),
    t('Profile', 'Perfil') + ' · ' + title + ' · v' + entry.spec.version)
}
function copyTemplate({ document }) {
  start(document, t('Template', 'Modelo') + ' · ' + templateTitle(document, pt.value) + ' · v' + document.version)
}
const candidate = computed(() => {
  const data = creating.value
  if (!data) return null
  const { seed, kind, version } = data
  const title = data.title.trim()
  const name = title === seed.title && seed.name ? seed.name : keyFor(title)
  return { ...seed, title, kind, name, version: version.trim() }
})
const existing = computed(() => candidate.value && duplicate(rows.value, candidate.value))
function checkName(doc, row) {
  if (!doc.title.trim() || !doc.name || !keyFor(doc.title))
    return t('Enter a name with letters or numbers.', 'Digite um nome com letras ou números.')
  if (!/^\d+\.\d+\.\d+$/.test(doc.version)) return t('Use a version such as 1.0.0.', 'Use uma versão como 1.0.0.')
  if (catalog.value.some(entry => entry.name === doc.name || entry.name === keyFor(doc.title)))
    return t('This name is in the catalog. Give your copy a different name.', 'Esse nome já está no catálogo. Dê outro nome à cópia.')
  if (duplicate(rows.value, doc, row))
    return t('This name and version already exist.', 'Já existe um item com esse nome e versão.')
  return ''
}
const issue = computed(() => candidate.value ? checkName(candidate.value) : '')
function create() {
  if (busy.value || !candidate.value || issue.value) return
  const doc = candidate.value
  rows.value.unshift({ doc, title: doc.title, seed: creating.value.seed })
  navigate('drafts')
  open(rows.value[0])
}
function discard(row) {
  if (!row.saved) {
    rows.value.splice(rows.value.indexOf(row), 1)
    back()
  } else {
    row.doc = { ...row.saved.document }
    row.pendingName = null
    row.conflict = false
  }
}
function tryRequest() {
  const text = query.value.trim()
  if (!text) return
  result.value = null
  lookupError.value = ''
  act(async () => {
    try {
      result.value = await api('memory/suggest', { text, explain: true })
    } catch (e) {
      lookupError.value = e.message
    }
  })
}
</script>

<template>
  <div class="curation">
    <header ref="heading" class="cur-header" tabindex="-1">
      <template v-if="creating || selected">
        <button type="button" class="text-btn" @click="back" :disabled="busy">
          <ArrowLeft :size="18" aria-hidden="true" />{{ t('Back to ', 'Voltar para ') + viewTitle }}
        </button>
      </template>
      <template v-else>
        <h1>{{ t('Skills & knowledge', 'Skills e conhecimento') }}</h1>
        <div class="actions">
          <button type="button" class="btn primary" :disabled="busy || !loaded" @click="start()">
            <Plus :size="18" aria-hidden="true" />{{ t('New draft', 'Novo rascunho') }}
          </button>
        </div>
      </template>
      <button v-if="persistent && !creating" class="icon refresh" type="button" :disabled="busy" @click="load"
        :title="t('Refresh', 'Atualizar')" :aria-label="t('Refresh', 'Atualizar')">
        <RefreshCw :size="17" aria-hidden="true" />
      </button>
    </header>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <p v-if="busy && !loaded" role="status">{{ t('Opening library…', 'Abrindo biblioteca…') }}</p>
    <form v-if="creating" class="cur-sheet create stack-form" @submit.prevent="create" @keydown.esc="back">
      <div>
        <h1>{{ t('New draft', 'Novo rascunho') }}</h1>
        <p v-if="creating.from" class="cur-hint">{{ creating.from }}</p>
      </div>
      <fieldset v-if="!creating.from" class="kind-select">
        <legend>{{ t('What do you want to write?', 'O que você quer escrever?') }}</legend>
        <label v-for="kind in ['Skill', 'Knowledge']" :key="kind" :class="{ picked: creating.kind === kind }">
          <input v-model="creating.kind" name="kind" type="radio" :value="kind" />
          <component :is="kind === 'Skill' ? FileCode2 : BookOpen" :size="22" aria-hidden="true" />
          <strong>{{ kindName(kind) }}</strong>
          <span>{{ kind === 'Skill' ? t('Steps for an agent to follow', 'Passos para o agente seguir') :
            t('A fact the team can consult', 'Um fato para a equipe consultar') }}</span>
        </label>
      </fieldset>
      <div class="cur-fields">
        <label>{{ t('Name', 'Nome') }}
          <input ref="nameInput" v-model="creating.title" required maxlength="160" autocomplete="off"
            :placeholder="creating.kind === 'Skill' ? t('Review a change', 'Revisar uma alteração') : t('How we count requests', 'Como contamos solicitações')" />
        </label>
        <label>{{ t('Version', 'Versão') }}<input v-model="creating.version" required maxlength="32" /></label>
      </div>
      <p v-if="creating.title && issue" class="cur-warning" role="status">{{ issue }}
        <button v-if="existing" type="button" class="text-btn" @click="open(existing)">
          {{ t('Open existing item', 'Abrir item existente') }} <ArrowRight :size="16" aria-hidden="true" />
        </button>
      </p>
      <div class="cur-footer">
        <button class="btn" type="button" @click="back">{{ t('Cancel', 'Cancelar') }}</button>
        <button class="btn primary" type="submit" :disabled="busy || !!issue">
          {{ t('Create draft', 'Criar rascunho') }} <ArrowRight :size="16" aria-hidden="true" />
        </button>
      </div>
    </form>
    <CurationEditor v-else-if="selected" :row="selected" :rows="rows" :persistent="persistent"
      :published-view="publishedView" :origin="originLabel(selected, skills, publishedView ? publication(selected)?.document : selected.doc)" :check-name="checkName" :loading="busy"
      :refresh-key="refreshKey" @open="open" @discard="discard" @edit="publishedView = false" @back="back"
      @busy="writing = $event" @saved="result = null" />
    <template v-else-if="loaded">
      <nav class="cur-tabs" :aria-label="t('Curation', 'Curadoria')">
        <button v-for="item in tabs" :key="item.id" type="button" :aria-current="item.id === tab ? 'page' : undefined"
          @click="navigate(item.id)">
          <component :is="item.icon" :size="18" aria-hidden="true" />{{ item.title }}
          <span v-if="item.count !== undefined" aria-hidden="true">{{ item.count }}</span>
        </button>
      </nav>
      <div class="cur-section">
        <h2>{{ headingText }}</h2>
        <label v-if="showSearch" class="cur-search">
          <Search :size="17" aria-hidden="true" />
          <input v-model="filter" type="search" :placeholder="t('Search by name', 'Buscar por nome')"
            :aria-label="t('Search by name', 'Buscar por nome')" />
        </label>
      </div>
      <template v-if="tab === 'templates'">
        <p class="cur-intro">{{ t('Use a starting document to write your own draft. Templates are not active skills.',
          'Use um exemplo como base para o seu rascunho. Os modelos não estão ativos no perfil.') }}</p>
        <SkillStarters :busy="busy" @copy="copyTemplate" />
      </template>
      <template v-else-if="tab === 'profiles'">
        <p class="cur-intro">{{ t('These skills already exist in the catalog. A copy leaves the original unchanged.',
          'Estas skills já existem no catálogo. Uma cópia mantém a original intacta.') }}</p>
        <div class="cur-sheet">
          <div v-for="entry in filteredSkills" :key="entry.name" class="cur-row">
            <span class="cur-icon"><Layers :size="21" aria-hidden="true" /></span>
            <div class="cur-info">
              <a class="profile-link" :href="catalogLink(entry.name)">{{ profileTitle(entry) }}
                <ArrowUpRight :size="15" aria-hidden="true" />
              </a>
              <small>v{{ entry.spec.version }} · {{ t('Profile skill', 'Skill de perfil') }}</small>
            </div>
            <button v-if="entry.spec.settings?.instructions" type="button" class="btn" :disabled="busy" @click="copyProfile(entry)"
              :aria-label="t('Copy ', 'Copiar ') + profileTitle(entry)">
              <Copy :size="16" aria-hidden="true" />{{ t('Make a copy', 'Fazer uma cópia') }}
            </button>
            <small v-else>{{ t('No instructions to copy', 'Sem instruções para copiar') }}</small>
          </div>
          <p v-if="!filteredSkills.length" class="cur-empty">{{ skills.length ? t('No matches.', 'Nenhum resultado.') :
            t('No skills in this profile.', 'Este perfil ainda não tem skills.') }}</p>
        </div>
      </template>
      <CurationDeliveries v-else-if="tab === 'deliveries' && canReview" :owner="owner" :task="task" :linked="linked"
        :refresh-key="refreshKey" :learning="learning" @open="open" @saved="act(refreshMemory)" />
      <template v-else>
        <p v-if="tab === 'drafts'" class="cur-intro">{{ persistent
          ? t('Only saved revisions survive a reload. Drafts stay out of task plans.', 'Salve a revisão para mantê-la ao recarregar. Rascunhos ficam fora dos planos.')
          : t('Edits stay in this tab. Download your draft before reloading.', 'As edições ficam nesta aba. Baixe o rascunho antes de recarregar.') }}</p>
        <div class="cur-sheet">
        <button v-for="item in filtered" :key="item.row.saved?.item || item.doc.name + ':' + item.doc.version" class="cur-row"
            type="button" :disabled="busy" @click="open(item.row, tab === 'library')">
            <span class="cur-icon" :class="{ note: item.doc.kind === 'Knowledge' }">
              <component :is="item.doc.kind === 'Skill' ? FileCode2 : BookOpen" :size="21" aria-hidden="true" />
            </span>
            <span class="cur-info">
              <strong>{{ item.title }}</strong>
              <small>{{ kindName(item.doc.kind) }} · v{{ item.doc.version }}<template v-if="item.revision"> · R{{ item.revision }}</template> · {{ item.origin }}</small>
            </span>
            <span v-if="tab === 'library'" class="cur-status" :class="{ available: !item.row.saved.blocked }">
              <CircleCheck v-if="!item.row.saved.blocked" :size="15" aria-hidden="true" />
              {{ item.row.saved.blocked ? t('Unavailable', 'Indisponível') : t('Available', 'Disponível') }}
            </span>
            <span v-else class="cur-status">
              {{ item.row.conflict ? t('Check changes', 'Conferir alterações') :
                item.row.pendingName ? t('Check name and version', 'Conferir nome e versão') :
                changed(item.row) ? t('Unsaved changes', 'Alterações não salvas') : stateName(item.row.saved.state) }}
            </span>
            <ChevronRight :size="18" aria-hidden="true" />
          </button>
          <div v-if="!filtered.length" class="cur-empty">
            <template v-if="list.length">{{ t('No matches.', 'Nenhum resultado.') }}</template>
            <template v-else-if="deliveryOnly">{{ t('No verified suggestions are available for this delivery.',
              'Ainda não há sugestões verificadas para esta entrega.') }}</template>
            <template v-else>
              <span class="cur-emblem"><component :is="tab === 'library' ? FolderOpen : SquarePen" :size="32" aria-hidden="true" /></span>
              <h3>{{ tab === 'library' ? t('No approved revisions yet', 'Nenhuma revisão aprovada') :
                t('No drafts in progress', 'Nenhum rascunho em andamento') }}</h3>
              <p>{{ tab === 'library' ? t('Skills and notes approved for local use will appear here.',
                'Aqui ficam as skills e notas aprovadas para uso local.') : t('Write from scratch or adapt an example.', 'Comece do zero ou adapte um exemplo.') }}</p>
              <button v-if="tab === 'library' && drafts.length" class="btn" type="button" @click="navigate('drafts')">
                <FilePenLine :size="16" aria-hidden="true" />{{ t('Review drafts', 'Revisar rascunhos') }}
              </button>
              <button v-else class="btn" type="button" @click="navigate('templates')">
                <PanelsTopLeft :size="16" aria-hidden="true" />{{ t('Browse templates', 'Explorar modelos') }}
              </button>
            </template>
          </div>
        </div>
        <details v-if="archived.length && tab === 'library'" class="cur-extra">
          <summary><History :size="17" aria-hidden="true" /> {{ t('Past revisions', 'Revisões anteriores') }} ({{ archived.length }})</summary>
          <button v-for="row in archived" class="cur-row" :key="row.saved.item" type="button" @click="open(row)">
            <span class="cur-info"><strong>{{ row.doc.title }}</strong><small>v{{ row.doc.version }} · {{ stateName(row.saved.state) }}</small></span>
            <ChevronRight :size="16" aria-hidden="true" />
          </button>
        </details>
        <details v-if="canSuggest && tab === 'library'" class="cur-extra">
          <summary><Search :size="17" aria-hidden="true" /> {{ t('Try a request', 'Testar uma solicitação') }}</summary>
          <form class="stack-form" @submit.prevent="tryRequest">
            <label>{{ t('Example task', 'Exemplo de tarefa') }}
              <textarea v-model="query" required maxlength="1500" rows="2" :disabled="busy"
                :placeholder="t('Report token usage by verdict', 'Mostrar consumo de tokens por avaliação')"
                @input="result = null; lookupError = ''"></textarea>
            </label>
            <small>{{ t('Search reviewed references without creating a task.', 'Busque referências revisadas sem criar uma tarefa.') }}</small>
            <button class="btn" type="submit" :disabled="busy || !query.trim()">{{ t('Find suggestions', 'Buscar sugestões') }}</button>
          </form>
          <p v-if="lookupError" role="alert" class="error">{{ lookupError }}</p>
          <template v-if="result">
            <p v-if="!result.suggestions.length" role="status">{{ t('No matching approved revision. Drafts are excluded.', 'Nenhuma revisão aprovada corresponde à busca.') }}</p>
            <MemorySuggestions :retrieval="result.retrieval" :matches="result.suggestions" :references="result.references" />
          </template>
        </details>
        <details v-if="tab === 'library'" class="cur-extra">
          <summary><BookOpen :size="17" aria-hidden="true" /> {{ t('Where are Cases?', 'Onde ficam os casos?') }}</summary>
          <p v-if="canReview">{{ t('You can prepare a Case from an accepted code change.', 'Você pode preparar um caso a partir de uma alteração de código aceita.') }}
            <button type="button" class="text-btn" @click="navigate('deliveries')">{{ t('Review deliveries', 'Revisar entregas') }} <ArrowRight :size="14" aria-hidden="true" /></button>
          </p>
          <p v-else>{{ t('Local Case export is disabled.', 'A exportação local de casos está desativada.') }}</p>
        </details>
      </template>
    </template>
  </div>
</template>

<style src="./Curation.css"></style>
