<script setup>
import { computed, ref } from 'vue'
import {
  ArrowLeft, Braces, Cable, ChevronRight, Fingerprint, SlidersHorizontal, Blocks,
  BookOpen, CircleAlert, ChevronDown, Network,
} from 'lucide-vue-next'
import { t } from './locale.js'
import { catalogLink, label } from './shared.js'
import { capabilityName, configuration, descriptionText, entryIcon, fieldName, fieldValue, stateName, typeName } from './CatalogFields.js'
import { fromProfile } from './CurationDocuments.js'
import ReviewText from './ReviewText.vue'

const props = defineProps({ entry: Object, byName: Map, codexPilot: Boolean, localReview: Boolean, parent: Object })
const spec = computed(() => props.entry.spec)
const config = computed(() => configuration(props.entry, props.byName))
const instructions = computed(() => spec.value.category === 'Skill' && (config.value.instructions || config.value.instruction))
const original = ref(false)
const skill = computed(() => instructions.value && spec.value.settings.instructions
  ? fromProfile(props.entry, label(props.entry)) : null)
const fields = computed(() => Object.entries(config.value).filter(([key, value]) =>
  !(instructions.value && ['instructions', 'instruction'].includes(key)) &&
  value != null && (typeof value === 'object' ? Object.keys(value).length > 0 : String(value).trim())))
const identifiers = computed(() => [
  [t('Catalog identifier', 'Identificador do catálogo'), props.entry.name],
  [t('Version', 'Versão'), spec.value.version],
  ['Namespace', props.entry.namespace],
  [t('Reference', 'Referência'), spec.value.reference],
  [t('Capability identifiers', 'Identificadores de capacidade'), spec.value.capabilities?.join(', ')],
  ['UID', props.entry.uid],
  [t('Revision', 'Revisão'), props.entry.revision],
  [t('Generation', 'Geração'), props.entry.generation],
].filter(([, value]) => value != null && value !== ''))
const pins = computed(() => Object.entries(spec.value.componentVersions || {}).map(([name, version]) => {
  const item = props.byName.get(name)
  return { name, version, item: item?.spec.version === version ? item : null, condition: spec.value.componentConditions?.[name] }
}))
const usedBy = computed(() => [...props.byName.values()].filter(item => item.name !== props.entry.name &&
  spec.value.version && item.spec.componentVersions?.[props.entry.name] === spec.value.version))
</script>

