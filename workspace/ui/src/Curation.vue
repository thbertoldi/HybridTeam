<script setup>
import { computed, onMounted, ref } from 'vue'
import { ArrowUpRight, BookOpen, Download, FileCode2, LockKeyhole, Plus } from 'lucide-vue-next'
import { api, catalogLink, label, useAction } from './shared.js'

const skills = ref([])
const { act, error } = useAction()
onMounted(() => act(async () => {
  skills.value = (await api('catalog')).filter(item => item.spec.category === 'Skill')
}))

// Examples from versioned project code. No conversation, task or provider memory enters a draft.
const revision = '09dcec7ca96e662cbe3f15434fa6ce0764d7b243'
const drafts = ref([
  {
    kind: 'Skill', name: 'reconcile-usage-reports', version: '1.0.0',
    title: 'Reconcile usage reports', capability: 'tests.design',
    applies: 'Design a regression check when a change to HybridTeam usage reporting affects the receipt API or Prometheus export.',
    body: 'Use the same retained executions for both views. Include a reported zero, a missing direction, cached input and a stale assessment.\n\nCompute expected input and output from the receipt rows independently. Compare the sums per direction with both the model and verdict groupings. A missing reading must produce no sample. Count cached input only once.\n\nCheck the original and candidate with the same test. Report which assertions ran, any disagreement and any untested assumption.',
    exception: 'For an invoice or provider pricing question, these views lack prices and do not establish the billed amount.',
    source: 'workspace/tests/test_usage.py and workspace/tests/test_verdict_tokens.py at ' + revision,
  },
  {
    kind: 'Knowledge', name: 'delivery-token-accounting', version: '1.0.0',
    title: 'How delivery tokens are counted',
    applies: 'HybridTeam project usage and Prometheus reports for retained executor receipts.',
    body: 'The model and verdict breakdowns describe the same tokens. Adding them together would double the reported consumption. Cached input is part of the input total.\n\nA zero is an observed count. A missing count remains unknown. A missing or stale owner evaluation puts tokens in the unreported group, even after a successful run.',
    exception: 'A needs-work verdict cannot tell us the cost of a later correction. Recheck this note if the receipt schema or verdict rules change.',
    source: 'docs/usage.md and workspace/hybridteam_workspace/metrics.py at ' + revision,
  },
])
const index = ref(0)
const draft = computed(() => drafts.value[index.value])
const isSkill = computed(() => draft.value.kind === 'Skill')
const preview = ref(false)

function select(i) {
  index.value = i
  preview.value = false
}
function add(kind) {
  drafts.value.push({ kind, title: '', name: '', version: '1.0.0', capability: '',
    applies: '', body: '', exception: '', source: '' })
  select(drafts.value.length - 1)
}
function adapt(entry) {
  const { spec } = entry
  let body = spec.settings.instructions
  // Only split the simple header used by the packaged evidence skill.
  const header = body.match(/^---\nname: ([a-z0-9-]+)\ndescription: ([^\n]+)\n---\n+/)
  let applies = ''
  if (header?.[1] === entry.name) {
    applies = header[2]
    body = body.slice(header[0].length).replace(/^# [^\n]+\n+/, '')
  }
  add('Skill')
  Object.assign(draft.value, {
    title: label(entry), name: entry.name + '-variant', applies, body,
    capability: spec.capabilities?.length === 1 ? spec.capabilities[0] : '',
    source: 'Local profile skill ' + entry.name + ' at version ' + spec.version,
  })
}

const markdown = computed(() => {
  const { name, title, version, applies, body, exception, source } = draft.value
  const head = isSkill.value
    ? ['---', 'name: ' + JSON.stringify(name), 'description: ' + JSON.stringify(applies.trim()),
      'metadata:', '  version: ' + JSON.stringify(version), '---', '']
    : []
  return [...head, '# ' + title.trim(), '',
    ...(isSkill.value ? [] : ['Project knowledge draft · ' + version, '', applies.trim(), '']),
    body.trim(), '', '## Limits', '', exception.trim(), '', '## Source', '', source.trim(), ''].join('\n')
})
const problem = computed(() => {
  const d = draft.value
  if (![d.name, d.title, d.version, d.applies, d.body, d.exception, d.source, ...(isSkill.value ? [d.capability] : [])]
    .every(value => value.trim())) return 'Complete all fields before previewing.'
  if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(d.name) || d.name.length > 63) return 'Use a short lowercase ID with single hyphens between words.'
  if (skills.value.some(entry => entry.name === d.name)) return 'Give your variant a distinct ID from the profile skill.'
  if (drafts.value.some((item, i) => i !== index.value && item.name === d.name && item.version === d.version))
    return 'Another local draft has this ID and version.'
  if (!/^\d+\.\d+\.\d+$/.test(d.version)) return 'Use a version such as 1.0.0.'
  if (isSkill.value && (/[<>]/.test(d.applies) || !/^[a-z][a-z0-9.-]*$/.test(d.capability)))
    return 'Check the capability and remove angle brackets from the description.'
  if (isSkill.value && markdown.value.length > 4096) return 'Shorten the skill to fit the 4,096 character catalog limit.'
  return ''
})
const catalog = computed(() => {
  const d = draft.value
  return JSON.stringify({
    apiVersion: 'hybridteam.local/v1alpha1', kind: 'CatalogEntry', metadata: { name: d.name },
    spec: { category: 'Skill', displayName: d.title.trim(), version: d.version, description: d.applies.trim(),
      enabled: false, reviewRequired: true, reference: 'hybridteam://catalog/' + d.name + '/' + d.version,
      capabilities: [d.capability], settings: { instructions: markdown.value }, components: [], componentVersions: {} },
  }, null, 2)
})
</script>

