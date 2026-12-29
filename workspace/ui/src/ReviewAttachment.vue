<script setup>
import { computed, ref } from 'vue'
import { api, useAction } from './shared.js'
import { evidenceLink, evidenceLinks } from './evidenceLinks.js'

const props = defineProps({ task: Object, criterion: String, suggested: String })
const emit = defineEmits(['cancel', 'refresh', 'saved'])
// Keep the execution the owner saw, even if the task poll returns while the files are selected.
const { uid, name } = props.task.metadata
const digest = props.task.deliveryReview.digest
const kind = ref(props.suggested)
const title = ref(''), note = ref(''), steps = ref(''), unit = ref('')
const before = ref(''), after = ref(''), expected = ref(''), observed = ref('')
const left = ref(null), right = ref(null)
const link = computed(() => evidenceLink(kind.value))
const linkUrl = ref(''), linkInput = ref(null), linkTouched = ref(false)
const linkInvalid = computed(() => link.value && linkTouched.value && !link.value.accepts(linkUrl.value))
const lab = ref(null), scenario = ref('source-changed')
const { busy, error, act } = useAction()

function png(input) {
  const file = input.files[0]
  if (!file || file.type !== 'image/png' || file.size > 1024 * 1024)
    throw new Error('Choose two PNG images up to 1 MiB each.')
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result.split(',')[1])
    reader.onerror = () => reject(new Error('Could not read this capture.'))
    reader.readAsDataURL(file)
  })
}
async function readLab() {
  const file = lab.value.files[0]
  if (!file || file.size > 3 * 1024 * 1024) throw new Error('Select a lab JSON file up to 3 MiB.')
  let content
  try {
    content = JSON.parse(await file.text())
  } catch {
    throw new Error('Choose a complete lab result in JSON format.')
  }
  if (content?.kind !== 'lab' || content.target !== props.task.deliveryReview.labTarget ||
      content.criterion !== props.criterion || content.scenario !== scenario.value)
    throw new Error('Select the result for this delivery, criterion and scenario.')
  return content
}
function submit() {
  if (link.value) {
    linkTouched.value = true
    if (linkInvalid.value) {
      linkInput.value.focus()
      return
    }
  }
  act(async () => {
    const revision = props.task.metadata.resourceVersion
    let content = { kind: kind.value }
    if (kind.value === 'lab') {
      content = await readLab()
    } else if (link.value) {
      content.url = linkUrl.value
    } else if (kind.value === 'screenshots') {
      const images = await Promise.all([png(left.value), png(right.value)])
      Object.assign(content, { before: images[0], after: images[1] })
    } else if (kind.value === 'flow') {
      content.steps = steps.value.split('\n').map((s) => s.trim()).filter(Boolean)
    } else if (kind.value === 'measurement') {
      Object.assign(content, { before: before.value, after: after.value, unit: unit.value })
    } else {
      Object.assign(content, { expected: expected.value, observed: observed.value })
    }
    try {
      await api('tasks/' + encodeURIComponent(name) + '/evidence', {
        uid, revision, digest, criterion: props.criterion, title: title.value, note: note.value, content,
      })
      emit('saved')
    } catch (e) {
      if (e.status === 409) emit('refresh')
      throw e
    }
  })
}
</script>

