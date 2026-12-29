<script setup>
import { computed, nextTick, onActivated, ref } from 'vue'
import { ArrowUpRight, BookOpen, Download, FileCode2, LockKeyhole, Plus } from 'lucide-vue-next'
import { api, catalogLink, label, taskLink, useAction, when } from './shared.js'
import { maxSkillBytes, utf8Bytes } from './skillText.js'
import MemorySuggestions from './MemorySuggestions.vue'
import SkillStarters from './SkillStarters.vue'

const props = defineProps({ persistent: Boolean, task: String, canSuggest: Boolean })
const skills = ref([])
const { act, busy, error } = useAction()
const message = ref('')
const states = { approve: 'Approved locally', draft: 'Pending review', dismiss: 'Dismissed', withdraw: 'Withdrawn' }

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
const saved = computed(() => draft.value._saved)
const counts = computed(() => drafts.value.filter(item => item._saved).length)
const source = computed(() => saved.value?.origin)
const changed = item => !item._saved || Object.entries(item._saved.document).some(([k,v]) => item[k] !== v)
const findRevision = (item, digest) => digest && (digest === item.digest ? item : item.history.find(r => r.digest === digest))
const publication = item => findRevision(item, item?.publishedDigest)
const published = computed(() => publication(saved.value))
const conflicts = ref(new Set())
const conflicting = computed(() => saved.value && conflicts.value.has(saved.value.item) && changed(draft.value))
const related = computed(() => {
  if (!source.value?.file || !source.value?.test || saved.value.state !== 'draft' || published.value) return
  return drafts.value.find(item => {
    const row = item._saved
    return row && row.item !== saved.value.item && item.kind === draft.value.kind && !row.blocked &&
      row.origin?.file === source.value.file && row.origin.test === source.value.test && publication(row)
  })
})
const fields = { title: 'Title', name: 'ID', version: 'Version', capability: 'Capability',
  applies: 'Applies to', body: 'Text', exception: 'Exception', source: 'Source' }
const differences = computed(() => published.value
  ? Object.keys(fields).filter(key => draft.value[key] !== published.value.document[key]) : [])
const pending = ref('')
const query = ref('')
const result = ref(null)
const lookupError = ref('')
let initialized = false

function tryRequest() {
  const text = query.value.trim()
  if (!text) return
  result.value = null
  lookupError.value = ''
  act(async () => {
    try {
      result.value = await api('memory/suggest', { text, explain: true })
    } catch (e) {
      lookupError.value = e.message
    }
  })
}

function load() {
  pending.value = ''
  result.value = null
  act(async () => {
    const items = await api('catalog')
    skills.value = items.filter(item => item.spec.category === 'Skill')
    if (!props.persistent) return
    const entries = await api('memory')
    const previous = draft.value
    for (const row of entries) {
      const existing = drafts.value.find(d => d._saved?.item === row.item)
      if (existing && changed(existing)) {
        if (row.digest !== existing._saved.digest) conflicts.value.add(row.item)
        existing._saved = row
        continue
      }
      conflicts.value.delete(row.item)
      if (existing) Object.assign(existing, row.document, { _saved: row })
      else drafts.value.splice(counts.value, 0, { ...row.document, _saved: row })
    }
    const match = props.task && drafts.value.findIndex(d => d._saved?.origin?.task === props.task)
    if (props.task && match >= 0 && previous._saved?.origin?.task !== props.task) select(match)
    else if (!initialized && entries.length) select(0)
    else index.value = drafts.value.indexOf(previous)
    initialized = true
  })
}
onActivated(load)

function store(action, restore) {
  const current = draft.value
  result.value = null
  const { _saved, ...document } = current
  const withdrawing = action === 'withdraw'
  const keepEdits = withdrawing && changed(current)
  const target = withdrawing ? published.value : _saved
  message.value = ''
  act(async () => {
    const updated = action === 'save'
      ? await api('memory/save', { document: restore?.document ?? document, previous: _saved?.digest,
        previousState: _saved?.state, restore: restore?.digest })
      : await api('memory/decision', { digest: target.digest, action })
    pending.value = ''
    if (keepEdits && updated.digest !== _saved.digest) conflicts.value.add(updated.item)
    if (!keepEdits) Object.assign(current, updated.document)
    current._saved = updated
    if (!_saved) {
      drafts.value.splice(drafts.value.indexOf(current), 1)
      drafts.value.unshift(current)
      index.value = 0
    }
    if (!keepEdits) preview.value = true
    message.value = action === 'save' ? 'Revision saved locally. Review it before reuse.' :
      withdrawing ? 'R' + target.revision + ' withdrawn. No earlier revision was activated.' : states[updated.state]
  })
}