<template>
  <header class="page-title">
    <h1>Skills &amp; <em>knowledge</em></h1>
    <p>Decide which practices and facts are worth sharing. Start from a project example or write your own.</p>
  </header>
  <div class="curation">
    <div class="library">
      <section class="panel">
        <h2>Local drafts</h2>
        <button v-for="(item, i) in drafts" :key="i" class="choice" :aria-pressed="index === i" @click="select(i)">
          <component :is="item.kind === 'Skill' ? FileCode2 : BookOpen" :size="18" aria-hidden="true" />
          <span><small>{{ item.kind }} · {{ item.version }}</small>{{ item.title || 'Untitled draft' }}</span>
        </button>
        <div class="actions">
          <button class="btn" @click="add('Skill')"><Plus :size="15" />Skill</button>
          <button class="btn" @click="add('Knowledge')"><Plus :size="15" />Knowledge</button>
        </div>
      </section>
      <section class="panel">
        <h2>Profile skills</h2>
        <p v-if="error" role="alert">{{ error }}</p>
        <div v-for="entry in skills" :key="entry.name" class="profile">
          <a :href="catalogLink(entry.name)" class="profile-link">{{ label(entry) }} · {{ entry.spec.version }}
            <ArrowUpRight :size="14" aria-hidden="true" /></a>
          <button v-if="entry.spec.settings?.instructions" type="button" class="text-btn" @click="adapt(entry)"
            :aria-label="'Adapt a copy of ' + label(entry)">Adapt a copy</button>
        </div>
        <p class="meta">Copies leave the profile unchanged. A task’s Inputs show what reached its executor.</p>
      </section>
      <section class="panel">
        <h2>Cases</h2>
        <p>A Case records a specific experience. After accepting a delivery, its owner can prepare a Case draft on the task.</p>
        <a class="profile-link" href="#/studio">Review deliveries <ArrowUpRight :size="14" /></a>
      </section>
    </div>
    <section class="panel editor">
      <div class="section-header">
        <h2>{{ isSkill ? 'Skill' : 'Knowledge' }} draft</h2>
        <span class="badge"><LockKeyhole :size="13" /> Local only</span>
      </div>
      <p class="meta">Edits stay in this tab until reload or sign-out. Download to keep them. Use shareable text only.</p>
      <form v-if="!preview" :key="index" class="stack-form" @submit.prevent="preview = !problem">
        <label>Title<input v-model="draft.title" required maxlength="160" /></label>
        <div class="identifiers">
          <label>Draft ID<input v-model="draft.name" required maxlength="63" placeholder="short-name" /></label>
          <label>Version<input v-model="draft.version" required maxlength="32" /></label>
        </div>
        <label v-if="isSkill">Capability<input v-model="draft.capability" required maxlength="160" placeholder="tests.design" /></label>
        <label>{{ isSkill ? 'When should the agent use this skill?' : 'Where does this apply?' }}
          <textarea v-model="draft.applies" required rows="2" maxlength="512"></textarea>
        </label>
        <label>{{ isSkill ? 'Instructions for the agent' : 'What should the team know?' }}
          <textarea v-model="draft.body" required rows="7" maxlength="4096"></textarea>
        </label>
        <label>When would this be wrong?<textarea v-model="draft.exception" required rows="2" maxlength="512"></textarea></label>
        <label>Source and revision<textarea v-model="draft.source" required rows="2" maxlength="512"></textarea></label>
        <p v-if="problem" role="status" class="meta">{{ problem }}</p>
        <button type="submit" class="btn primary" :disabled="Boolean(problem)">Preview draft</button>
      </form>
      <div v-else class="preview">
        <pre tabindex="0" aria-label="Draft preview">{{ markdown }}</pre>
        <p v-if="isSkill">The catalog file is disabled and requires review. No skill is installed or added to a plan here.</p>
        <p v-else>Review the note and publish it to an authorized project source before connecting it to an agent.</p>
        <div class="actions">
          <button class="btn" @click="preview = false">Edit draft</button>
          <a class="btn primary" :href="'data:text/markdown;charset=utf-8,' + encodeURIComponent(markdown)"
            :download="isSkill ? 'SKILL.md' : draft.name + '.md'"><Download :size="15" />
            {{ isSkill ? 'Download SKILL.md' : 'Download note' }}</a>
          <a v-if="isSkill" class="btn" :href="'data:application/json;charset=utf-8,' + encodeURIComponent(catalog)"
            :download="draft.name + '.json'"><Download :size="15" />Catalog draft</a>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.curation { display: grid; grid-template-columns: minmax(275px, 31%) minmax(0, 1fr); gap: 22px; align-items: start }