<template>
  <form class="stack-form attachment-form" @submit.prevent="submit">
    <h3>Add supporting evidence · {{ criterion }}</h3>
    <p>Shared with project readers as your attachment. Remove sensitive data before attaching. Saved items stay with this execution.</p>
    <fieldset class="stack-form" :disabled="busy">
      <label>Evidence type
        <select v-model="kind">
          <option value="screenshots">Before and after screenshots</option>
          <optgroup label="External links">
            <option v-for="type in evidenceLinks" :key="type.kind" :value="type.kind">{{ type.label }}</option>
          </optgroup>
          <option value="flow">Flow diagram</option>
          <option value="measurement">Measurement</option>
          <option value="test">Source comparison or test observation</option>
          <option v-if="task.deliveryReview.labTarget" value="lab">Import local lab result</option>
        </select>
      </label>
      <label>Title<input v-model.trim="title" required maxlength="120" /></label>
      <template v-if="kind === 'lab'">
        <label>Studio lab scenario
          <select v-model="scenario">
            <option value="source-changed">Issue changed during editing</option>
            <option value="source-paused">Source paused during editing</option>
          </select>
        </label>
        <details>
          <summary>Collect this evidence locally</summary>
          <p>The lab runs the built Studio with a synthetic issue. From the HybridTeam checkout, run the command below for this feature.</p>
          <pre>node workspace/lab/evidence-lab.cjs feature {{ task.deliveryReview.labTarget }} {{ criterion }} {{ scenario }}</pre>
          <p>For multiple checks, start <code>node workspace/lab/evidence-lab.cjs persistent</code> once and enter one line per check. Close the input to shut it down.</p>
          <pre>{{ task.deliveryReview.labTarget }} {{ criterion }} {{ scenario }}</pre>
        </details>
        <label>Lab result JSON<input ref="lab" required type="file" accept=".json,application/json" /></label>
        <p>Check the file and conditions before sharing. This will be recorded as an owner import.</p>
      </template>
      <div v-show="kind === 'screenshots'">
        <p>Use matching viewports. PNG only, up to 1 MiB each.</p>
        <div class="ev-pair">
          <label>Before image<input ref="left" type="file" accept="image/png" :required="kind === 'screenshots'" /></label>
          <label>After image<input ref="right" type="file" accept="image/png" :required="kind === 'screenshots'" /></label>
        </div>
      </div>
      <div v-if="link">
        <label>{{ link.label }} URL
          <input ref="linkInput" v-model.trim="linkUrl" type="url" required :placeholder="link.example"
            autocomplete="off" spellcheck="false" :aria-invalid="linkInvalid"
            :aria-describedby="linkInvalid ? 'evidence-url-error evidence-url-hint' : 'evidence-url-hint'"
            @blur="linkTouched = true" @invalid="linkTouched = true" />
        </label>
        <div v-if="linkInvalid" id="evidence-url-error" class="error" role="alert">
          Enter a {{ link.label }} page URL like {{ link.example }}. Omit credentials, query parameters and fragments.
        </div>
        <small id="evidence-url-hint">HTTPS only, up to 300 characters. Studio shows an unverified link and never fetches the page.</small>
      </div>
      <label v-else-if="kind === 'flow'">Steps in order (2–10, one per line)
        <textarea v-model="steps" rows="4" maxlength="1210" required placeholder="Client&#10;API&#10;Worker"></textarea>
      </label>
      <template v-else-if="kind === 'measurement'">
        <div class="ev-pair">
          <label>Before<input v-model.number="before" type="number" step="any" min="0" required /></label>
          <label>After<input v-model.number="after" type="number" step="any" min="0" required /></label>
        </div>
        <label>Unit<input v-model.trim="unit" required maxlength="24" placeholder="ms" /></label>
      </template>
      <template v-else-if="kind === 'test'">
        <p>Describe what you checked and how. A source comparison and a test run can reveal different problems.</p>
        <label>Expected result<textarea v-model.trim="expected" required rows="2" maxlength="1000"></textarea></label>
        <label>Observed result<textarea v-model.trim="observed" required rows="2" maxlength="1000"></textarea></label>
      </template>
      <label>Source and conditions
        <textarea v-model.trim="note" required rows="2" maxlength="1000"
          placeholder="Where did this come from? Include revisions and test conditions."></textarea>
      </label>
    </fieldset>
    <p v-if="error" class="error" role="alert">{{ error }}</p>
    <div class="actions">
      <button class="btn primary" :disabled="busy || !title || !note">{{ busy ? 'Attaching…' : 'Attach evidence' }}</button>
      <button type="button" class="btn" :disabled="busy" @click="emit('cancel')">Cancel</button>
    </div>
  </form>
</template>
