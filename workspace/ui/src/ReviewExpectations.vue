<script setup>
import { computed, ref, watch } from 'vue'
import { ScanEye, CircleHelp } from 'lucide-vue-next'
import { t } from './locale.js'
import { api } from './shared.js'
import { evidenceType, workType } from './taskTypes.js'
import TaskBreakdown from './TaskBreakdown.vue'

const props = defineProps({ task: Object, brief: Object, report: Boolean, live: Boolean })
const preview = ref(null)
const waiting = ref(false)
const failed = ref(null)
const saved = computed(() => props.task.reviewPreview || props.task.deliveryReview)
const request = computed(() => props.live ? JSON.stringify({
  outcome: props.brief.outcome || '', acceptance: props.brief.acceptance || '', report: props.report,
}) : '')
watch([request, () => props.task.metadata.name], ([value, name], _, cleanup) => {
  preview.value = null
  failed.value = null
  waiting.value = !!value
  if (!value) return
  let current = true
  const timer = setTimeout(async () => {
    try {
      const result = await api('tasks/' + encodeURIComponent(name) + '/review-preview', JSON.parse(value))
      if (current) preview.value = result
    } catch (error) {
      if (current) failed.value = error
    } finally {
      if (current) waiting.value = false
    }
  }, 240)
  cleanup(() => { current = false; clearTimeout(timer) })
}, { immediate: true })
const view = computed(() => props.live ? preview.value : saved.value)
const kind = computed(() => workType(view.value ? { reviewPreview: view.value } : props.task))
const criteria = computed(() => view.value?.criteria || [])
</script>
<template>
  <section class="expectations" :aria-busy="waiting" :aria-label="t('Review preview','Previsão da avaliação')">
    <div class="expected-type">
      <span><component :is="kind.icon" :size="22" /></span>
      <div><small>{{ t('Task type','Tipo de tarefa') }}</small><h2>{{ kind.label }}</h2></div>
    </div>
    <h3><ScanEye :size="18" />{{ t('Expected evidence','Evidências esperadas') }}</h3>
    <p v-if="waiting" role="status">{{ t('Updating…','Atualizando…') }}</p>
    <p v-else-if="failed?.status === 413" role="alert">{{ t('The preview request exceeds 3 MiB. Reduce the total size of the submitted text.', 'A solicitação de prévia excede 3 MiB. Reduza o tamanho total do texto enviado.') }}</p>
    <p v-else-if="failed" role="status">{{ t('Preview unavailable. Check the plan before running.', 'Prévia indisponível. Confira o plano antes da execução.') }}</p>
    <template v-else>
      <div class="expected-types">
        <span v-for="type in view?.expected" :key="type"><component :is="evidenceType(type).icon" :size="17"/>{{ evidenceType(type).label }}</span>
      </div>
      <ol v-if="criteria.length" tabindex="0" :aria-label="t('Checks by criterion','Conferência por critério')">
        <li v-for="c in criteria" :key="c.id">
          <b>{{ c.id }}</b><div><p>{{ c.text }}</p>
          <span v-for="type in c.expected" :key="type"><component :is="evidenceType(type).icon" :size="16"/>{{ evidenceType(type).label }}</span></div>
        </li>
      </ol>
      <p v-if="criteria.some(c=>c.expected.some(k=>!view.expected.includes(k)))" class="additional">
        <CircleHelp :size="17"/>{{ t('Additional evidence may need an independent source.', 'A conferência pode exigir outras fontes além da entrega do agente.') }}
      </p>
      <TaskBreakdown v-if="view?.scope" :task="task" :scope="view.scope" :outcome="brief?.outcome" />
    </template>
  </section>
</template>
<style scoped>
.expectations{padding:21px;border-radius:var(--radius);border:1px solid var(--line);background:var(--surface);box-shadow:var(--shadow)}
.expected-type,h3,span,li,.additional{display:flex;align-items:center;gap:9px}
.expected-type{gap:13px;border-bottom:1px solid var(--line);padding-bottom:16px}
.expected-type>span{background:var(--accent-soft);color:var(--accent);border-radius:12px;padding:11px}
h2,h3,p{margin:0}
h2{font-size:1.1rem}
h3{margin:15px 0 10px;font-size:1rem}
p,span{line-height:1.5;font-size:.93rem}
svg{flex:none}
.expected-types,ol{display:grid;gap:8px}
.expected-types span{color:var(--accent);font-weight:600}
ol{padding:0;margin:16px 0 0;max-height:20rem;overflow:auto;scrollbar-width:thin}
li{align-items:start;border-top:1px solid var(--line);padding:12px 3px 6px 0;overflow-wrap:anywhere}
li b{font-size:.85rem;color:var(--muted);padding-top:2px}
li span{margin-top:6px;color:var(--accent)}
.additional{align-items:start;color:var(--warning);margin-top:12px;font-size:.88rem}
</style>
