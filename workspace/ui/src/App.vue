<script setup>
import { computed, defineAsyncComponent, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  PanelsTopLeft,
  Languages,
  PanelLeftClose,
  PanelLeftOpen,
  Shapes,
  Activity,
  BookOpen,
  ChartNoAxesColumn,
  Cable,
  Workflow,
  ArrowUpRight,
  Monitor,
  UsersRound,
  LogOut,
  Menu,
  X,
  ArrowRight,
  Folder,
} from 'lucide-vue-next'
import { api, useAction, useRoute } from './shared.js'
import { pt, setLanguage, t } from './locale.js'
import Brand from './Brand.vue'
import Studio from './Studio.vue'
import TaskDetail from './TaskDetail.vue'
import Catalog from './Catalog.vue'
import Curation from './Curation.vue'
import Integrations from './Integrations.vue'
import Permissions from './Permissions.vue'
import Automations from './Automations.vue'

const Usage = defineAsyncComponent(() => import('./Usage.vue'))
const route = useRoute(),
  session = ref(null),
  loading = ref(true),
  menu = ref(false),
  menuButton = ref(null),
  content = ref(null),
  username = ref(''),
  password = ref('')
const { busy, error, act } = useAction()
const localCodexReview = Boolean(document.querySelector('meta[name="hybridteam-codex-review"][content="local"]'))
const pilotLogin = Boolean(document.querySelector('meta[name="hybridteam-codex-pilot"][content="local"]'))
const codexPilot = computed(() => session.value?.codexPilot === true)
const localCuration = computed(() => codexPilot.value && session.value.proposeCases === true &&
  session.value.readTasks === true && !localCodexReview)
