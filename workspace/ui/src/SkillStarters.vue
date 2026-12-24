<script setup>
import { computed, ref } from 'vue'
import dashboard from './skills/suse-dashboard-design/SKILL.md?raw'
import collector from './skills/otel-collector-review/SKILL.md?raw'
import obs from './skills/obs-build-plan/SKILL.md?raw'
import ibs from './skills/ibs-build-plan/SKILL.md?raw'

defineProps({ catalog: Boolean, busy: Boolean })
defineEmits(['copy'])

// Only the four bundled files use this exact Curation export format.
function starter(label, capability, raw) {
  const instructions = raw.replaceAll('\r\n', '\n')
  const match = instructions.match(/^---\nname: (.+)\ndescription: (.+)\nmetadata:\n  version: (.+)\n---\n\n# (.+)\n\n([\s\S]+?)\n\n## Limits\n\n([\s\S]+?)\n\n## Source\n\n(.+)\n$/)
  if (!match) throw new Error('Invalid bundled skill format for ' + label)
  const [, name, applies, version, title, body, exception, source] = match
  return { label, instructions, document: {
    kind: 'Skill', name: JSON.parse(name), applies: JSON.parse(applies), version: JSON.parse(version),
    title, body, exception, source, capability,
  } }
}

const starters = [
  starter('SUSE Observability', 'observability.dashboard.design', dashboard),
  starter('OpenTelemetry', 'otel.pipeline.review', collector),
  starter('Public OBS', 'obs.build.prepare', obs),
  starter('Internal IBS', 'ibs.build.prepare', ibs),
]
const selected = ref(0)
const current = computed(() => starters[selected.value])
</script>

<template>
  <div class="starters stack-form">
    <label>Engineering templates
      <select v-model="selected">
        <option v-for="(s, i) in starters" :value="i" :key="s.document.name">{{ s.label }}</option>
      </select>
    </label>
    <div aria-live="polite">
      <strong>{{ current.document.title }}</strong>
      <p class="meta">v{{ current.document.version }} · {{ current.document.capability }}</p>
      <p>{{ current.document.applies }}</p>
    </div>
    <button class="btn" type="button" :disabled="busy" @click="$emit('copy', current)">
      {{ catalog ? 'Fill from template' : 'Create skill draft' }}
    </button>
    <details :key="selected">
      <summary>Inspect instructions and limits</summary>
      <pre tabindex="0">{{ current.instructions }}</pre>
    </details>
    <p class="meta">{{ catalog ? 'Starts disabled. Choose whether to offer it after review.' : 'Drafts stay local until you share them.' }} No tools or access granted.</p>
  </div>
</template>

<style scoped>
.starters { min-width: 0; gap: .65rem 1.5rem; overflow-wrap: anywhere; align-items: center }
.starters > *, .starters label { min-width: 0 }
.starters label { display: grid; gap: .4rem; font-weight: 650 }
.starters select { width: 100%; min-width: 0; min-height: 44px }
.starters summary { cursor: pointer; color: var(--accent); font-weight: 600; font-size: .875rem; padding: .35rem 0 }
.starters p { margin: 0 }
.starters div p:last-child { margin-top: .4rem; font-size: .9rem; line-height: 1.4 }
.starters pre { max-height: 20rem; background: var(--subtle); padding: .85rem; white-space: pre-wrap; overflow: auto; color: var(--ink) }
.starters > button { min-height: 44px; width: 100% }
@media (min-width: 1050px) {
  .starters { grid-template-columns: minmax(11.5rem, 24%) minmax(0, 1fr) auto }
  .starters details[open] { grid-column: 1 / -1 }
  .starters > p { grid-column: 2 / -1 }
}
</style>
