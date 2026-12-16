<script setup>
import { computed } from 'vue'
import { ArrowUpRight, Paperclip, RotateCw } from 'lucide-vue-next'
import { validSourceRevision } from './shared.js'

const props = defineProps({ draft: Object, current: Object, busy: Boolean, review: Boolean, ready: Boolean })
defineEmits(['refresh', 'use-current'])
const changed = computed(() => props.current && props.current.sourceRevision !== props.draft.sourceRevision)
const versions = computed(() => changed.value ? [props.draft, props.current] : [props.draft])
</script>

<template>
  <section class="source" aria-label="Imported source">
    <div class="source-header">
      <strong><Paperclip :size="15" />{{ draft.connection_name }} · {{ draft.source_key }}</strong>
      <div class="actions">
        <a class="text-link" :href="'#/activity?item=' + encodeURIComponent(draft.id)"
          target="_blank" rel="noopener" aria-description="Opens the current import in a new tab">
          Review source <ArrowUpRight :size="14" />
        </a>
        <button type="button" class="text-btn" :disabled="busy" @click="$emit('refresh')"
          title="Read the latest import in Studio. Use Sync now in Connections to update it.">
          <RotateCw :size="14" />Refresh source
        </button>
      </div>
    </div>
    <div id="source-status" role="status">
      <p v-if="!current && busy">Checking the current import…</p>
      <p v-else-if="current?.sourceEnabled === false" class="warning">
        <strong>Source paused</strong>
        Refresh the source after the connection resumes. Your draft is unchanged.
      </p>
      <p v-else-if="!ready" class="warning">
        <strong>Source revision unavailable</strong>
        Refresh the source to verify its revision before starting this task.
      </p>
      <p v-else-if="review" class="warning">
        <strong>{{ changed ? 'Source changed' : 'Review the source revision' }}</strong>
        Review the latest import. Your edits will stay in the draft. Select Start a task when ready.
      </p>
    </div>
    <div class="versions">
      <div v-for="(item, index) in versions" :key="index" class="version">
        <h2>{{ index ? 'Current source' : 'Draft source' }}</h2>
        <div v-if="changed" class="snapshot" tabindex="0" role="region"
          :aria-label="index ? 'Current import text' : 'Original import text'">
          <strong>{{ item.title }}</strong>
          <p v-if="item.body">{{ item.body }}</p>
          <p v-if="item.recorded && draft.recorded !== current.recorded">Recorded {{ item.recorded }}</p>
          <p v-if="item.url && draft.url !== current.url">{{ item.url }}</p>
        </div>
        <code>{{ validSourceRevision(item.sourceRevision) ? item.sourceRevision : 'Unavailable' }}</code>
      </div>
    </div>
    <button v-if="review && ready" type="button" class="btn" :disabled="busy" @click="$emit('use-current')">
      Use current revision
    </button>
  </section>
</template>

<style scoped>
.source { margin-top: 9px; font-size: .86rem; container-type: inline-size; }
.source-header, .source-header strong { display: flex; align-items: center; gap: 7px; }
.source-header { justify-content: space-between; flex-wrap: wrap; gap: 0 12px; }
.source-header strong { margin-block: 8px; }
.source-header svg { flex: none; }
.actions { gap: 5px 12px; }
.actions > * { min-height: 40px; }
#source-status p { margin: 6px 0 10px; }
.warning { background: var(--warning-soft); color: var(--warning); border-radius: 8px; padding: 10px 13px; }
.warning strong, code { display: block; }
.versions { display: grid; grid-auto-columns: minmax(0, 1fr); grid-auto-flow: column; gap: 9px; }
.version { padding: 10px 12px; background: var(--paper); border: 1px solid var(--line); border-radius: 8px; }
h2 { font-size: .83rem; }
code { margin-top: 3px; font-size: .77rem; color: var(--muted); overflow-wrap: anywhere; }
.snapshot { padding-block: 8px; margin-bottom: 8px; border-bottom: 1px solid var(--line); max-height: 12rem; overflow: auto; overflow-wrap: anywhere; white-space: pre-wrap; }
.snapshot p { margin-top: 5px; }
.source > .btn { margin-top: 10px; }
@container (max-width: 510px) {
  .versions { grid-auto-flow: row; }
  .actions > *, .source > .btn { min-height: 44px; }
  .actions { justify-content: space-between; width: 100%; }
}
</style>
