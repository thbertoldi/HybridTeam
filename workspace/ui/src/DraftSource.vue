<script setup>
import { computed } from 'vue'
import { ArrowUpRight, Paperclip, RotateCw } from 'lucide-vue-next'
import { t } from './locale.js'
import { validSourceRevision, when } from './shared.js'

const props = defineProps({ draft: Object, current: Object, busy: Boolean, review: Boolean, ready: Boolean })
defineEmits(['refresh', 'use-current'])
const changed = computed(() => props.current && props.current.sourceRevision !== props.draft.sourceRevision)
const versions = computed(() => changed.value ? [props.draft, props.current] : [props.draft])
</script>

<template>
  <section class="source" :aria-label="t('Imported source', 'Origem importada')">
    <div class="source-header">
      <strong><Paperclip :size="15" />{{ draft.connection_name }} · {{ draft.source_key }}</strong>
      <div class="actions">
        <a class="text-link" :href="'#/activity?item=' + encodeURIComponent(draft.id)"
          target="_blank" rel="noopener" :aria-description="t('Opens the current import in a new tab', 'Abre a importação atual em outra aba')">
          {{ t('Review source', 'Revisar origem') }} <ArrowUpRight :size="14" />
        </a>
        <button type="button" class="text-btn" :disabled="busy" @click="$emit('refresh')"
          :title="t('Read the latest import in Studio. Use Sync now in Connections to update it.', 'Consulte a última importação. Use Sincronizar em Conexões para atualizá-la.')">
          <RotateCw :size="14" />{{ t('Refresh source', 'Atualizar origem') }}
        </button>
      </div>
    </div>
    <div id="source-status" role="status">
      <p v-if="!current && busy">{{ t('Checking the current import…', 'Verificando a importação…') }}</p>
      <p v-else-if="current?.sourceEnabled === false" class="warning">
        <strong>{{ t('Source paused', 'Origem pausada') }}</strong>
        {{ t('Refresh the source after the connection resumes. Your draft is unchanged.', 'Atualize a origem quando a conexão for retomada. Seu rascunho está preservado.') }}
      </p>
      <p v-else-if="!ready" class="warning">
        <strong>{{ t('Source revision unavailable', 'Revisão indisponível') }}</strong>
        {{ t('Refresh the source to verify its revision before starting this task.', 'Atualize a origem para verificar a revisão antes de iniciar a tarefa.') }}
      </p>
      <p v-else-if="review" class="warning">
        <strong>{{ changed ? t('Source changed', 'A origem mudou') : t('Review the source revision', 'Revise a origem') }}</strong>
        {{ t('Review the latest import. Your edits will stay in the draft. Select Start a task when ready.', 'Confira a importação mais recente. Suas edições permanecem no rascunho. Inicie a tarefa quando estiver pronto.') }}
      </p>
    </div>
    <div class="versions">
      <div v-for="(item, index) in versions" :key="index" class="version">
        <h2>{{ index ? t('Current source', 'Origem atual') : t('Draft source', 'Origem do rascunho') }}</h2>
        <div v-if="changed" class="snapshot" tabindex="0" role="region"
          :aria-label="index ? t('Current import text', 'Texto da importação atual') : t('Original import text', 'Texto da importação original')">
          <strong>{{ item.title }}</strong>
          <p v-if="item.body">{{ item.body }}</p>
          <p v-if="item.recorded && draft.recorded !== current.recorded">{{ t('Recorded', 'Registro') }} · {{ when(item.recorded) }}</p>
          <p v-if="item.url && draft.url !== current.url">{{ item.url }}</p>
        </div>
        <span class="revision">{{ validSourceRevision(item.sourceRevision) ? item.sourceRevision : t('Unavailable', 'Indisponível') }}</span>
      </div>
    </div>
    <button v-if="review && ready" type="button" class="btn" :disabled="busy" @click="$emit('use-current')">
      {{ t('Use current revision', 'Usar revisão atual') }}
    </button>
  </section>
</template>

<style scoped>
.source { margin-top: 9px; font-size: .93rem; container-type: inline-size; }
.source-header, .source-header strong { display: flex; align-items: center; gap: 7px; }
.source-header { justify-content: space-between; flex-wrap: wrap; gap: 0 12px; }
.source-header strong { margin-block: 8px; }
.source-header svg { flex: none; }
.actions { gap: 5px 12px; }
.actions > * { min-height: 44px; }
#source-status p { margin: 6px 0 10px; }
.warning { background: var(--warning-soft); color: var(--warning); border-radius: 8px; padding: 10px 13px; }
.warning strong, .revision { display: block; }
.versions { display: grid; grid-auto-columns: minmax(0, 1fr); grid-auto-flow: column; gap: 9px; }
.version { padding: 14px 16px; background: var(--paper); border: 1px solid var(--line); border-radius: 8px; }
h2 { font-size: .94rem; }
.revision { margin-top: 5px; font-size: .86rem; color: var(--muted); overflow-wrap: anywhere; }
.snapshot { padding-block: 8px; margin-bottom: 8px; border-bottom: 1px solid var(--line); max-height: 12rem; overflow: auto; overflow-wrap: anywhere; white-space: pre-wrap; }
.snapshot p { margin-top: 5px; }
.source > .btn { margin-top: 10px; }
@container (max-width: 510px) {
  .versions { grid-auto-flow: row; }
  .actions > *, .source > .btn { min-height: 44px; }
  .actions { justify-content: space-between; width: 100%; }
}
</style>
