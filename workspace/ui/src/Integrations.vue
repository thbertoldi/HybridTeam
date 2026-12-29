<script setup>
import { ref, computed, onMounted, nextTick } from 'vue'
import { Activity, ArrowRight, CheckCircle2, ChevronRight, CirclePause, Eye, GitBranch,
  GitCommitHorizontal, GitPullRequest, ListTodo, Pause, Play, RefreshCw } from 'lucide-vue-next'
import { api, useAction, when, catalogLink } from './shared.js'
import { pt, t } from './locale.js'
import ConnectionIcon from './ConnectionIcon.vue'
import ConnectionPanel from './ConnectionPanel.vue'
import ConnectionActivity from './ConnectionActivity.vue'
import './Connection.css'

const props = defineProps({ page: String, session: Object, selected: String })
const { busy, error, act } = useAction()
const sources = ref({ sites: [], integrations: [], connections: [] })
const loaded = ref(false)
const editing = ref('')
const pending = ref('')
const notice = ref('')
const target = ref('')
const titles = { github: 'GitHub', gitlab: 'GitLab', git: 'Git', gitea: 'Gitea', forgejo: 'Forgejo', jira: 'Jira' }
const siteFor = id => sources.value.sites.find(s => s.id === id)
const kindFor = c => siteFor(c.site)?.kind || (props.session.codexPilot ? c.site.replace(/^public-/, '') : '')
const connectionLabel = c => c.name === 'HybridTeam on GitHub · local scope' && c.site === 'github'
  ? t('GitHub · authorized repository','GitHub · repositório autorizado') : c.name
const generatedName = c => c.name === (titles[kindFor(c)] + ' · ' + c.project + (c.ref ? ' · ' + c.ref : '')).slice(0, 90)
const saved = computed(() => sources.value.connections)
const providers = computed(() => Object.entries(titles).map(([kind, name]) => {
  const sites = sources.value.sites.filter(s => s.kind === kind)
  const choices = sites.flatMap(site => {
    const entries = sources.value.integrations.filter(e => e.site === site.id).map(entry => ({ entry, site }))
    if (site.publicReadOnly && props.session.codexPilot) return [{ site }]
    if (kind === 'git') return [...entries, ...site.projects.map(repo => ({ site, repo }))]
    return entries
  })
  const rows = saved.value.filter(c => kindFor(c) === kind)
  return { kind, name, choices, rows, configured: sites.length > 0 }
}))
const provider = computed(() => {
  const p = providers.value.find(p => p.kind === editing.value)
  return p && { ...p, choices: p.choices.filter(o => availableChoice(p, o)) }
})
const suggested = computed(() => props.session.codexPilot && sources.value.integrations[0])
const publicEnabled = computed(() => sources.value.sites.some(s => s.publicReadOnly))
const matches = c => sources.value.integrations.filter(e =>
  e.site === c.site && e.project === c.project && e.ref === c.ref &&
  (!c.catalogRevision || c.catalogRevision.name === e.catalogRevision.name))
const current = (c, e) => ['name', 'uid', 'version', 'generation'].every(k => c.catalogRevision?.[k] === e.catalogRevision[k])
const needsReview = c => !siteFor(c.site)?.publicReadOnly && (c.catalogRevision || kindFor(c) !== 'git') &&
  !matches(c).some(e => current(c, e))
const availableChoice = (p, o) => !o.entry || !p.rows.some(c => matches(c).includes(o.entry))
const canAdd = p => props.session.curate && p.choices.some(o => availableChoice(p, o))
const revisionLabel = r => r.version + ' · ' + t('revision ', 'revisão ') + r.generation
const message = computed(() => {
  if (!error.value || !pt.value) return error.value
  const m = error.value
  if (/name or repository/.test(m)) return 'Nome ou repositório já conectado. Confira a branch e as conexões salvas.'
  if (/local GitHub source/.test(m)) return 'Use a origem do piloto para conectar esse repositório e essa branch.'
  if (/scope changed|outside the local/.test(m)) return 'O escopo do piloto mudou. Confira a origem com o operador.'
  if (/catalog revision|approved activity/.test(m)) return 'Confira a revisão da integração no catálogo antes de sincronizar.'
  if (/changed|Refresh this connection/.test(m)) return 'A conexão mudou. Atualize a página e confira a configuração.'
  if (/provider|could not read/i.test(m)) return 'O provedor não respondeu como esperado. Confira o acesso e tente novamente.'
  if (/repository|branch|project/.test(m)) return 'Confira o caminho, a visibilidade do repositório e a branch.'
  return 'Não foi possível concluir a ação. Confira a conexão e tente novamente.'
})

