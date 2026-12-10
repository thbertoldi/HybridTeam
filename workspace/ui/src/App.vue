<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import {
  PencilLine,
  Shapes,
  GitPullRequest,
  Cable,
  Timer,
  ArrowUpRight,
  PanelsTopLeft,
  UsersRound,
  LogOut,
  Menu,
  X,
  ArrowRight,
  Workflow,
} from 'lucide-vue-next'
import { api, useAction, useRoute } from './shared.js'
import Brand from './Brand.vue'
import Studio from './Studio.vue'
import TaskDetail from './TaskDetail.vue'
import Catalog from './Catalog.vue'
import Integrations from './Integrations.vue'
import Permissions from './Permissions.vue'
import Automations from './Automations.vue'

const route = useRoute(),
  session = ref(null),
  loading = ref(true),
  menu = ref(false),
  username = ref(''),
  password = ref('')
const { busy, error, act } = useAction()
const nav = [
  { id: 'studio', title: 'Task studio', icon: PencilLine },
  { id: 'catalog', title: 'Agent catalog', icon: Shapes },
  { id: 'activity', title: 'Activity', icon: GitPullRequest },
  { id: 'connections', title: 'Connections', icon: Cable },
  { id: 'automations', title: 'Automations', icon: Timer },
  { id: 'permissions', title: 'Project access', icon: UsersRound },
]
const navigation = computed(() => session.value?.readTasks === false
  ? nav.filter((item) => ['catalog', 'permissions'].includes(item.id))
  : nav)
watch([session, route], ([value, next]) => {
  if (value?.readTasks === false && !['catalog', 'permissions'].includes(next.page)) location.hash = '#/catalog'
})
const active = computed(() => (route.value.page === 'task' ? 'studio' : route.value.page))
const section = computed(() => nav.find((n) => n.id === active.value)?.title || 'Workspace')
function expired() {
  session.value = null
  error.value = 'Your session ended. Sign in again to continue.'
}
async function load() {
  loading.value = true
  try {
    session.value = await api('session')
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
    session.value = await api('session')
  })
}
function logout() {
  act(async () => {
    await api('logout', {})
    session.value = null
    menu.value = false
  })
}
onMounted(() => {
  load()
  window.addEventListener('workspace-session-ended', expired)
})
onUnmounted(() => window.removeEventListener('workspace-session-ended', expired))
watch(
  section,
  (v) => {
    document.title = v + ' · HybridTeam'
  },
  { immediate: true }
)
watch(route, () => (menu.value = false))
</script>
<template>
  <main v-if="!session" class="login">
    <div class="login-art">
      <Brand />
      <div class="login-inside">
        <div class="signal-motif" aria-hidden="true"><Workflow :size="60" :stroke-width="1" /></div>
        <h1>Project<br /><em>workspace.</em></h1>
        <p>Describe a task and inspect the agent selected to carry it out.</p>
      </div>
    </div>
    <div class="login-panel">
      <div v-if="loading" role="status">Opening workspace…</div>
      <form v-else class="login-form" @submit.prevent="login">
        <div class="square-icon"><PanelsTopLeft /></div>
        <h1>Open your workspace</h1>
        <p>Sign in with your Rancher lab account.</p>
        <label>Username<input v-model="username" autocomplete="username" required autofocus /></label>
        <label
          >Password<input v-model="password" type="password" autocomplete="current-password" required
        /></label>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button class="btn primary" :disabled="busy">
          {{ busy ? 'Signing in…' : 'Sign in' }} <ArrowRight :size="17" />
        </button>
      </form>
    </div>
  </main>
  <div v-else class="shell">
    <button class="mobile-top" @click="menu = !menu" :aria-expanded="menu">
      <Brand /><component :is="menu ? X : Menu" :size="22" />
    </button>
    <aside class="sidebar" :class="{ open: menu }">
      <a href="#/studio" class="brand-link" aria-label="HybridTeam home"><Brand /></a>
      <nav aria-label="Workspace">
        <a
          v-for="n in navigation"
          :key="n.id"
          :href="'#/' + n.id"
          :class="{ active: active === n.id }"
          :aria-current="active === n.id ? 'page' : null"
          ><component :is="n.icon" :size="18" />{{ n.title }}</a
        >
      </nav>
      <div class="sidebar-foot">
        <a :href="session.rancher + '/tasks'" target="_blank" rel="noopener"
          ><PanelsTopLeft :size="16" />Rancher console<ArrowUpRight :size="14"
        /></a>
        <div class="identity">
          <span class="avatar">{{ session.display.slice(0, 1).toUpperCase() }}</span>
          <div>
            <strong>{{ session.display }}</strong
            ><small>{{ session.namespace }}</small>
          </div>
          <button class="icon" aria-label="Sign out" title="Sign out" @click="logout">
            <LogOut :size="16" />
          </button>
        </div>
      </div>
    </aside>
    <div class="surface">
      <header class="topbar">
        <span class="project-dot"></span><strong>{{ session.projectName }}</strong
        ><span class="slash">/</span>{{ section }}
      </header>
      <main class="content" id="workspace-content">
        <Studio
          v-if="route.page === 'studio'"
          :key="route.query.toString()"
          :session="session"
          :source="route.query.get('source')"
        />
        <TaskDetail v-else-if="route.page === 'task'" :key="route.id" :id="route.id" :session="session" />
        <Catalog v-else-if="route.page === 'catalog'" :id="route.id" />
        <Integrations
          v-else-if="['activity', 'connections'].includes(route.page)"
          :key="route.page"
          :selected="route.query.get('item')"
          :page="route.page"
          :session="session"
        />
        <Permissions v-else-if="route.page === 'permissions'" />
        <Automations v-else-if="route.page === 'automations'" :session="session" />
        <div v-else class="panel">
          <h1>Page unavailable</h1>
          <a href="#/studio">Return to Task studio</a>
        </div>
      </main>
    </div>
  </div>
</template>