<template>
  <nav class="cat-path" :aria-label="t('Catalog navigation', 'Navegação do catálogo')">
    <a href="#/catalog"><ArrowLeft :size="17" aria-hidden="true" />{{ t('Catalog', 'Catálogo') }}</a>
    <template v-if="parent">
      <ChevronRight :size="15" aria-hidden="true" />
      <a :href="catalogLink(parent.name)">{{ label(parent) }}</a>
    </template>
  </nav>
  <header class="cat-heading">
    <span class="cat-icon" :data-type="spec.category" :class="{ mint: spec.capabilities?.includes('docs.write') }">
      <component :is="entryIcon(spec)" :size="27" aria-hidden="true" />
    </span>
    <div>
      <div class="cat-meta">
        <span>{{ typeName(spec.category) }}<template v-if="spec.version && spec.version !== label(entry)"> · {{ spec.version }}</template></span>
        <span v-if="codexPilot || localReview" class="cat-snapshot">{{ codexPilot ? t('Local snapshot', 'Registro local') : t('Batch snapshot', 'Registro do lote') }}</span>
        <span v-else-if="spec.enabled !== undefined" class="cat-state">{{ spec.enabled ? t('Enabled', 'Ativo') : t('Disabled', 'Desativado') }}</span>
      </div>
      <h1>{{ label(entry) }}</h1>
    </div>
    <p v-if="spec.description" class="cat-description">{{ descriptionText(spec) }}</p>
  </header>
  <slot name="editor">
    <div class="cat-layout" :class="{ single: !pins.length && !usedBy.length && !$slots.controls }">
      <div>
        <slot name="history" />
        <section class="cat-surface cat-config">
          <template v-if="fields.length || spec.capabilities?.length">
            <h2><SlidersHorizontal :size="19" aria-hidden="true" />{{ t('Configuration', 'Configuração') }}</h2>
            <dl class="cat-table">
              <div v-if="spec.capabilities?.length">
                <dt>{{ t('Capabilities', 'Capacidades') }}</dt>
                <dd class="cat-tags">
                  <span v-for="cap in spec.capabilities" :key="cap">{{ capabilityName(cap) }}</span>
                </dd>
              </div>
              <div v-for="[key, value] in fields" :key="key">
                <dt>{{ fieldName(key) }}</dt>
                <dd>
                  <pre v-if="typeof value === 'object' || String(value).length > 220" tabindex="0" :aria-label="fieldName(key)">{{ fieldValue(key, value) }}</pre>
                  <template v-else>{{ fieldValue(key, value) }}</template>
                </dd>
              </div>
            </dl>
            <p v-if="config.requestedModel" class="cat-note">{{ t('This setting does not confirm which model handled a request.', 'Esta configuração não confirma qual modelo atendeu à solicitação.') }}</p>
          </template>
          <template v-if="instructions">
            <div class="cat-instruction-title">
              <h2 id="cat-instructions"><BookOpen :size="19" aria-hidden="true" />{{ t('Skill instructions', 'Instruções da skill') }}</h2>
              <button class="btn" :aria-pressed="original" aria-controls="cat-reader" @click="original = !original">
                <Braces :size="17" aria-hidden="true" />{{ t('Original', 'Original') }}
              </button>
            </div>
            <div :key="original" id="cat-reader" class="cat-instructions" role="region" tabindex="0" aria-labelledby="cat-instructions">
              <pre v-if="original">{{ instructions }}</pre>
              <template v-else>
                <p v-if="skill?.applies && skill.applies !== spec.description" class="cat-applies">{{ skill.applies }}</p>
                <ReviewText document :text="skill?.body || instructions" />
              </template>
            </div>
            <p class="cat-note" v-if="codexPilot || localReview">{{ t('Check Inputs on the task to verify what was sent.', 'Confira nos insumos da tarefa o que foi enviado.') }}</p>
            <p class="cat-note" v-else>{{ t('A managed run records the selected version and instruction digest.', 'A execução gerenciada registra a versão e o resumo criptográfico das instruções.') }}</p>
          </template>
          <a v-if="codexPilot && entry.registrationKind === 'activity'" href="#/connections" class="cat-back">
            <Cable :size="18" aria-hidden="true" />{{ t('Open project connections', 'Abrir conexões do projeto') }}
          </a>
          <details class="cat-ids">
            <summary>
              <Fingerprint :size="20" aria-hidden="true" />{{ t('Identifiers', 'Identificadores') }}
              <ChevronDown :size="17" aria-hidden="true" />
            </summary>
            <dl class="cat-table">
              <div v-for="[title, value] in identifiers" :key="title">
                <dt>{{ title }}</dt><dd><code>{{ value }}</code></dd>
              </div>
            </dl>
          </details>
        </section>
      </div>
      <div v-if="pins.length || usedBy.length || $slots.controls">
        <section v-if="pins.length" class="cat-surface cat-related" aria-labelledby="cat-pins">
          <h2 id="cat-pins"><Blocks :size="19" aria-hidden="true" />{{ t('Component revisions', 'Versões dos componentes') }}</h2>
          <div class="cat-stack">
            <template v-for="{name, version, item, condition} in pins" :key="name">
              <a v-if="item" class="cat-id cat-link" :href="catalogLink(name)">
                <span class="cat-icon" :data-type="item.spec.category">
                  <component :is="entryIcon(item.spec)" :size="19" aria-hidden="true" />
                </span>
                <div><strong>{{ label(item) }}</strong>
                  <div class="cat-meta">{{ typeName(item.spec.category) }}<template v-if="version !== label(item)"> · {{ version }}</template></div>
                  <p v-if="condition" class="cat-meta">{{ condition }}</p>
                  <span v-if="item.spec.enabled === false || item.reviewState" class="cat-meta">
                    {{ [item.spec.enabled === false && t('Disabled', 'Desativado'), stateName(item.reviewState)].filter(Boolean).join(' · ') }}
                  </span>
                </div>
                <ChevronRight class="cat-arrow" :size="17" aria-hidden="true" />
              </a>
              <div v-else class="cat-id cat-missing">
                <CircleAlert :size="19" aria-hidden="true" />
                <div><strong>{{ name }} · {{ version }}</strong><p>{{ t('Pinned version unavailable', 'Versão definida indisponível') }}</p></div>
              </div>
            </template>
          </div>
        </section>
        <section v-if="usedBy.length" class="cat-surface cat-related" aria-labelledby="cat-users">
          <h2 id="cat-users"><Network :size="19" aria-hidden="true" />{{ t('Used by', 'Usado por') }}</h2>
          <div class="cat-stack">
            <a v-for="item in usedBy" :key="item.name" :href="catalogLink(item.name)" class="cat-id cat-link">
              <span class="cat-icon" :class="{ mint: item.spec.capabilities?.includes('docs.write') }">
                <component :is="entryIcon(item.spec)" :size="19" aria-hidden="true" />
              </span>
              <div><strong>{{ label(item) }}</strong><div class="cat-meta">{{ typeName(item.spec.category) }} · {{ item.spec.version }}</div></div>
              <ChevronRight class="cat-arrow" :size="17" aria-hidden="true" />
            </a>
          </div>
        </section>
        <slot name="controls" />
      </div>
    </div>
  </slot>
</template>
