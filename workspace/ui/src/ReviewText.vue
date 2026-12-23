<script setup>
import { computed } from 'vue'

// A small set of document conventions, always rendered through text interpolation.
const props = defineProps({ text: String, document: Boolean })
const blocks = computed(() => {
  const result = []
  const chunks = props.text.split('```')
  if (chunks.length % 2 === 0) return [{ kind: 'code', value: props.text }]
  for (const [index, chunk] of chunks.entries()) {
    if (!chunk.trim()) continue
    if (/^diff\r?\n/.test(chunk) || /^--- [^\n]+\n\+\+\+ /.test(chunk)) {
      result.push({ kind: 'diff', lines: chunk.replace(/^diff\r?\n/, '').split('\n') })
    } else if (index % 2 || !props.document) {
      result.push({ kind: 'code', value: index % 2 ? chunk.replace(/^[\w.+-]*\r?\n/, '') : chunk })
    } else {
      for (const line of chunk.trim().split(/\r?\n/)) {
        if (/^#{1,3} +\S/.test(line)) {
          result.push({ kind: 'heading', value: line.replace(/^#+ +/, '') })
        } else if (/^[-*] +\S/.test(line)) {
          if (result.at(-1)?.kind !== 'list') result.push({ kind: 'list', lines: [] })
          result.at(-1).lines.push(line.replace(/^[-*] +/, ''))
        } else if (result.at(-1)?.kind === 'text') {
          result.at(-1).value += '\n' + line
        } else if (line) result.push({ kind: 'text', value: line })
      }
    }
  }
  return result
})
</script>

<template>
  <div class="ev-document">
    <template v-for="(block, i) in blocks" :key="i">
      <h3 v-if="block.kind === 'heading'">{{ block.value }}</h3>
      <ul v-else-if="block.kind === 'list'"><li v-for="(line, j) in block.lines" :key="j">{{ line }}</li></ul>
      <pre v-else-if="block.kind === 'diff'" class="ev-diff" tabindex="0" role="region"
        aria-label="Proposed code changes"><span v-for="(line, j) in block.lines" :key="j"
        :class="{ added: line.startsWith('+'), removed: line.startsWith('-') }">{{ line }}{{ '\n' }}</span></pre>
      <pre v-else-if="block.kind === 'code'">{{ block.value }}</pre>
      <p v-else class="preserve">{{ block.value }}</p>
    </template>
  </div>
</template>

<style scoped>
.ev-document { margin-top: 8px }
.ev-document li { margin: 5px 0 }
.ev-diff span { display: block; padding: 0 6px }
.ev-diff:focus-visible { outline: 3px solid var(--accent); outline-offset: 3px }
.ev-diff .added { color: var(--success); background: var(--success-soft) }
.ev-diff .removed { color: var(--danger); background: var(--danger-soft) }
</style>