.library { display: grid; gap: 16px; min-width: 0 }
.choice { color: var(--ink); width: 100%; display: flex; text-align: left; align-items: center; gap: 12px; background: transparent;
  border: 1px solid transparent; border-radius: 10px; padding: 12px; line-height: 1.4; font-weight: 650; font-size: .94rem }
.choice small { display: block; font-size: .78rem; font-weight: 500; color: var(--muted) }
.choice span { min-width: 0; overflow-wrap: anywhere }
.choice svg { flex-shrink: 0 }
.choice:hover { background: var(--subtle) }
.choice[aria-pressed="true"] { background: var(--accent-soft); color: var(--accent); border-color: var(--accent) }
.choice[aria-pressed="true"] small { color: var(--accent) }
.actions, .badge, .profile-link { display: flex; align-items: center; gap: 7px }
.actions { flex-wrap: wrap; margin-top: 14px }
.profile-link { font-weight: 650; font-size: .9rem; min-height: 40px; line-height: 1.35 }
.profile { margin-bottom: 12px }
.profile .text-btn { min-height: 36px }
.badge { color: var(--success); background: var(--success-soft); border-radius: 24px; padding: 5px 10px; font-size: .8rem; font-weight: 650 }
.editor .meta, .preview p { line-height: 1.5; margin-block: 10px }
.editor .stack-form, .identifiers { gap: 14px }
.identifiers { display: grid; grid-template-columns: minmax(0, 1fr) minmax(92px, 24%) }
.preview pre { white-space: pre-wrap; font-size: .88rem; line-height: 1.6; max-height: none }
@media (max-width: 950px) {
  .curation { grid-template-columns: minmax(0,1fr); gap: 16px }
  .library { display: contents }
  .library section:nth-child(n+2) { grid-row: 3 }
  .library section:last-child { grid-row: 4 }
  .profile-link, .profile .text-btn { min-height: 44px }
}
@media (max-width: 490px) {
  .identifiers { grid-template-columns: minmax(0,1fr) }
  .editor .section-header { align-items: flex-start; flex-direction: column; gap: 6px }
}
</style>