const compact = ref(false)
const nav = computed(() => [
  { id: 'studio', title: t('Task studio', 'Tarefas'), icon: PanelsTopLeft, group: 'Workspace' },
  { id: 'catalog', title: t('Catalog', 'Catálogo'), icon: Shapes, group: 'Workspace' },
  { id: 'curation', title: t('Curation', 'Curadoria'), icon: BookOpen, group: 'Workspace' },
  { id: 'activity', title: t('Activity', 'Atividades'), icon: Activity, group: 'Workspace' },
  { id: 'usage', title: t('Usage metrics', 'Consumo'), icon: ChartNoAxesColumn, group: 'Project' },
  { id: 'connections', title: t('Connections', 'Conexões'), icon: Cable, group: 'Project' },
  { id: 'automations', title: t('Automations', 'Automações'), icon: Workflow, group: 'Project' },
  { id: 'permissions', title: t('Project access', 'Acessos'), icon: UsersRound, group: 'Project' },
])
const navigation = computed(() => {
  if (localCodexReview) return nav.value.filter((item) => ['studio', 'catalog', 'usage'].includes(item.id))
  if (codexPilot.value) return nav.value.filter((item) => ['studio', 'catalog', 'usage'].includes(item.id)
    || ((session.value.codexScope !== null || session.value.publicForges) && ['activity', 'connections'].includes(item.id))
    || (item.id === 'curation' && localCuration.value))
  return nav.value.filter((item) => item.id !== 'curation' &&
    (session.value?.readTasks !== false || ['catalog', 'permissions'].includes(item.id)))
})
const home = computed(() => '#/' + navigation.value[0].id)
watch([session, route], ([value, next]) => {
  if (value?.readTasks === false && !['catalog', 'permissions'].includes(next.page)) location.hash = home.value
})
const active = computed(() => (route.value.page === 'task' ? 'studio' : route.value.page))
const section = computed(() => nav.value.find((n) => n.id === active.value)?.title || 'Workspace')
function expired() {
  session.value = null
  menu.value = false
  error.value = t('Your session ended. Sign in again to continue.', 'Sua sessão terminou. Entre de novo para continuar.')
}
async function readSession() {
  session.value = { ...(await api('session')), localCodexReview }
}
function dispatched() {
  if (session.value.projectWork !== true) session.value.codexRunEnabled = false
}
async function load() {
  loading.value = true
  try {
    await readSession()
  } catch (e) {
    if (e.status !== 401) error.value = e.message
  } finally {
    loading.value = false
  }
}
function login() {
  act(async () => {
    await api('login', { username: username.value, password: password.value })
    password.value = ''
    await readSession()
  })
}
function logout() {
  act(async () => {
    await api('logout', {})
    session.value = null
    menu.value = false
  })
}
function closeMenu() {
  if (!menu.value) return
  menu.value = false
  menuButton.value.focus()
}
function focusContent() {
  menu.value = false
  content.value?.focus()
}
onMounted(() => {
  load()
  window.addEventListener('workspace-session-ended', expired)
})
onUnmounted(() => window.removeEventListener('workspace-session-ended', expired))
watch([section, session], () => {
  document.title = (session.value ? section.value : t('Sign in','Entrar')) + ' · Clear to Humans'
}, { immediate: true })
watch(route, (next, previous) => {
  if (next.page === 'task' && previous.page === 'task' && next.id === previous.id &&
      (previous.query.get('view') === 'history' || next.query.get('view') === 'history')) return
  focusContent()
}, { flush: 'post' })
</script>
<template>
  <main v-if="!session" class="login">
    <div class="login-art">
      <Brand />
      <div class="login-orbit" aria-hidden="true">
        <span></span><span></span><span></span>
        <img src="./mark.svg" alt="" />
      </div>
      <p>{{ t('Hybrid intelligence.', 'Inteligência híbrida.') }}<br/>
        <em>{{ t('Human control.', 'Controle humano.') }}</em>
      </p>
    </div>
    <div class="login-panel">
      <div v-if="loading" role="status">{{ t('Opening workspace…', 'Abrindo o projeto…') }}</div>
      <form v-else class="login-form" @submit.prevent="login">
        <button type="button" class="language" @click="setLanguage(pt ? 'en' : 'pt')"><Languages :size="17" /> {{ t('Português', 'English') }}</button>
        <h1>{{ t('Sign in to Task studio', 'Entrar no Studio') }}</h1>
        <p v-if="localCodexReview">Use the temporary operator account to inspect this read-only Codex batch.</p>
        <p v-else-if="pilotLogin">{{ t('Use the local operator account for this Codex pilot.', 'Use a conta local deste projeto.') }}</p>
        <p v-else>{{ t('Use your local Rancher account.', 'Use sua conta local do Rancher.') }}</p>
        <label>{{ t('Username', 'Usuário') }}<input v-model="username" autocomplete="username" required autofocus /></label>
        <label>{{ t('Password', 'Senha') }}<input v-model="password" type="password" autocomplete="current-password" required /></label>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button type="submit" class="btn primary" :disabled="busy">
          {{ busy ? t('Signing in…', 'Entrando…') : t('Sign in', 'Entrar') }} <ArrowRight :size="17" />
        </button>
      </form>
    </div>
  </main>
  <div v-else class="shell" :class="{ compact }" @keydown.esc="closeMenu">
    <button class="skip-link" @click="focusContent">{{ t('Skip to content', 'Pular para o conteúdo') }}</button>
    <header class="mobile-top">
      <a :href="home" class="brand-link" :aria-label="t('Clear to Humans home','Início do Clear to Humans')" @click="menu = false"><Brand /></a>
      <span v-if="!menu" class="mobile-project">{{ codexPilot ? t('Local pilot', 'Projeto local') : session.projectName }}</span>
      <button
        ref="menuButton"
        class="icon"
        :aria-label="menu ? t('Close navigation', 'Fechar menu') : t('Open navigation', 'Abrir menu')"
        aria-controls="sidebar"
        :aria-expanded="menu"
        @click="menu = !menu"
      >
        <component :is="menu ? X : Menu" :size="23" />
      </button>
    </header>
    <aside id="sidebar" class="sidebar" :aria-label="t('Project navigation','Menu do projeto')" :class="{ open: menu }">
      <div class="brand-bar">
        <a :href="home" class="brand-link" :aria-label="t('Clear to Humans home','Início do Clear to Humans')"><Brand /></a>
        <button class="icon collapse" :aria-expanded="!compact" @click="compact = !compact"
          :aria-label="compact ? t('Expand menu', 'Expandir menu') : t('Collapse menu', 'Recolher menu')">
          <component :is="compact ? PanelLeftOpen : PanelLeftClose" :size="18" />
        </button>
      </div>
      <div class="project-label">
        <Folder :size="17" aria-hidden="true" />
        <strong>{{ codexPilot ? t('Local project', 'Projeto local') : session.projectName }}</strong>
      </div>
      <nav aria-label="Workspace">
        <template v-for="(n, index) in navigation" :key="n.id">
          <span v-if="n.group !== navigation[index - 1]?.group" class="nav-group">{{ n.group === 'Project' ? t('Project', 'Projeto') : t('Workspace', 'Trabalho') }}</span>
          <a
            :href="'#/' + n.id"
            :class="{ active: active === n.id }" :title="n.title" :aria-label="n.title"
            :aria-current="active === n.id ? 'page' : null"
            @click="closeMenu"
          >
            <component :is="n.icon" :size="18" aria-hidden="true" /><span>{{ n.title }}</span>
          </a>
        </template>
      </nav>
      <div class="sidebar-foot">
        <button type="button" class="language" :title="t('Português', 'English')" @click="setLanguage(pt ? 'en' : 'pt')">
          <Languages :size="18" /><span>{{ t('Português', 'English') }}</span>
        </button>
        <a v-if="!localCodexReview && !codexPilot" :href="session.rancher + '/tasks'" target="_blank" rel="noopener">
          <Monitor :size="17" />Rancher console<ArrowUpRight :size="15" />
        </a>
        <div class="identity">
          <span class="avatar" aria-hidden="true">{{ session.display.slice(0, 1).toUpperCase() }}</span>
          <div>
            <strong>{{ session.display }}</strong>
            <small>{{ session.namespace }}</small>
          </div>
          <button class="icon" :aria-label="t('Sign out', 'Sair')" :title="t('Sign out', 'Sair')" :disabled="busy" @click="logout">
            <LogOut :size="17" />
          </button>
        </div>
      </div>
    </aside>
    <main ref="content" class="content" id="workspace-content" :aria-label="section" tabindex="-1">
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <KeepAlive v-if="localCuration">
        <Curation v-if="route.page === 'curation'" :persistent="session.localMemory === true"
          :can-suggest="session.memorySuggestions === true" :learning="session.codexLearning" :case-export="session.caseExport" :owner="session.owner" :task="route.query.get('task')" />
      </KeepAlive>
      <Studio
        v-if="route.page === 'studio'"
        :key="route.query.toString()"
        :session="session"
        :source="localCodexReview ? null : route.query.get('source')"
      />
      <Usage v-else-if="route.page === 'usage' && session.readTasks !== false" />
      <TaskDetail v-else-if="route.page === 'task'" :key="route.id" :id="route.id" :query="route.query" :session="session"
        @codex-dispatched="dispatched" />
      <Catalog v-else-if="route.page === 'catalog'" :id="route.id" :local-review="localCodexReview" :codex-pilot="codexPilot" />
      <div v-else-if="localCodexReview" class="panel">
        <h1>Outside this batch</h1>
        <a href="#/studio">Return to Task studio</a>
      </div>
      <Integrations
        v-else-if="['activity', 'connections'].includes(route.page)"
        :key="route.page"
        :selected="route.query.get('item')"
        :page="route.page"
        :session="session"
      />
      <Permissions v-else-if="!codexPilot && route.page === 'permissions'" />
      <Automations v-else-if="!codexPilot && route.page === 'automations'" :session="session" />
      <div v-else-if="route.page !== 'curation' || !localCuration" class="panel">
        <h1>Page unavailable</h1>
        <a :href="home">Return to {{ navigation[0].title }}</a>
      </div>
    </main>
  </div>
</template>
