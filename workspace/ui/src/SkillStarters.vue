<script setup>
import { computed, ref } from 'vue'
import { ArrowRight, BookOpen, Boxes, ChartNoAxesCombined, FileCode2, Package, Workflow } from 'lucide-vue-next'
import { pt, t } from './locale.js'
import { starters, templatePurpose, templateTitle } from './CurationStarters.js'
import { examples, kindName } from './CurationDocuments.js'

defineProps({ catalog: Boolean, busy: Boolean })
defineEmits(['copy'])
const selected = ref(0)
const current = computed(() => starters[selected.value])
const icons = [ChartNoAxesCombined, Workflow, Package, Boxes, FileCode2, BookOpen]
const models = [...starters, ...examples.map(document => ({ document }))]
const starterLabel = label => t(label, ({ 'Public OBS': 'OBS público', 'Internal IBS': 'IBS interno' })[label] || label)
</script>

<template>
  <div v-if="catalog" class="starters stack-form">
    <label>{{ t('Engineering templates', 'Modelos de engenharia') }}
      <select v-model="selected" :disabled="busy">
        <option v-for="(s, i) in starters" :value="i" :key="s.document.name">{{ starterLabel(s.label) }}</option>
      </select>
    </label>
    <div aria-live="polite">
      <strong>{{ templateTitle(current.document, pt) }}</strong>
      <p class="meta">v{{ current.document.version }}</p>
      <p>{{ templatePurpose(current.document, pt) }}</p>
    </div>
    <button class="btn" type="button" :disabled="busy" @click="$emit('copy', current)">
      {{ t('Fill from template', 'Preencher com o modelo') }}
    </button>
    <details :key="selected">
      <summary>{{ t('Inspect instructions and limits', 'Ver instruções e limites') }}</summary>
      <pre tabindex="0">{{ current.instructions }}</pre>
    </details>
    <p class="meta">{{ t('Starts disabled. Review before offering it. No tools or access granted.',
      'Começa desativada. Revise antes de disponibilizar. Nenhum acesso ou ferramenta é concedido.') }}</p>
  </div>
  <div v-else class="models">
    <article v-for="(item, i) in models" :key="item.document.name" class="model">
      <header>
        <component :is="icons[i]" :size="20" aria-hidden="true" />
        <span>{{ kindName(item.document.kind) }}</span>
        <span>v{{ item.document.version }}</span>
      </header>
      <h3>{{ templateTitle(item.document, pt) }}</h3>
      <p>{{ templatePurpose(item.document, pt) }}</p>
      <footer>
        <details>
          <summary>{{ t('Inspect instructions and limits', 'Ver original em inglês') }}</summary>
          <p tabindex="0" lang="en">{{ item.document.body }}</p>
          <p lang="en">{{ item.document.exception }}</p>
        </details>
        <button class="btn" type="button" :disabled="busy" :aria-label="t('Use template', 'Usar modelo') + ' · ' + templateTitle(item.document, pt)"
          @click="$emit('copy', item)">
          {{ t('Use template', 'Usar modelo') }} <ArrowRight :size="16" aria-hidden="true" />
        </button>
      </footer>
    </article>
  </div>
</template>

<style scoped>
.starters { min-width: 0; gap: .65rem 1.5rem; overflow-wrap: anywhere; align-items: center }
.starters > *, .starters label { min-width: 0 }
.starters label { display: grid; gap: .4rem; font-weight: 650 }
.starters select { width: 100%; min-width: 0; min-height: 44px }
summary { cursor: pointer; color: var(--accent); font-weight: 650; font-size: .875rem; padding: .65rem 0 }
.starters p { margin: 0 }
.starters div p:last-child { margin-top: .4rem; font-size: .9rem; line-height: 1.4 }
.starters pre, .model details p { max-height: 20rem; background: var(--subtle); padding: .85rem; white-space: pre-wrap; overflow: auto; color: var(--ink) }
.starters > button { min-height: 44px; width: 100% }
.models { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr)); gap: 16px; align-items: start }
.model { min-width: 0; display: flex; flex-direction: column; padding: 20px; background: var(--surface); border: 1px solid var(--cur-line); border-radius: var(--radius); box-shadow: var(--shadow); align-self: stretch }
.model header, .model footer { display: flex; align-items: center; gap: 10px; flex-wrap: wrap }
.model header { font-size: .85rem; color: var(--accent); font-weight: 650 }
.model header span:last-child { margin-left: auto; color: var(--muted); font-variant-numeric: tabular-nums }
.model h3 { font-size: 1.12rem; letter-spacing: -.025em; margin: 14px 0 6px }
.model p { color: var(--muted); font-size: .925rem; margin-bottom: 17px }
.model footer { border-top: 1px solid var(--line); margin-top: auto; padding-top: 12px; justify-content: space-between }
.model details[open] { flex-basis: 100%; min-width: 0 }
@media (min-width: 1050px) {
  .starters { grid-template-columns: minmax(11.5rem, 24%) minmax(0, 1fr) auto }
  .starters details[open] { grid-column: 1 / -1 }
  .starters > p { grid-column: 2 / -1 }
}
</style>
