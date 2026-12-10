<script setup>
import { computed, onMounted, ref } from 'vue'
import { api, useAction } from './shared.js'

const access = ref(null)
const roleKey = ref('')
const username = ref('')
const notice = ref('')
const { act, busy, error } = useAction()
const roles = computed(() => access.value?.roles || [])
const writable = computed(() => roles.value.filter((role) => role.canEdit))
const selected = computed(() => writable.value.find((role) => role.key === roleKey.value))

async function refresh() {
  access.value = await api('access')
  if (!selected.value) roleKey.value = writable.value[0]?.key || ''
}
onMounted(() => act(refresh))
function change(role, user, assigned) {
  act(async () => {
    notice.value = ''
    try {
      await api('access/' + encodeURIComponent(role.key), {
        uid: role.uid, revision: role.revision, username: user, assigned,
      })
      username.value = ''
      notice.value = assigned ? `Assigned ${role.title} to ${user}.` : `Removed ${role.title} from ${user}.`
    } finally {
      await refresh()
    }
  })
}
</script>

<template>
  <header class="page-title">
    <h1>Project <em>access</em></h1>
    <p>Inspect your current permissions and manage individual project roles.</p>
  </header>
  <p v-if="error" class="error" role="alert">{{ error }}</p>
  <p v-if="notice" role="status" class="notice">{{ notice }}</p>
  <p v-if="!access && busy" role="status">Checking project access…</p>
  <template v-if="access">
    <section class="panel">
      <h2>Your permissions</h2>
      <p>Kubernetes reviewed access for <code>{{ access.identity }}</code> in <code>{{ access.namespace }}</code>.</p>
      <dl class="definition">
        <template v-for="(allowed, capability) in access.effective" :key="capability">
          <dt>{{ capability }}</dt><dd>{{ allowed ? 'Allowed' : 'Not granted' }}</dd>
        </template>
      </dl>
    </section>
    <section class="panel section">
      <h2>Individual assignments</h2>
      <p>These project roles apply in <code>{{ access.namespace }}</code>. Group membership and other Rancher grants can also confer access.</p>
      <form v-if="selected" class="stack-form" @submit.prevent="change(selected, username.trim(), true)">
        <label>Project role<select v-model="roleKey">
          <option v-for="role in writable" :key="role.key" :value="role.key">{{ role.title }}</option>
        </select></label>
        <label>Kubernetes username<input v-model="username" required maxlength="253" placeholder="Downstream user identity" /></label>
        <button class="btn primary" :disabled="busy || !username.trim()">Assign role</button>
      </form>
      <div v-for="role in roles" :key="role.key" class="component-line">
        <h3>{{ role.title }}</h3><p>{{ role.description }}</p>
        <p v-if="role.unavailable">This binding has not been installed in the project.</p>
        <p v-else-if="!role.users">Your project role cannot inspect these assignments.</p>
        <p v-else-if="role.users.length === 0">No individual assignments.</p>
        <ul v-else>
          <li v-for="user in role.users" :key="user">
            <code>{{ user }}</code>
            <button v-if="role.canEdit" class="btn" :disabled="busy"
              :aria-label="'Remove ' + role.title + ' from ' + user" @click="change(role, user, false)">Remove</button>
          </li>
        </ul>
      </div>
    </section>
  </template>
</template>
