<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  PanelsTopLeft,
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
import Brand from './Brand.vue'
import Studio from './Studio.vue'
import Usage from './Usage.vue'
import TaskDetail from './TaskDetail.vue'
import Catalog from './Catalog.vue'
import Curation from './Curation.vue'
import Integrations from './Integrations.vue'
import Permissions from './Permissions.vue'
import Automations from './Automations.vue'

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
const nav = [
  { id: 'studio', title: 'Task studio', icon: PanelsTopLeft, group: 'Workspace' },
  { id: 'catalog', title: 'Agent catalog', icon: Shapes, group: 'Workspace' },
  { id: 'curation', title: 'Curation', icon: BookOpen, group: 'Workspace' },
  { id: 'activity', title: 'Activity', icon: Activity, group: 'Workspace' },
  { id: 'usage', title: 'Usage metrics', icon: ChartNoAxesColumn, group: 'Project' },
  { id: 'connections', title: 'Connections', icon: Cable, group: 'Project' },
  { id: 'automations', title: 'Automations', icon: Workflow, group: 'Project' },
  { id: 'permissions', title: 'Project access', icon: UsersRound, group: 'Project' },
]
const navigation = computed(() => {
  if (localCodexReview) return nav.filter((item) => ['studio', 'catalog', 'usage'].includes(item.id))
  if (codexPilot.value) return nav.filter((item) => ['studio', 'catalog', 'usage'].includes(item.id)
    || (session.value.codexScope !== null && ['activity', 'connections'].includes(item.id))
    || (item.id === 'curation' && localCuration.value))
  return nav.filter((item) => item.id !== 'curation' &&
    (session.value?.readTasks !== false || ['catalog', 'permissions'].includes(item.id)))
})
const home = computed(() => '#/' + navigation.value[0].id)
watch([session, route], ([value, next]) => {
  if (value?.readTasks === false && !['catalog', 'permissions'].includes(next.page)) location.hash = home.value
})
const active = computed(() => (route.value.page === 'task' ? 'studio' : route.value.page))
const section = computed(() => nav.find((n) => n.id === active.value)?.title || 'Workspace')
function expired() {
  session.value = null
  menu.value = false
  error.value = 'Your session ended. Sign in again to continue.'
}
async function readSession() {
  session.value = { ...(await api('session')), localCodexReview }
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
  document.title = (session.value ? section.value : 'Sign in') + ' · HybridTeam'
}, { immediate: true })
watch(route, focusContent, { flush: 'post' })
</script>
<template>
  <main v-if="!session" class="login">
    <div class="login-art">
      <Brand />
    </div>
    <div class="login-panel">
      <div v-if="loading" role="status">Opening workspace…</div>
      <form v-else class="login-form" @submit.prevent="login">
        <h1>Sign in to Task studio</h1>
        <p v-if="localCodexReview">Use the temporary operator account to inspect this read-only Codex batch.</p>
        <p v-else-if="pilotLogin">Use the local operator account for this Codex pilot.</p>
        <p v-else>Use your local Rancher account.</p>
        <label>Username<input v-model="username" autocomplete="username" required autofocus /></label>
        <label>Password<input v-model="password" type="password" autocomplete="current-password" required /></label>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="btn primary" :disabled="busy">
          {{ busy ? 'Signing in…' : 'Sign in' }} <ArrowRight :size="17" />
        </button>
      </form>
    </div>
  </main>
  <div v-else class="shell" @keydown.esc="closeMenu">
    <button class="skip-link" @click="focusContent">Skip to content</button>
    <header class="mobile-top">
      <a :href="home" class="brand-link" aria-label="HybridTeam home" @click="menu = false"><Brand /></a>
      <span v-if="!menu" class="mobile-project">{{ codexPilot ? 'Local pilot' : session.projectName }}</span>
      <button
        ref="menuButton"
        class="icon"
        :aria-label="menu ? 'Close navigation' : 'Open navigation'"
        aria-controls="sidebar"
        :aria-expanded="menu"
        @click="menu = !menu"
      >
        <component :is="menu ? X : Menu" :size="23" />
      </button>
    </header>
    <aside id="sidebar" class="sidebar" aria-label="Project navigation" :class="{ open: menu }">
      <a :href="home" class="brand-link" aria-label="HybridTeam home"><Brand /></a>
      <div class="project-label">
        <Folder :size="17" aria-hidden="true" />
        <strong>{{ session.projectName }}</strong>
      </div>
      <nav aria-label="Workspace">
        <template v-for="(n, index) in navigation" :key="n.id">
          <span v-if="n.group !== navigation[index - 1]?.group" class="nav-group">{{ n.group }}</span>
          <a
            :href="'#/' + n.id"
            :class="{ active: active === n.id }"
            :aria-current="active === n.id ? 'page' : null"
            @click="closeMenu"
          >
            <component :is="n.icon" :size="18" aria-hidden="true" />{{ n.title }}
          </a>
        </template>
      </nav>
      <div class="sidebar-foot">
        <a v-if="!localCodexReview && !codexPilot" :href="session.rancher + '/tasks'" target="_blank" rel="noopener">
          <Monitor :size="17" />Rancher console<ArrowUpRight :size="15" />
        </a>
        <div class="identity">
          <span class="avatar" aria-hidden="true">{{ session.display.slice(0, 1).toUpperCase() }}</span>
          <div>
            <strong>{{ session.display }}</strong>
            <small>{{ session.namespace }}</small>
          </div>
          <button class="icon" aria-label="Sign out" title="Sign out" :disabled="busy" @click="logout">
            <LogOut :size="17" />
          </button>
        </div>
      </div>
    </aside>
    <main ref="content" class="content" id="workspace-content" :aria-label="section" tabindex="-1">
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <KeepAlive v-if="localCuration">
        <Curation v-if="route.page === 'curation'" :persistent="session.localMemory === true"
          :can-suggest="session.memorySuggestions === true" :task="route.query.get('task')" />
      </KeepAlive>
      <Studio
        v-if="route.page === 'studio'"
        :key="route.query.toString()"
        :session="session"
        :source="localCodexReview ? null : route.query.get('source')"
      />
      <Usage v-else-if="route.page === 'usage' && session.readTasks !== false" />
      <TaskDetail v-else-if="route.page === 'task'" :key="route.id" :id="route.id" :session="session"
        @codex-dispatched="session.codexRunEnabled = false" />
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
