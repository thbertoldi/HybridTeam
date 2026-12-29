<script setup>
import { computed } from 'vue'
import { CircleHelp, ListTree } from 'lucide-vue-next'
import { t } from './locale.js'

const props = defineProps({ task: { type: Object, required: true } })
const parts = computed(() => props.task.status?.plan?.deliveryContract?.workItems || [])
const translations = {
  'API review': 'Revisão da API',
  'Code review': 'Revisão de código',
  'Migration guide': 'Guia de migração',
  'Technical documentation': 'Documentação técnica',
  'Design comparison': 'Comparação de alternativas de projeto',
  'Proposed code change': 'Proposta de alteração de código',
  'Proposed tests': 'Proposta de testes',
}
const uncertain = computed(() => parts.value.some(part => part.state !== 'proposed'))
</script>

<template>
  <section v-if="parts.length > 1" class="panel breakdown" aria-labelledby="breakdown-title">
    <div class="section-header">
      <h2 id="breakdown-title">{{ t('Proposed deliverables', 'Entregas propostas') }}</h2>
      <ListTree :size="20" aria-hidden="true" />
    </div>
    <p>{{ t('These parts share one plan. Check each one against the final delivery.',
      'Estas partes compartilham um plano. Confira cada uma na entrega final.') }}</p>
    <ul>
      <li v-for="part in parts" :key="part.id">
        <strong>{{ t(part.deliverable, translations[part.deliverable] || part.deliverable) }}</strong>
        <code>{{ part.capability }}</code>
        <span v-if="part.state !== 'proposed'">
          <CircleHelp :size="16" aria-hidden="true" />{{ t('Scope to confirm', 'Escopo a confirmar') }}
        </span>
      </li>
    </ul>
    <p v-if="uncertain">{{ t('Check whether each capability calls for a separate deliverable.',
      'Confira se cada capacidade exige uma entrega própria.') }}</p>
  </section>
</template>

<style scoped>
.breakdown { overflow-wrap: anywhere }
.breakdown p, .breakdown ul { margin: 0; padding: 0 }
.breakdown p { color: var(--muted); line-height: 1.5; font-size: .93rem }
.breakdown li { display: grid; gap: 5px; padding: 12px 0; border-top: 1px solid var(--line) }
.breakdown li:first-child { margin-top: 12px }
.breakdown li:last-child { padding-bottom: 0 }
.breakdown code { justify-self: start; font-size: .85rem }
.breakdown span { display: flex; align-items: center; gap: 6px; color: var(--warning); font-size: .88rem }
.breakdown ul + p { margin-top: 12px }
</style>
