<script setup>
import { computed } from 'vue'
import { CircleHelp, ListTree } from 'lucide-vue-next'
import { t } from './locale.js'

const props = defineProps({ task: { type: Object, required: true }, scope: Object, outcome: String })
const contract = computed(() => props.task.status?.plan?.deliveryContract)
const planned = computed(() => contract.value?.workItems || [])
// A draft has no fitted capabilities. Keep it distinct from the saved plan.
const covered = computed(() => planned.value.length > 1 && contract.value.objective === props.outcome)
const parts = computed(() => {
  if (!props.scope) return planned.value.filter(part => part.state === 'proposed')
  return covered.value ? [] : props.scope.outcomes.map(deliverable => ({ id: deliverable, deliverable }))
})
const uncertain = computed(() => !props.scope && planned.value.some(part => part.state !== 'proposed'))
const boundaries = computed(() => props.scope?.boundaries || [])
const together = computed(() => !!props.scope && !covered.value && !parts.value.length && !boundaries.value.length)
const title = computed(() => {
  if (props.scope) return t('Suggested scope', 'Escopo sugerido')
  return parts.value.length > 1 ? t('Proposed deliverables', 'Entregas propostas') : t('Scope to confirm', 'Escopo a confirmar')
})
const checks = {
  'API review': ['Revisão da API', 'Match each finding to the contract and its impact on clients.',
    'Confira cada problema no contrato e o impacto nos clientes.'],
  'Code review': ['Revisão de código', 'Trace each finding to the supplied code.', 'Localize cada problema no código fornecido.'],
  'Migration guide': ['Guia de migração', 'Compare the old and new examples.', 'Compare os exemplos de antes e depois.'],
  'Technical documentation': ['Documentação técnica', 'Check the examples against the interface.', 'Confira os exemplos com a interface.'],
  'README': ['README', 'Check the usage steps against the supplied project.', 'Confira as instruções de uso com o material do projeto.'],
  'Design comparison': ['Comparação de alternativas', 'Check the trade-offs against the constraints.',
    'Confira as vantagens e limitações de cada opção frente às restrições.'],
  'Proposed code change': ['Proposta de alteração de código', 'Compare the patch with the requested behavior.',
    'Compare a alteração com o comportamento solicitado.'],
  'Proposed tests': ['Proposta de testes', 'Check inputs and expected results.', 'Confira entradas e resultados esperados.'],
  'Test cases': ['Casos de teste', 'Check inputs and expected results.', 'Confira entradas e resultados esperados.'],
  'Test plan': ['Plano de testes', 'Check the scenarios, inputs and expected results.',
    'Confira cenários, entradas e resultados esperados.'],
}
</script>

<template>
  <section v-if="together || boundaries.length || parts.length > 1 || uncertain"
    class="breakdown" :class="scope ? 'suggestion' : 'panel'" :aria-label="title">
    <div class="section-header">
      <h3 v-if="scope">{{ title }}</h3>
      <h2 v-else>{{ title }}</h2>
      <ListTree :size="20" aria-hidden="true" />
    </div>
    <p v-if="together">{{ t('Keep edits, checks and evidence for the same result in one task.',
      'Mantenha na mesma tarefa as alterações, verificações e evidências de um mesmo resultado.') }}</p>
    <template v-if="parts.length > 1">
      <p v-if="scope">{{ t('Check each result separately. This preview creates no tasks.',
        'Confira cada resultado em separado. A prévia não cria tarefas.') }}</p>
      <p v-else>{{ t('These results can be checked separately within one task.',
        'Você pode conferir cada resultado separadamente na mesma tarefa.') }}</p>
      <ul>
        <li v-for="part in parts" :key="part.id">
          <strong>{{ t(part.deliverable, checks[part.deliverable]?.[0] || part.deliverable) }}</strong>
          <p v-if="checks[part.deliverable]">{{ t(checks[part.deliverable][1], checks[part.deliverable][2]) }}</p>
          <code v-if="part.capability">{{ part.capability }}</code>
        </li>
      </ul>
    </template>
    <p v-if="uncertain" class="question">
      <CircleHelp :size="17" aria-hidden="true" />{{ t('Which steps support the same result? Keep them together.',
        'Quais passos levam ao mesmo resultado? Mantenha esses passos juntos.') }}
    </p>
    <p v-if="boundaries.includes('dependency')" class="question">
      <CircleHelp :size="17" aria-hidden="true" />{{ t('Confirm what must be approved or delivered before work can continue.',
        'Confirme o que precisa ser aprovado ou entregue para o trabalho avançar.') }}
    </p>
    <p v-if="boundaries.includes('handoff')" class="question">
      <CircleHelp :size="17" aria-hidden="true" />{{ t('Confirm who takes over and what they need to receive.',
        'Confirme quem assume a próxima etapa e o que precisa receber.') }}
    </p>
  </section>
</template>

<style scoped>
.breakdown { overflow-wrap: anywhere }
.suggestion { border-top: 1px solid var(--line); padding-top: 14px; margin-top: 14px }
.suggestion h3 { margin: 0; font-size: 1rem }
.suggestion .section-header { margin-bottom: 8px }
.breakdown p, .breakdown ul { margin: 0; padding: 0 }
.breakdown p { color: var(--muted); line-height: 1.5; font-size: .93rem }
.breakdown li { display: grid; gap: 5px; padding: 12px 0; border-top: 1px solid var(--line) }
.breakdown li:first-child { margin-top: 12px }
.breakdown li:last-child { padding-bottom: 0 }
.breakdown code { justify-self: start; font-size: .85rem }
.breakdown .question { display: flex; align-items: flex-start; gap: 6px }
.question svg { flex: none; margin-top: 3px; color: var(--warning) }
.breakdown p + p, .breakdown ul + p { margin-top: 12px }
</style>
