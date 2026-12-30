<script setup>
import { computed } from 'vue'
import { t } from './locale.js'
import { catalogLink } from './shared.js'

const props = defineProps({ plan: { type: Object, required: true } })
const adaptation = computed(() => props.plan.adaptation)
const source = computed(() => adaptation.value.case)
const comparison = computed(() => adaptation.value.catalogComparison)
// Older plans retain the Case and catalog comparison without a distance.
const fit = computed(() => {
  const value = adaptation.value.fit
  if (!source.value || !value || !Number.isInteger(value.changes) || !Number.isInteger(value.total) ||
    value.changes < 0 || value.total < 0 || value.changes > value.total ||
    !Number.isInteger(value.alternatives) || value.alternatives < 0 || !Array.isArray(value.replaced)) return null
  return value
})
function replacement(name) {
  const before = source.value.componentVersions?.[name]
  const after = props.plan.components?.find(c => c.name === name)?.version
  return before && after ? name + ' · ' + before + ' → ' + after : name
}
function revisions(names, previous) {
  return names?.map(name => {
    if (!fit.value?.replaced.includes(name)) return name
    const version = previous ? source.value.componentVersions?.[name] : props.plan.components?.find(c => c.name === name)?.version
    return version ? name + ' ' + version : name
  }).join(', ') || '—'
}
</script>

<template>
  <section class="case-adaptation" :aria-label="t('Case adaptation', 'Adaptação do caso')">
    <template v-if="source">
      <div>
        <h3>{{ t('Approved Case', 'Caso aprovado') }} · <a :href="catalogLink(source.name)">{{ source.name }}</a></h3>
        <p class="muted">{{ t('Version', 'Versão') }} {{ source.version }} · {{ t('Generation', 'Geração') }}
          {{ source.generation }} · {{ t('Approved by', 'Aprovação de') }} {{ source.approvedBy }}</p>
      </div>
      <p v-if="source.matchBasis === 'uid-generation'">{{ t('Matched by UID and generation. These revisions take priority over version-only matches.',
        'Correspondência por UID e geração. Essas revisões têm prioridade sobre as que coincidem apenas pela versão.') }}</p>
      <p v-else-if="source.matchBasis === 'version-only'">{{ t('Only component versions were matched. UID and generation matches take priority.',
        'Só as versões dos componentes foram comparadas. Correspondências por UID e geração têm prioridade.') }}</p>
      <template v-if="fit">
        <dl class="distance">
          <div><dt>{{ t('Adaptation distance', 'Distância de adaptação') }}</dt>
            <dd v-if="fit.total">{{ fit.changes }} / {{ fit.total }}</dd>
            <dd v-else>—</dd></div>
          <div><dt>{{ t('Other Cases', 'Outros casos') }}</dt><dd>{{ fit.alternatives }}</dd></div>
        </dl>
        <p v-if="!fit.total" class="muted">{{ t('No component revisions to compare.', 'Sem revisões de componentes para comparar.') }}</p>
        <p v-else class="muted">{{ t('Added or omitted revisions out of all distinct component name and version pairs in the Case and plan.',
          'Revisões adicionadas ou omitidas entre todos os pares distintos de nome e versão dos componentes do caso e do plano.') }}
          <template v-if="fit.replaced.length">{{ t('A replacement counts both revisions.',
            'Uma substituição conta as duas revisões.') }}</template>
        </p>
      </template>
      <dl class="components">
        <div v-if="fit?.replaced.length"><dt>{{ t('Replaced', 'Substituídos') }}</dt>
          <dd>{{ fit.replaced.map(replacement).join(', ') }}</dd></div>
        <div><dt>{{ t('Retained', 'Mantidos') }}</dt><dd>{{ adaptation.retained?.join(', ') || '—' }}</dd></div>
        <div><dt>{{ t('Added', 'Adicionados') }}</dt><dd>{{ revisions(adaptation.added, false) }}</dd></div>
        <div><dt>{{ t('Omitted', 'Omitidos') }}</dt><dd>{{ revisions(adaptation.omitted, true) }}</dd></div>
      </dl>
    </template>
    <p v-else>{{ t('Composed from the project catalog. No Case contributed to this proposal.',
      'A proposta usa o catálogo do projeto. Nenhum caso contribuiu para a configuração.') }}</p>
    <div v-if="comparison" class="comparison">
      <h3>{{ t('Catalog comparison', 'Comparação com o catálogo') }}</h3>
      <p v-if="comparison.effect === 'changed'">
        {{ t('The Case changed the initial catalog choice', 'O caso alterou a configuração inicial do catálogo') }} ({{ comparison.agent }}).
        <template v-if="comparison.added?.length">{{ t('Added', 'Adicionados') }} {{ comparison.added.join(', ') }}. </template>
        <template v-if="comparison.removed?.length">{{ t('Removed', 'Removidos') }} {{ comparison.removed.join(', ') }}. </template>
        {{ comparison.promptChanged ? t('The executor prompt changed.', 'As instruções do executor mudaram.')
          : t('The executor prompt stayed the same.', 'As instruções do executor permaneceram iguais.') }}
      </p>
      <p v-else-if="comparison.effect === 'unchanged'">{{ t('The catalog alone proposed the same configuration.',
        'O catálogo sozinho propôs a mesma configuração.') }}</p>
      <p v-else>{{ t('The catalog alone could not identify a sufficient configuration.',
        'O catálogo sozinho não encontrou uma configuração suficiente.') }}</p>
      <p class="muted">{{ t('This comparison uses catalog rankings before runtime checks. No alternative was run.',
        'A comparação usa a classificação do catálogo antes das verificações do ambiente. Nenhuma alternativa foi executada.') }}</p>
    </div>
    <small>{{ t('Required capabilities', 'Capacidades necessárias') }} · {{ (plan.requiredCapabilities || []).join(', ') }}</small>
  </section>
</template>

<style scoped>
.case-adaptation { display: grid; gap: 10px; margin: 12px 0; font-size: .9rem; line-height: 1.5; overflow-wrap: anywhere }
h3, dl, p, dd { margin: 0 }
h3 { font-size: .95rem }
.muted, dt, small { color: var(--muted); font-size: .87rem }
.distance { display: grid; grid-template-columns: 3fr 2fr; gap: 10px; background: var(--accent-soft); border-radius: 10px; padding: 11px 14px }
.distance div { display: flex; flex-direction: column; justify-content: space-between }
.distance dd { font-weight: 680; color: var(--accent); font-size: 1.2rem; font-variant-numeric: tabular-nums }
.components { display: grid; gap: 5px }
.components div { display: flex; gap: 10px }
.components dt { flex: 0 0 6rem }
.comparison { border-top: 1px solid var(--line); padding-top: 10px; display: grid; gap: 6px }
</style>
