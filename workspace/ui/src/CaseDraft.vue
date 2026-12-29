<script setup>
import { computed, ref } from 'vue'
import { Download } from 'lucide-vue-next'
import { api, useAction } from './shared.js'

const props = defineProps({ task: Object, managed: Boolean })
const { act, busy, error } = useAction()
const fields = ref({ name: '', version: '1.0.0', lesson: '', applicability: '', counterexample: '', optIn: false })
const draft = ref(null)
const json = computed(() => JSON.stringify(draft.value, null, 2))
function invalidate() {
  draft.value = null
  error.value = ''
}

function preview() {
  act(async () => {
    draft.value = null
    const { name, uid, resourceVersion } = props.task.metadata
    draft.value = await api('tasks/' + encodeURIComponent(name) + '/case-draft', {
      uid, revision: resourceVersion, ...fields.value,
    })
  })
}
</script>

<template>
  <section class="panel case-draft">
    <h2>Share a lesson</h2>
    <p>Prepare an unsigned Case with the agent and component versions used for this delivery.
      The task text, output and review comments stay out of the draft.</p>
    <details>
      <summary>Prepare a Case draft</summary>
      <form @submit.prevent="preview" @input="invalidate">
        <fieldset class="stack-form" :disabled="busy">
          <legend>Use only text safe to share with the project.</legend>
          <div class="names">
            <label>Case name<input v-model.trim="fields.name" type="text" required maxlength="63"
              pattern="[a-z0-9]([-a-z0-9]*[a-z0-9])?" placeholder="check-retry-counts" /></label>
            <label>Version<input v-model.trim="fields.version" required maxlength="64" /></label>
          </div>
          <label>Lesson<input v-model.trim="fields.lesson" required maxlength="240"
            placeholder="Test zero and Boolean values separately." /></label>
          <label>When does it apply?<input v-model.trim="fields.applicability" required maxlength="240"
            placeholder="When validating an integer count in Python." /></label>
          <label>When would this be wrong?<input v-model.trim="fields.counterexample" required maxlength="240"
            placeholder="A timeout may accept fractions." /></label>
          <details v-if="managed">
            <summary>When may this Case influence agent selection?</summary>
            <p>Without a matching rule this draft stays available for reading. Use two or more phrases
              with at least three distinct words. The first must occur in the outcome. The others can
              also occur in the context.</p>
            <label>Required phrases<input v-model.trim="fields.scopeRequiredTerms" maxlength="512"
              :required="!!fields.scopeExcludedTerms" placeholder="retry count, Python, validate" /></label>
            <label>Exclude if any phrase occurs<input v-model.trim="fields.scopeExcludedTerms" maxlength="512"
              :required="!!fields.scopeRequiredTerms" placeholder="timeout, fractional, interval" /></label>
            <p>Separate phrases with commas. Exclusions also apply to constraints, checks and supplied materials.</p>
          </details>
          <label class="inline"><input v-model="fields.optIn" type="checkbox" required />
            Use this accepted delivery for one draft.</label>
          <button class="btn" :disabled="busy || !fields.optIn">Preview Case</button>
        </fieldset>
      </form>
      <p v-if="error" role="alert" class="error">{{ error }}</p>
      <div v-if="draft" class="preview">
        <p role="status">Draft ready for review. Nothing has been added to the catalog.</p>
        <pre tabindex="0" aria-label="Unsigned Case JSON">{{ json }}</pre>
        <a class="btn" :download="draft.metadata.name + '.json'"
          :href="'data:application/json;charset=utf-8,' + encodeURIComponent(json)">
          <Download :size="15" />Download draft
        </a>
        <p>After submission to the project catalog, an authorized person must approve the exact revision before reuse.</p>
      </div>
    </details>
  </section>
</template>

<style scoped>
summary { padding-block: 12px; color: var(--accent); }
fieldset { border: 0; min-width: 0; margin: 0; padding: 12px 0 0; }
legend { color: var(--muted); padding: 0; }
.names { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 1fr); gap: 12px; }
.inline { align-items: baseline; }
.preview { margin-top: 18px; border-top: 1px solid var(--line); padding-top: 14px; }
.preview p { margin: 10px 0; }
.preview pre { padding: 14px; border-radius: 8px; background: var(--subtle); }
</style>
