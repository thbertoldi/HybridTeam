<script setup>
import { computed } from 'vue'
import { ArrowUpRight, ChevronDown, GitCommitHorizontal, ListTodo, Paperclip, RotateCw } from 'lucide-vue-next'
import { t } from './locale.js'
import { validSourceRevision, when } from './shared.js'

const props = defineProps({ branch: String, draft: Object, current: Object, busy: Boolean, review: Boolean, ready: Boolean })
defineEmits(['refresh', 'use-current'])
const changed = computed(() => props.current && props.current.sourceRevision !== props.draft.sourceRevision)
const connection = computed(() => props.draft.site === 'github' ? 'GitHub' : props.draft.connection_name)
const kind = computed(() => {
  if (props.draft.kind === 'commit') return 'Commit'
  if (props.draft.kind === 'issue') return 'Issue'
  if (props.draft.kind === 'pull request') return 'Pull request'
  if (props.draft.kind === 'merge request') return 'Merge request'
  return t('Source', 'Origem')
})
const versions = computed(() => changed.value ? [props.draft, props.current] : [props.draft])
</script>

<template>
  <section class="source" :aria-label="t('Imported source', 'Origem importada')">
    <div class="source-header">
      <div class="source-id">
        <span class="source-icon">
          <component :is="draft.kind === 'commit' ? GitCommitHorizontal : draft.kind === 'issue' ? ListTodo : Paperclip" :size="20" aria-hidden="true" />
        </span>
        <div>
          <strong>{{ kind }}<template v-if="draft.kind !== 'commit'"> {{ draft.source_key }}</template> · {{ connection }}</strong>
          <span v-if="draft.project">{{ draft.project }}<template v-if="branch"> · {{ branch }}</template></span>
        </div>
      </div>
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
    <p v-if="draft.kind==='commit' && !changed" class="commit-title" dir="auto">{{ draft.title }}</p>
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
    <div v-if="changed" class="versions">
      <div v-for="(item, index) in versions" :key="index" class="version">
        <h2>{{ index ? t('Current source', 'Origem atual') : t('Draft source', 'Origem do rascunho') }}</h2>
        <div class="snapshot" tabindex="0" role="region"
          :aria-label="index ? t('Current import text', 'Texto da importação atual') : t('Original import text', 'Texto da importação original')">
          <strong>{{ item.title }}</strong>
          <p v-if="item.body">{{ item.body }}</p>
          <p v-if="item.recorded && draft.recorded !== current.recorded">{{ t('Recorded', 'Registro') }} · {{ when(item.recorded) }}</p>
          <p v-if="item.url && draft.url !== current.url">{{ item.url }}</p>
        </div>
      </div>
    </div>
    <details class="source-details">
      <summary>
        <span>{{ changed ? t('Compare identifiers', 'Comparar identificadores') : t('Draft source','Origem do rascunho') }}</span>
        <ChevronDown :size="15" aria-hidden="true" />
      </summary>
      <div v-for="(item, index) in versions" :key="index" class="source-identity">
        <b v-if="changed">{{ index ? t('Current source','Origem atual') : t('Draft source','Origem do rascunho') }}</b>
        <span v-if="item.connection_name !== connection">{{ item.connection_name }}</span>
        <template v-if="item.kind === 'commit'">Commit <code>{{ item.source_key }}</code></template>
        {{ t('Imported revision','Revisão importada') }}
        <code class="revision">{{ validSourceRevision(item.sourceRevision) ? item.sourceRevision : t('Unavailable', 'Indisponível') }}</code>
      </div>
    </details>
    <button v-if="review && ready" type="button" class="btn" :disabled="busy" @click="$emit('use-current')">
      {{ t('Use current revision', 'Usar revisão atual') }}
    </button>
  </section>
</template>

<style scoped>
.source { margin: 13px 0; padding: 10px 14px 5px; border-radius: 14px; background: var(--paper); border: 1px solid var(--line); font-size: .92rem; container-type: inline-size; overflow-wrap: anywhere; }
.source-header, .source-id { display: flex; align-items: center; gap: 10px; }
.source-header { justify-content: space-between; flex-wrap: wrap; gap: 0 12px; }
.source-id > div { display: grid; gap: 2px; min-width: 0; }
.source-id > div span { color:var(--muted); font-size:.81rem; }
.source-icon { display:grid; place-items:center; flex:none; width:36px; height:36px; background:var(--accent-soft); color:var(--accent); border-radius:11px; }
.commit-title { margin:7px 0 10px; font-weight:600; line-height:1.38; max-height:7rem; overflow:auto; }
.source-details { border-top:1px solid var(--line); margin-top:6px; }
.source-details summary { list-style:none; display:flex; align-items:center; justify-content:space-between; min-height:38px; color:var(--muted); font-size:.84rem; cursor:pointer; }
.source-details summary::-webkit-details-marker { display:none; }
.source-details[open] summary svg { transform:rotate(180deg); }
.source-identity { display:grid; gap:4px; margin-bottom:10px; font-size:.84rem; }
.source-identity code { color:var(--muted); white-space:pre-wrap; overflow-wrap:anywhere; }
.actions { gap: 5px 12px; }
.actions > * { min-height: 44px; }
#source-status p { margin: 6px 0 10px; }
.warning { background: var(--warning-soft); color: var(--warning); border-radius: 8px; padding: 10px 13px; }
.warning strong { display: block; }
.versions { display: grid; grid-auto-columns: minmax(0, 1fr); grid-auto-flow: column; gap: 9px; }
.version { padding: 14px 16px; background: var(--paper); border: 1px solid var(--line); border-radius: 8px; }
h2 { font-size: .94rem; }
.snapshot { padding-block: 8px; margin-bottom: 8px; border-bottom: 1px solid var(--line); max-height: 12rem; overflow: auto; overflow-wrap: anywhere; white-space: pre-wrap; }
.snapshot p { margin-top: 5px; }
.source > .btn { margin-top: 10px; }
@container (max-width: 510px) {
  .versions { grid-auto-flow: row; }
  .actions > *, .source > .btn { min-height: 44px; }
  .actions { justify-content: space-between; width: 100%; }
}
</style>
