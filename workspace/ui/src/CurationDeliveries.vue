<script setup>
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { ArrowLeft, ArrowUpRight, ChevronRight, Code2, FileText, FilePenLine } from 'lucide-vue-next'
import { api, taskLink, taskPhase, taskTitle, validSourceRevision } from './shared.js'
import { historyLink } from './traceLinks.js'
import { dateLabel, kindName } from './CurationDocuments.js'
import CaseDraft from './CaseDraft.vue'
import LearningProposal from './LearningProposal.vue'
import { t } from './locale.js'

const props = defineProps({ task: String, owner: String, learning: Boolean, linked: Array, refreshKey: Number })
const emit = defineEmits(['open', 'saved'])
const deliveries = ref([])
const remaining = ref([])
const selected = ref(null)
const loading = ref(false)
const error = ref('')
const title = task => taskTitle(task.spec.brief?.outcome || task.status.brief?.outcome || task.spec.request)
const verdict = computed(() => selected.value?.status.evaluation?.verdict)
let revision = 0

async function read(name) {
  const task = await api('tasks/' + encodeURIComponent(name))
  const { status, deliveryReview } = task
  if (task.metadata.name === name && props.owner && task.spec.requestedBy === props.owner &&
    taskPhase(task) === 'Succeeded' && status.plan?.adaptation?.memory === 'enabled' &&
    status.executionId && status.run?.executionId === status.executionId &&
    validSourceRevision(deliveryReview?.digest) && !deliveryReview.unavailable) return task
}
async function load(more = false) {
  const request = ++revision
  loading.value = true
  error.value = ''
  selected.value = null
  if (!more) {
    deliveries.value = []
    remaining.value = []
  }
  try {
    if (props.task) {
      const task = await read(props.task)
      if (request === revision) selected.value = task
      return
    }
    // The list omits plan memory and receipt validity. Bound detail reads and retain only the list fields.
    if (!more) {
      const tasks = await api('tasks')
      if (request !== revision) return
      remaining.value = tasks.filter(item => item.owner === props.owner && item.phase === 'Succeeded' && item.hasRun)
        .map(item => item.name)
    }
    const names = remaining.value.splice(0, 12)
    for (let offset = 0; offset < names.length && request === revision; offset += 4) {
      const batch = await Promise.allSettled(names.slice(offset, offset + 4).map(read))
      if (request !== revision) return
      for (const result of batch) {
        if (result.status === 'rejected') error.value = t('Some deliveries could not be checked.', 'Não foi possível verificar todas as entregas.')
        else if (result.value) {
          const task = result.value
          deliveries.value.push({ name: task.metadata.name, title: title(task), created: task.metadata.creationTimestamp,
            document: task.status.classification === 'document' })
        }
      }
    }
  } catch {
    if (request === revision) error.value = t('Unable to read deliveries. Try refreshing.', 'Não foi possível ler as entregas. Tente atualizar.')
  } finally {
    if (request === revision) loading.value = false
  }
}
watch(() => [props.task, props.owner, props.refreshKey], () => load(), { immediate: true })
onBeforeUnmount(() => { revision++ })
</script>

<template>
  <section :aria-label="t('Deliveries', 'Entregas')" :aria-busy="loading">
    <a v-if="task" href="#/curation" class="return"><ArrowLeft :size="16" aria-hidden="true" />
      {{ t('All deliveries', 'Todas as entregas') }}</a>
    <p v-if="error" role="alert" class="error">{{ error }}</p>
    <p v-if="loading" role="status" class="cur-intro">{{ t('Checking receipts…', 'Conferindo comprovantes…') }}</p>
    <template v-if="!task">
      <p class="cur-intro">{{ t('Open a completed task with project memory enabled to review what could be reused.',
        'Abra uma tarefa concluída com memória do projeto para ver o que pode ser reaproveitado.') }}</p>
      <div class="cur-sheet">
        <a v-for="item in deliveries" class="cur-row" :key="item.name" :href="'#/curation?task=' + encodeURIComponent(item.name)">
          <span class="cur-icon"><component :is="item.document ? FileText : Code2" :size="20" aria-hidden="true" /></span>
          <span class="cur-info">
            <strong>{{ item.title }}</strong>
            <small>{{ item.document ? t('Document', 'Documento') : t('Code change', 'Alteração de código') }} · {{ dateLabel(item.created) }}</small>
          </span>
          <ChevronRight :size="18" aria-hidden="true" />
        </a>
        <p v-if="!loading && !deliveries.length && !error && !remaining.length" class="cur-empty">{{ t('No eligible deliveries yet.', 'Ainda não há entregas elegíveis.') }}</p>
        <div v-if="remaining.length" class="more">
          <button class="btn" :disabled="loading" type="button" @click="load(true)">{{ t('Check older deliveries', 'Conferir entregas anteriores') }}</button>
        </div>
      </div>
    </template>
    <div v-else-if="!loading" class="selected">
      <div v-if="selected" class="cur-sheet summary">
        <div>
          <small>{{ verdict === 'accepted' ? t('Accepted by owner', 'Aceita pelo responsável') :
            verdict ? t('Needs work', 'Requer ajustes') : t('Awaiting owner evaluation', 'Aguardando avaliação do responsável') }}</small>
          <h3>{{ title(selected) }}</h3>
        </div>
        <a :href="taskLink(task)">{{ t('View delivery', 'Ver entrega') }} <ArrowUpRight :size="15" aria-hidden="true" /></a>
        <a :href="historyLink(task,'evidence')">{{ t('Trace evidence', 'Rastrear evidências') }} <ArrowUpRight :size="15" aria-hidden="true" /></a>
      </div>
      <p v-else-if="!error" role="status" class="cur-warning">{{ t('No eligible receipt for this delivery.', 'Não há comprovante elegível para esta entrega.') }}</p>
      <div v-if="linked.length" class="cur-sheet">
        <button v-for="row in linked" :key="row.saved.item" class="cur-row" type="button" @click="emit('open', row)">
          <FilePenLine :size="19" aria-hidden="true" />
          <span class="cur-info"><strong>{{ row.doc.title }}</strong>
            <small>{{ kindName(row.doc.kind) }} · v{{ row.doc.version }} · R{{ row.saved.revision }}</small>
          </span>
          <ChevronRight :size="18" aria-hidden="true" />
        </button>
      </div>
      <p v-if="selected && !learning && !linked.length && (verdict !== 'accepted' || selected.status.classification !== 'engineering')" class="cur-intro">
        {{ t('No draft is available for this delivery.', 'Esta entrega ainda não tem rascunho disponível.') }}
      </p>
      <CaseDraft v-if="selected && verdict === 'accepted' && selected.status.classification === 'engineering'
        && selected.status.run.toolCalls?.length === 0" :key="selected.metadata.uid" :task="selected" />
      <LearningProposal v-if="selected && learning" :key="selected.status.executionId + selected.deliveryReview.digest"
        :task="selected" :linked="linked" @saved="emit('saved')" @open="emit('open', $event)" />
    </div>
  </section>
</template>

<style scoped>
.return, .summary a { display: inline-flex; align-items: center; gap: 6px; min-height: 42px; font-size: .91rem; font-weight: 650 }
.return { margin-bottom: 12px }
.selected { display: grid; grid-template-columns: minmax(0, 1fr); gap: 16px }
.more { padding: 14px; text-align: center }
.summary { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; padding: 20px }
.summary div { min-width: min(100%, 210px); flex: 1 }
.summary small { color: var(--muted); font-size: .85rem; font-weight: 600 }
.summary h3 { margin-top: 4px; font-size: 1.12rem; letter-spacing: -.025em }
</style>