async function load() {
  sources.value = await api('connections')
  loaded.value = true
}
onMounted(() => { if (props.page === 'connections') act(load) })
function reset() {
  notice.value = error.value = target.value = ''
}
async function focus(id) {
  await nextTick()
  const element = document.getElementById(id)
  element?.focus({ preventScroll: true })
  element?.scrollIntoView({ block: 'nearest' })
}
function edit(p) {
  reset()
  editing.value = p.kind
  focus('cx-title')
}
function cancel() {
  const kind = editing.value
  editing.value = ''
  reset()
  focus('cx-' + kind)
}
function showConnection(c) {
  editing.value = ''
  error.value = ''
  target.value = c.id
  focus('cx-row-' + c.id)
}
function choose(p) {
  reset()
  if (p.rows.length) showConnection(p.rows[0])
  else edit(p)
}
function save(body) {
  act(async () => {
    let c
    try {
      c = await api('connections', body)
    } catch (reason) {
      if (reason.status === 409) {
        await load()
        const match = saved.value.find(row => row.site === body.site && row.project.toLowerCase() === body.project.toLowerCase()
          && (!body.ref || row.ref === body.ref))
        if (match) return showConnection(match)
      }
      throw reason
    }
    sources.value.connections.unshift(c)
    notice.value = t('Saved. Sync now to import activity.', 'Conexão salva. Sincronize para importar as atividades.')
    showConnection(c)
  })
}
function change(c, action, option) {
  act(async () => {
    reset()
    target.value = c.id
    pending.value = action
    try {
      const payload = action === 'sync' ? {} : action === 'state' ?
        { enabled: !c.enabled, revision: c.revision } : { revision: c.revision, catalogRevision: option.catalogRevision }
      const receipt = await api('connections/' + c.id + '/' + action, payload)
      if (action === 'sync') {
        notice.value = t('Items read', 'Itens lidos') + ' · ' + receipt.read
      } else if (action === 'state') {
        notice.value = c.enabled ? t('Connection paused.', 'Conexão pausada.') : t('Connection resumed.', 'Conexão retomada.')
      } else notice.value = t('Revision updated.', 'Revisão atualizada.')
      await load()
    } finally { pending.value = '' }
  })
}
</script>

