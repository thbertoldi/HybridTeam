<script setup>
import { computed } from 'vue'
import { t } from './locale.js'
import ReviewFlow from './ReviewFlow.vue'

// A small set of document conventions, always rendered through text interpolation.
const props = defineProps({ text: String, document: Boolean })
const flowHeader = /^\s*flow(?:\s|$)/

// Mirror evidence.proposals for document illustrations. Count Unicode code points.
function flowSteps(chunk) {
  const [kind, ...body] = chunk.trim().split('\n')
  if (kind.trim() !== 'flow') return
  const steps = body.join('\n').split('->').map(step => step.trim())
  if (steps.length >= 2 && steps.length <= 10 &&
    steps.every(step => step && !step.includes('\n') && [...step].length <= 120)) return steps
}

// Test cases also use proposal slots. A standalone document has no authorized plan IDs.
function hasTestCases(chunk) {
  const [kind, ...lines] = chunk.trim().split(/\r?\n/)
  return kind.trim() === 'test-cases' && lines.length >= 1 && lines.length <= 24 && lines.every(line => {
    let start = 0, end = line.length
    while (line[start] === '|') start++
    while (line[end - 1] === '|') end--
    const cells = line.slice(start, end).split('|').map(cell => cell.trim())
    return cells.length === 3 && cells.every(cell => cell && [...cell].length <= 500)
  })
}

const blocks = computed(() => {
  const result = []
  const chunks = props.text.split('```')
  const hasFlow = props.document && chunks.some((chunk, index) => index % 2 && flowHeader.test(chunk))
  if (!hasFlow && chunks.length % 2 === 0) return [{ kind: 'code', value: props.text }]
  let remaining = hasFlow ? 48_000 : -1
  let proposals = 0
  for (const [index, chunk] of chunks.entries()) {
    if (index % 2 && index === chunks.length - 1) {
      result.push({ kind: 'code', value: '```' + chunk })
      break
    }
    if (remaining >= 0) remaining -= [...chunk].length + 3 // Include the following fence.
    if (!chunk.trim()) continue
    const inWindow = index % 2 && remaining >= 0 && proposals < 4
    if (inWindow && /^\s*test-cases\s/.test(chunk) && hasTestCases(chunk)) proposals++
    if (hasFlow && index % 2 && flowHeader.test(chunk)) {
      const value = '```' + chunk + '```'
      const steps = inWindow && flowSteps(chunk)
      if (steps) proposals++
      result.push(steps ? { kind: 'flow', steps, value } : { kind: 'code', value })
    } else if (/^diff\r?\n/.test(chunk) || /^--- [^\n]+\n\+\+\+ /.test(chunk)) {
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
      <ReviewFlow v-else-if="block.kind === 'flow'" :steps="block.steps" :source="block.value" />
      <pre v-else-if="block.kind === 'diff'" class="ev-diff" tabindex="0" role="region"
        :aria-label="t('Proposed code changes', 'Alterações propostas no código')"><span v-for="(line, j) in block.lines" :key="j"
        :class="{ added: line.startsWith('+'), removed: line.startsWith('-') }">{{ line }}{{ '\n' }}</span></pre>
      <pre v-else-if="block.kind === 'code'">{{ block.value }}</pre>
      <p v-else class="preserve">{{ block.value }}</p>
    </template>
  </div>
</template>

<style scoped>
.ev-document { margin-top: 8px }
.ev-document ul li { margin: 5px 0 }
.ev-diff span { display: block; padding: 0 6px }
.ev-diff:focus-visible { outline: 3px solid var(--accent); outline-offset: 3px }
.ev-diff .added { color: var(--success); background: var(--success-soft) }
.ev-diff .removed { color: var(--danger); background: var(--danger-soft) }
</style>
