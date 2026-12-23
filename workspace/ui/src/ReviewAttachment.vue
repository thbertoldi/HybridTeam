<script setup>
import { ref } from 'vue'
import { api, useAction } from './shared.js'

const props = defineProps({ task: Object, criterion: String, suggested: String })
const emit = defineEmits(['cancel', 'refresh', 'saved'])
// Keep the execution the owner saw, even if the task poll returns while the files are selected.
const { uid, name } = props.task.metadata
const digest = props.task.deliveryReview.digest
const kind = ref(props.suggested)
const title = ref(''), note = ref(''), steps = ref(''), unit = ref('')
const before = ref(''), after = ref(''), expected = ref(''), observed = ref('')
const left = ref(null), right = ref(null)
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
function submit() {
  act(async () => {
    const revision = props.task.metadata.resourceVersion
    let content = { kind: kind.value }
    if (kind.value === 'screenshots') {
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
          <option value="flow">Flow diagram</option>
          <option value="measurement">Measurement</option>
          <option value="test">Test observation</option>
        </select>
      </label>
      <label>Title<input v-model.trim="title" required maxlength="120" /></label>
      <div v-show="kind === 'screenshots'">
        <p>Use matching viewports. PNG only, up to 1 MiB each.</p>
        <div class="ev-pair">
          <label>Before image<input ref="left" type="file" accept="image/png" :required="kind === 'screenshots'" /></label>
          <label>After image<input ref="right" type="file" accept="image/png" :required="kind === 'screenshots'" /></label>
        </div>
      </div>
      <label v-if="kind === 'flow'">Steps in order (2–10, one per line)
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