<template>
  <ConnectionActivity v-if="page === 'activity'" :session="session" :selected="selected" />
  <div v-else class="cx">
    <header class="page-title cx-line">
      <div>
        <h1>{{ t('Connections', 'Conexões') }}</h1>
        <p>{{ t('Import commits, issues and code reviews.', 'Importe commits, issues e revisões de código.') }}</p>
      </div>
      <a class="btn" href="#/activity"><Activity :size="18" />{{ t('View activity', 'Ver atividades') }}</a>
    </header>
    <div v-if="!loaded && !error" role="status">{{ t('Loading providers…', 'Carregando provedores…') }}</div>
    <div v-else-if="!loaded" class="cx-line">
      <p role="alert" class="cx-problem">{{ message }}</p>
      <button class="btn" @click="act(load)">{{ t('Try again', 'Tentar novamente') }}</button>
    </div>
    <template v-else>
      <div class="cx-providers" role="group" :aria-label="t('Providers', 'Provedores')">
        <button v-for="p in providers" :id="'cx-' + p.kind" :key="p.kind" :disabled="busy"
          :class="{ ready: p.choices.length, active: editing === p.kind }" :aria-pressed="editing === p.kind"
          @click="choose(p)">
          <ConnectionIcon :kind="p.kind" />
          <strong>{{ p.name }}</strong>
          <span v-if="p.rows.length" class="cx-count">{{ p.rows.length }} {{ p.rows.length === 1 ? t('connection', 'conexão') : t('connections', 'conexões') }}</span>
          <span v-else-if="p.choices.length && session.curate">{{ t('Connect', 'Conectar') }}<ChevronRight :size="14" /></span>
          <span v-else>{{ t('Setup guide', 'Como ativar') }}</span>
        </button>
      </div>
      <ConnectionPanel v-if="provider" :key="editing" :provider="provider" :session="session"
        :busy="busy" :connections="saved" :error="message" @edit="error = ''"
        @cancel="cancel" @existing="showConnection" @save="save" />
      <section v-else-if="!saved.length" class="cx-sheet cx-empty">
        <div class="cx-flow" aria-hidden="true">
          <GitCommitHorizontal /><i></i><GitPullRequest /><i></i><ListTodo />
        </div>
        <template v-if="suggested && session.curate">
          <h2>{{ suggested.project }}</h2>
          <p>{{ t('Pilot repository', 'Repositório do piloto') }} · GitHub · <GitBranch :size="16" /> {{ suggested.ref }}</p>
          <button class="btn primary" @click="edit(providers[0])">
            {{ t('Connect GitHub', 'Conectar GitHub') }} <ArrowRight :size="17" />
          </button>
        </template>
        <template v-else>
          <h2>{{ publicEnabled ? t('Connect a public repository', 'Conecte um repositório público') : t('No connections yet', 'Nenhuma conexão salva') }}</h2>
          <p v-if="!session.curate">{{ t('A project connection manager can add, sync or pause a source.',
            'Quem gerencia as conexões do projeto pode adicionar, sincronizar ou pausar uma origem.') }}</p>
          <p v-else-if="publicEnabled">{{ t('Choose GitHub or GitLab and paste the repository link. No token required.',
            'Escolha GitHub ou GitLab e cole o link do repositório. Não é preciso um token.') }}</p>
          <p v-else>{{ t('Select a provider to see available sources and setup instructions.',
            'Selecione um provedor para ver as origens disponíveis e como configurá-las.') }}</p>
        </template>
      </section>
      <section v-if="saved.length && !provider" class="cx-saved">
        <h2>{{ t('Saved connections', 'Conexões salvas') }}</h2>
        <article v-for="c in saved" :key="c.id" :id="'cx-row-' + c.id" tabindex="-1"
          class="cx-sheet cx-connection" :class="{ highlighted: target === c.id }">
          <div class="cx-line">
            <ConnectionIcon :kind="kindFor(c)" :size="26" />
            <h3>{{ generatedName(c) ? c.project : connectionLabel(c) }}</h3>
            <span class="cx-status" :class="{ paused: !c.enabled || !siteFor(c.site) || needsReview(c) }">
              <component :is="!c.enabled || !siteFor(c.site) || needsReview(c) ? CirclePause : CheckCircle2" :size="16" />
              {{ !siteFor(c.site) ? t('Unavailable', 'Indisponível') : !c.enabled ? t('Paused', 'Pausada') :
                needsReview(c) ? t('Review required', 'Revisão necessária') : t('Connected', 'Conectada') }}
            </span>
          </div>
          <div class="cx-meta">
            <span>{{ siteFor(c.site)?.name || c.site }}</span><strong v-if="!generatedName(c)">{{ c.project }}</strong>
            <span v-if="kindFor(c) !== 'jira'"><GitBranch :size="16" /> {{ c.ref || t('Default branch', 'Branch padrão') }}</span>
            <a v-if="c.catalogRevision" :href="catalogLink(c.catalogRevision.name)">{{ revisionLabel(c.catalogRevision) }}</a>
          </div>
          <p v-if="!siteFor(c.site)" class="cx-tip">{{ t('Ask the operator to restore this provider.', 'Peça ao operador para reativar este provedor.') }}</p>
          <p v-else-if="needsReview(c)" class="cx-tip">{{ session.codexPilot ?
            t('Review the local source before syncing.', 'Revise a origem local antes de sincronizar.') :
            t('Sync requires an approved revision for this destination.', 'A sincronização exige uma revisão aprovada para este destino.') }}</p>
          <p v-else-if="siteFor(c.site)?.publicReadOnly" class="cx-tip"><Eye :size="16" />
            {{ t('Public activity only. This connection cannot authorize code changes.', 'Somente atividades públicas. Esta conexão não autoriza alterações de código.') }}
          </p>
          <div class="cx-footer">
            <p>{{ c.synced ? t('Synced ', 'Última sincronização · ') + when(c.synced) : t('Awaiting first sync', 'Aguardando a primeira sincronização') }}
              <a v-if="c.synced" href="#/activity"> · {{ c.activities }} {{ c.activities === 1 ? 'item' : t('items', 'itens') }}</a>
            </p>
            <template v-if="session.curate && siteFor(c.site)">
              <button v-for="option in matches(c).filter(e => !current(c, e))" :key="option.catalogRevision.name"
                class="btn" :disabled="busy" @click="change(c, 'revision', option)">
                {{ t('Use', 'Usar') }} {{ option.displayName }} · {{ revisionLabel(option.catalogRevision) }}
              </button>
              <button class="text-btn" :disabled="busy" @click="change(c, 'state')">
                <component :is="c.enabled ? Pause : Play" :size="16" />{{ c.enabled ? t('Pause', 'Pausar') : t('Resume', 'Retomar') }}
              </button>
              <button class="btn primary" :disabled="busy || !c.enabled || needsReview(c)" @click="change(c, 'sync')">
                <RefreshCw :size="16" :class="{ 'cx-spin': pending === 'sync' && target === c.id }" />
                {{ pending === 'sync' && target === c.id ? t('Syncing…', 'Sincronizando…') : t('Sync now', 'Sincronizar') }}
              </button>
            </template>
          </div>
          <p v-if="target === c.id && error" role="alert" class="cx-problem">{{ message }}</p>
          <p v-else-if="target === c.id && notice" role="status" class="cx-existing"><CheckCircle2 :size="17" /> {{ notice }}</p>
        </article>
        <div class="cx-more">
          <template v-for="p in providers" :key="p.kind">
            <button v-if="p.rows.length && canAdd(p)" class="text-btn" :disabled="busy" @click="edit(p)">
              <ConnectionIcon :kind="p.kind" :size="18" />{{ t('Connect another source on ', 'Conectar outra origem no ') }}{{ p.name }}
            </button>
          </template>
        </div>
      </section>
    </template>
  </div>
</template>
