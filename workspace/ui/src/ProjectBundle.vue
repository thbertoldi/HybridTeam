<script setup>
import { computed, onUnmounted, ref, watch } from 'vue'
import { Download } from 'lucide-vue-next'
import { t } from './locale.js'

const props = defineProps({ task: { type: Object, required: true }, visible: { type: Boolean, default: true } })
const name = computed(() => props.task.metadata.name)
const execution = computed(() => props.task.status.executionId)
const description = computed(() => 'bundle-contents-' + name.value)
const busy = ref(false)
const failure = ref('')
let pending

function reset() {
  pending?.abort()
  pending = null
  failure.value = ''
  busy.value = false
}
watch([name, execution, () => props.task.metadata.uid, () => props.visible], reset)
onUnmounted(reset)

async function download() {
  if (busy.value || !props.visible || !name.value || !execution.value) return
  const file = name.value, expected = execution.value
  const request = new AbortController()
  pending = request
  busy.value = true
  failure.value = ''
  try {
    const response = await fetch('/api/tasks/' + encodeURIComponent(file) + '/bundle', {
      method: 'GET', credentials: 'same-origin', cache: 'no-store', redirect: 'error', signal: request.signal,
      headers: { Accept: 'application/zip', 'X-HybridTeam-Workspace': '1' },
    })
    if (request.signal.aborted) return
    if (response.status === 401) {
      window.dispatchEvent(new Event('workspace-session-ended'))
      return
    }
    if (response.status === 403) {
      failure.value = 'denied'
      return
    }
    const type = response.headers.get('Content-Type')?.split(';')[0].trim().toLowerCase()
    if (response.status !== 200 || type !== 'application/zip' || response.headers.get('X-Execution-Id') !== expected) {
      failure.value = 'unverified'
      return
    }
    const archive = await response.blob()
    if (request.signal.aborted || expected !== execution.value || file !== name.value || !props.visible) return
    if (!archive.size) {
      failure.value = 'unverified'
      return
    }
    const link = document.createElement('a')
    const url = URL.createObjectURL(archive)
    link.href = url
    link.download = file + '-delivery.zip'
    link.hidden = true
    document.body.append(link)
    try {
      link.click()
    } finally {
      link.remove()
      setTimeout(() => URL.revokeObjectURL(url), 1000)
    }
  } catch {
    if (!request.signal.aborted) failure.value = 'unavailable'
  } finally {
    if (pending === request) {
      pending = null
      busy.value = false
    }
  }
}
</script>

<template>
  <div v-if="visible && name && execution" class="project-bundle">
    <button type="button" class="btn" :disabled="busy" :aria-busy="busy" :aria-describedby="description" @click="download">
      <Download :size="17" aria-hidden="true" />{{ t('Download ZIP','Baixar ZIP') }}
    </button>
    <span :id="description">{{ t('Only the patch, test and instructions for local verification.',
      'Apenas o patch, o teste e as instruções para validar localmente.') }}</span>
    <span v-if="busy" role="status">{{ t('Downloading…','Baixando…') }}</span>
    <span v-else-if="failure" role="alert">
      {{ failure==='denied' ? t('You do not have access to this ZIP.','Você não tem acesso a este ZIP.') :
        failure==='unverified' ? t('Could not verify the ZIP for this run. Refresh the task.',
          'Não foi possível conferir o ZIP desta execução. Atualize a tarefa.') :
        t('The download failed. Try again.','O download falhou. Tente novamente.') }}
    </span>
  </div>
</template>

<style scoped>
.project-bundle {
  position: sticky; left: 0; display: flex; flex-wrap: wrap; align-items: center; gap: 6px 13px;
  border-bottom: 1px solid var(--line); padding: 8px var(--pad, 16px); color: var(--muted);
  font-size: .86rem; line-height: 1.45; overflow-wrap: anywhere;
}
.project-bundle button { min-height: 44px; font-size: .88rem; color: var(--accent); padding: 7px 12px }
.project-bundle span { flex: 1 1 16rem }
.project-bundle [role] { flex-basis: 100% }
.project-bundle [role=alert] { color: var(--danger) }
</style>