function select(i) {
  index.value = i
  preview.value = Boolean(saved.value && !changed(draft.value))
  pending.value = message.value = error.value = ''
}
function discardEdits() {
  conflicts.value.delete(saved.value.item)
  Object.assign(draft.value, saved.value.document)
  select(index.value)
}
function add(kind) {
  drafts.value.push({ kind, title: '', name: '', version: '1.0.0', capability: '',
    applies: '', body: '', exception: '', source: '' })
  select(drafts.value.length - 1)
}
async function copyStarter({ document }) {
  const taken = name => skills.value.some(entry => entry.name === name) ||
    drafts.value.some(item => item.name === name && item.version === document.version)
  let name = document.name
  for (let i = 2; taken(name); i++) name = document.name + '-copy-' + i
  drafts.value.push({ ...document, name })
  select(drafts.value.length - 1)
  await nextTick()
  editorTitle.value.focus()
}
const editorTitle = ref(null)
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
    isSkill.value ? body : body.trim(), '', '## Limits', '', exception.trim(), '', '## Source', '', source.trim(), ''].join('\n')
})
const instructionBytes = computed(() => utf8Bytes(draft.value.body))
const oversizedExport = computed(() => isSkill.value && utf8Bytes(markdown.value) > maxSkillBytes)
const problem = computed(() => {
  const d = draft.value
  if (![d.name, d.title, d.version, d.applies, d.body, d.exception, d.source, ...(isSkill.value ? [d.capability] : [])]
    .every(value => value.trim())) return 'Complete all fields before previewing.'
  if (!/^[a-z0-9]+(-[a-z0-9]+)*$/.test(d.name) || d.name.length > 63) return 'Use a short lowercase ID with single hyphens between words.'
  if (skills.value.some(entry => entry.name === d.name)) return 'Give your variant a distinct ID from the profile skill.'
  if (drafts.value.some((item, i) => i !== index.value && (!d._saved || item._saved) &&
    item.name === d.name && item.version === d.version))
    return 'Another local draft has this ID and version.'
  if (!/^\d+\.\d+\.\d+$/.test(d.version)) return 'Use a version such as 1.0.0.'
  if (isSkill.value && (/[<>]/.test(d.applies) || !/^[a-z][a-z0-9.-]*$/.test(d.capability)))
    return 'Check the capability and remove angle brackets from the description.'
  if (isSkill.value && instructionBytes.value > maxSkillBytes)
    return 'Instructions exceed the 256 KiB inline limit. Your text is intact.'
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
    <p v-if="persistent">Review suggestions from completed work. Select an approved revision when planning a new task.</p>
    <p v-else>Decide which practices and facts are worth sharing. Start from a project example or write your own.</p>
  </header>
  <section class="panel" aria-label="Engineering skill templates">
    <SkillStarters :busy="busy" @copy="copyStarter" />
  </section>
  <div class="curation">
    <div class="library">
      <section class="panel">
        <div v-if="persistent" class="section-header">
          <h2>Project memory</h2>
          <button class="text-btn" :disabled="busy" @click="load">Refresh</button>
        </div>
        <h2 v-else>Local drafts</h2>
        <p v-if="persistent && !counts" class="meta">No saved revisions yet.</p>
        <p v-if="persistent && task && !busy && !drafts.some(d => d._saved?.origin?.task === task)" class="meta">No verified suggestions are available for this delivery.</p>
        <template v-for="(item, i) in drafts" :key="i">
          <h3 v-if="persistent && i === counts" class="examples">Examples &amp; unsaved drafts</h3>
          <button class="choice" :aria-pressed="index === i" :disabled="busy" @click="select(i)">
            <component :is="item.kind === 'Skill' ? FileCode2 : BookOpen" :size="18" aria-hidden="true" />
            <span><small>{{ item.kind }} · {{ item.version }}</small>{{ item.title || 'Untitled draft' }}
              <small v-if="item._saved">R{{ item._saved.revision }} · {{ changed(item) ? 'Unsaved changes' :
                (item._saved.state === 'approve' && item._saved.blocked ? 'Unavailable' : states[item._saved.state]) }}</small>
              <small v-if="item._saved && publication(item._saved) && publication(item._saved) !== item._saved">
                Published R{{ publication(item._saved).revision }} · {{ item._saved.blocked ? 'Unavailable' : 'Local use' }}
              </small>
            </span>
          </button>
        </template>
        <div class="actions">
          <button class="btn" :disabled="busy" @click="add('Skill')"><Plus :size="15" />Skill</button>
          <button class="btn" :disabled="busy" @click="add('Knowledge')"><Plus :size="15" />Knowledge</button>
        </div>
        <details v-if="canSuggest" class="trial">
          <summary>Try a request</summary>
          <form class="stack-form" @submit.prevent="tryRequest">
            <label>Example task
              <textarea v-model="query" required maxlength="1500" rows="3" :disabled="busy"
                placeholder="Report token usage by verdict" @input="result = null; lookupError = ''"></textarea>
            </label>
            <small>Search reviewed references by meaning and wording. No task is created.</small>
            <button class="btn" type="submit" :disabled="busy || !query.trim()">Find suggestions</button>
          </form>
          <p v-if="lookupError" role="alert" class="error">{{ lookupError }}</p>
          <template v-if="result">
            <p v-if="!result.suggestions.length" role="status">No matching approved revision. Drafts are excluded.</p>
            <MemorySuggestions :retrieval="result.retrieval" :matches="result.suggestions" :references="result.references" />
          </template>
        </details>
      </section>
      <section class="panel">
        <h2>Profile skills</h2>
        <div v-for="entry in skills" :key="entry.name" class="profile">
          <a :href="catalogLink(entry.name)" class="profile-link">{{ label(entry) }} · {{ entry.spec.version }}
            <ArrowUpRight :size="14" aria-hidden="true" /></a>
          <button v-if="entry.spec.settings?.instructions" :disabled="busy" type="button" class="text-btn" @click="adapt(entry)"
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
        <h2 ref="editorTitle" tabindex="-1">{{ isSkill ? 'Skill' : 'Knowledge' }} {{ saved && !changed(draft) && saved.state !== 'draft' ? 'revision' : 'draft' }}</h2>
        <span class="badge"><LockKeyhole :size="13" /> Local only</span>
      </div>
      <p v-if="error" class="error" role="alert">{{ error }}</p>
      <p v-if="message" role="status" class="notice">{{ message }}</p>
      <div v-if="conflicting" class="notice" role="alert">
        A newer revision was saved elsewhere. Download your edits from the preview before discarding them.
        <button class="btn" :disabled="busy" @click="discardEdits">Discard edits and load latest</button>
      </div>
      <div v-if="saved" class="receipt">
        <div class="publication">
          <template v-if="published">
            <strong>Published locally · R{{ published.revision }} · {{ saved.blocked ? 'Unavailable' : 'Available for selection' }}</strong>
            <p v-if="published.digest !== saved.digest">{{ published.document.title }} · {{ published.document.version }}</p>
            <details v-if="differences.length">
              <summary>Compare published R{{ published.revision }} with {{ changed(draft) ? 'your edits' : 'R' + saved.revision }}</summary>
              <div v-for="key in differences" :key="key" class="comparison">
                <strong>{{ fields[key] }}</strong>
                <p><b>Published</b> · {{ published.document[key] }}</p>
                <p><b>{{ changed(draft) ? 'Unsaved' : 'Latest' }}</b> · {{ draft[key] }}</p>
              </div>
            </details>
            <template v-if="pending === 'withdraw'">
              <p>Remove R{{ published.revision }} from selection and block pending runs that use it? Earlier revisions stay inactive. Sent requests cannot be recalled.</p>
              <div class="actions">
                <button class="btn primary" :disabled="busy" @click="store('withdraw')">Confirm withdrawal</button>
                <button class="btn" :disabled="busy" @click="pending = ''">Cancel</button>
              </div>
            </template>
            <button v-else class="btn" :disabled="busy" @click="pending = 'withdraw'">Withdraw revision</button>
          </template>
          <strong v-else>No revision published locally</strong>
        </div>
        <strong>Latest revision {{ saved.revision }} · {{ states[saved.state] }}</strong>
        <p>{{ saved.author }} · {{ when(saved.created) }}</p>
        <p v-if="saved.restoredFrom">Restored from R{{ findRevision(saved, saved.restoredFrom)?.revision }}</p>
        <template v-if="source">
          <a :href="taskLink(source.task)">Open source delivery <ArrowUpRight :size="14" /></a>
          <p>{{ source.agent }}<template v-if="source.test"> · {{ source.test }}</template></p>
          <p v-if="source.kind === 'document'">Document and execution receipt preserved. Check the content against the task.</p>
          <p v-else>Original assertion failed · Candidate passed</p>
          <details v-if="saved.state === 'draft' && !published">
            <summary>{{ related ? 'Compare an existing item from this check' : 'What should be kept?' }}</summary>
            <template v-if="related">
              <p>Same file and check · {{ publication(related._saved).document.title }}</p>
              <p>Applies to · {{ publication(related._saved).document.applies }}</p>
              <p>Exception · {{ publication(related._saved).document.exception }}</p>
              <button class="btn" :disabled="busy" @click="select(drafts.indexOf(related))">Open existing item</button>
            </template>
            <p>Edit an existing item if this changes its rule. Keep this proposal separately if its scope differs. Dismiss it to retain only the history.</p>
          </details>
        </template>
        <p v-if="saved.blocked" class="blocked">{{ saved.blocked }}. Unavailable for reuse.</p>
        <button v-if="['withdraw', 'dismiss'].includes(saved.state)" class="btn"
          :disabled="busy || !!pending || !!saved.blocked || changed(draft)" @click="store('save', saved)">
          Restore R{{ saved.revision }} as draft
        </button>
        <details>
          <summary>Provenance &amp; review history</summary>
          <p class="hash">Revision digest · {{ saved.digest }}</p>
          <dl v-if="source" class="hash">
            <template v-for="(v,k) in source" :key="k"><dt>{{ k }}</dt><dd>{{ typeof v === 'object' ? JSON.stringify(v) : v }}</dd></template>
          </dl>
          <p v-for="review in saved.reviews" :key="review.action">{{ states[review.action] }} · {{ review.actor }} · {{ when(review.created) }}</p>
          <details v-for="row in saved.history" :key="row.digest">
            <summary>Revision {{ row.revision }} · {{ states[row.state || 'draft'] }} · {{ row.author }}</summary>
            <p>{{ when(row.created) }} · {{ row.digest }}</p>
            <p v-if="row.restoredFrom">Restored from R{{ findRevision(saved, row.restoredFrom)?.revision }}</p>
            <p v-for="review in row.reviews" :key="review.action">{{ states[review.action] }} · {{ review.actor }} · {{ when(review.created) }}</p>
            <pre tabindex="0">{{ JSON.stringify(row.document, null, 2) }}</pre>
            <button class="btn" :disabled="busy || !!pending || !!saved.blocked || changed(draft)" @click="store('save', row)">
              Restore R{{ row.revision }} as draft
            </button>
          </details>
        </details>
      </div>
      <p v-if="persistent && (!saved || !preview)" class="meta">Save a private revision to keep edits after reload. Use shareable text only.</p>
      <p v-else-if="!persistent" class="meta">Edits stay in this tab until reload or sign-out. Download to keep them. Use shareable text only.</p>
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
          <textarea v-model="draft.body" required rows="7" :maxlength="isSkill ? undefined : 4096"></textarea>
        </label>
        <small v-if="isSkill">Instructions use {{ instructionBytes }} of {{ maxSkillBytes }} UTF-8 bytes. Model context limits apply separately.</small>
        <label>When would this be wrong?<textarea v-model="draft.exception" required rows="2" maxlength="512"></textarea></label>
        <label>Source and revision<textarea v-model="draft.source" required rows="2" maxlength="512"></textarea></label>
        <p v-if="problem" role="status" class="meta">{{ problem }}</p>
        <button type="submit" class="btn primary" :disabled="Boolean(problem)">Preview draft</button>
      </form>
      <div v-else class="preview">
        <pre tabindex="0" aria-label="Draft preview">{{ markdown }}</pre>
        <p v-if="isSkill">The catalog file is disabled and requires review. No skill is installed or added to a plan here.</p>
        <p v-else>Only a reviewed revision can be selected locally. Publishing to a shared project requires separate review.</p>
        <p v-if="oversizedExport" role="status">The complete SKILL.md with metadata exceeds 256 KiB. Download the Markdown to keep it. Inline catalog export is unavailable.</p>
        <div v-if="persistent && pending !== 'withdraw'" class="review">
          <template v-if="changed(draft)">
            <p v-if="published">Saving a draft keeps R{{ published.revision }} published until you approve a replacement or withdraw it.</p>
            <button class="btn primary" :disabled="busy || conflicting" @click="store('save')">{{ saved ? 'Save new revision' : 'Save private revision' }}</button>
          </template>
          <template v-else-if="pending">
            <p v-if="pending === 'approve'">Publish R{{ saved.revision }} locally<span v-if="published"> and replace R{{ published.revision }}</span>? Only this exact text can be sent as optional background when explicitly selected.</p>
            <p v-else>Keep R{{ saved.revision }} in history only?<span v-if="published"> R{{ published.revision }} stays published.</span></p>
            <div class="actions">
              <button class="btn primary" :disabled="busy" @click="store(pending)">Confirm {{ pending === 'approve' ? 'approval' : 'dismissal' }}</button>
              <button class="btn" :disabled="busy" @click="pending = ''">Cancel</button>
            </div>
          </template>
          <div v-else-if="saved.state === 'draft'" class="actions">
            <button class="btn primary" :disabled="busy || Boolean(saved.blocked)" @click="pending = 'approve'">Approve for local use</button>
            <button class="btn" :disabled="busy" @click="pending = 'dismiss'">Dismiss</button>
          </div>
        </div>
        <div class="actions">
          <button class="btn" :disabled="busy" @click="preview = false; pending = ''; message = ''">Edit draft</button>
          <a class="btn primary" :href="'data:text/markdown;charset=utf-8,' + encodeURIComponent(markdown)"
            :download="isSkill ? 'SKILL.md' : draft.name + '.md'"><Download :size="15" />
            {{ isSkill ? 'Download SKILL.md' : 'Download note' }}</a>
          <a v-if="isSkill && !oversizedExport" class="btn" :href="'data:application/json;charset=utf-8,' + encodeURIComponent(catalog)"
            :download="draft.name + '.json'"><Download :size="15" />Catalog draft</a>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.curation { display: grid; grid-template-columns: minmax(275px, 31%) minmax(0, 1fr); gap: 22px; align-items: start }
.library { display: grid; gap: 16px; min-width: 0 }
.trial { margin-top: 14px; line-height: 1.5; font-size: .92rem }
.trial > summary { cursor: pointer; color: var(--accent); font-weight: 650; padding: 9px 0 }
.trial form { gap: 10px; margin: 4px 0 12px }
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
.preview pre { white-space: pre-wrap; overflow: auto; font-size: .88rem; line-height: 1.6; max-height: 60vh }
.receipt { background: var(--subtle); padding: 15px 18px; border-radius: 11px; line-height: 1.55; font-size: .9rem; margin-block: 14px; overflow-wrap: anywhere }
.receipt p { margin: 4px 0 }
.receipt a, .receipt summary { color: var(--accent); font-weight: 650; display: inline-block; padding-block: 6px }
.receipt summary { display: list-item }
.receipt .blocked { font-weight: 650; color: var(--warning) }
.publication { border-bottom: 1px solid var(--line); margin-bottom: 12px; padding-bottom: 12px }
.publication > .btn { display: block; margin-top: 8px }
.comparison { padding-block: 6px; white-space: pre-wrap }
.hash { font: .81rem/1.5 monospace; overflow-wrap: anywhere }
.hash dd { margin: 0 0 5px; color: var(--muted) }
.review { margin: 12px 0; padding-bottom: 14px; border-bottom: 1px solid var(--line) }
.examples { margin: 20px 0 8px; font-size: .93rem; color: var(--muted) }
@media (max-width: 950px) {
  .curation { grid-template-columns: minmax(0,1fr); gap: 16px }
  .library { display: contents }
  .editor { grid-row: 2 }
  .profile-link, .profile .text-btn { min-height: 44px }
}
@media (max-width: 490px) {
  .identifiers { grid-template-columns: minmax(0,1fr) }
  .editor .section-header { align-items: flex-start; flex-direction: column; gap: 6px }
}
</style>
