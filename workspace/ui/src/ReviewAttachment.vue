<script setup>
import { computed, ref, watch } from 'vue'
import { api, useAction } from './shared.js'
import { evidenceLink, evidenceLinks, linkLabel } from './evidenceLinks.js'
import { t } from './locale.js'

const props = defineProps({ task: Object, criterion: String, suggested: String, pilot: Boolean, disabled: Boolean })
const emit = defineEmits(['cancel', 'refresh', 'saved', 'busy'])
// Keep the execution the owner saw, even if the task poll returns while the files are selected.
const { uid, name } = props.task.metadata
const digest = props.task.deliveryReview.digest
const criterion = props.criterion
const allowLab = computed(() => !props.pilot && props.task.deliveryReview.labTarget)
const kind = ref(props.suggested === 'lab' && !allowLab.value ? 'test' : props.suggested)
const stale = computed(() => props.task.deliveryReview.digest !== digest || props.criterion !== criterion)
const title = ref(''), note = ref(''), steps = ref(''), unit = ref('')
const before = ref(''), after = ref(''), expected = ref(''), observed = ref('')
const left = ref(null), right = ref(null)
const link = computed(() => evidenceLink(kind.value))
const linkUrl = ref(''), linkInput = ref(null), linkTouched = ref(false)
const linkInvalid = computed(() => link.value && linkTouched.value && !link.value.accepts(linkUrl.value))
const lab = ref(null), scenario = ref('source-changed')
const { busy, error, act } = useAction()
watch(busy, value => emit('busy', value))

function png(input) {
  const file = input.files[0]
  if (!file || file.type !== 'image/png' || file.size > 1024 * 1024)
    throw new Error(t('Choose two PNG images up to 1 MiB each.', 'Escolha duas imagens PNG de até 1 MiB cada.'))
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result.split(',')[1])
    reader.onerror = () => reject(new Error(t('Could not read this capture.', 'Não foi possível ler esta captura.')))
    reader.readAsDataURL(file)
  })
}
async function readLab() {
  const file = lab.value.files[0]
  if (!file || file.size > 3 * 1024 * 1024) throw new Error(t('Select a lab JSON file up to 3 MiB.', 'Selecione um JSON de laboratório de até 3 MiB.'))
  let content
  try {
    content = JSON.parse(await file.text())
  } catch {
    throw new Error(t('Choose a complete lab result in JSON format.', 'Escolha um resultado de laboratório completo em JSON.'))
  }
  if (content?.kind !== 'lab' || content.target !== props.task.deliveryReview.labTarget ||
      content.criterion !== props.criterion || content.scenario !== scenario.value)
    throw new Error(t('Select the result for this delivery, criterion and scenario.', 'Selecione o resultado desta entrega, critério e cenário.'))
  return content
}
function submit() {
  if (props.disabled || stale.value || (kind.value === 'lab' && !allowLab.value)) return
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
      if (content.steps.length < 2 || content.steps.length > 10 || content.steps.some(s => s.length > 120))
        throw new Error(t('Enter 2–10 steps of up to 120 characters each.', 'Informe de 2 a 10 passos de até 120 caracteres cada.'))
    } else if (kind.value === 'measurement') {
      Object.assign(content, { before: before.value, after: after.value, unit: unit.value })
    } else {
      Object.assign(content, { expected: expected.value, observed: observed.value })
    }
    try {
      await api('tasks/' + encodeURIComponent(name) + '/evidence', {
        uid, revision, digest, criterion, title: title.value, note: note.value, content,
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
    <h3 v-if="!pilot">{{ t('Add supporting evidence', 'Anexar evidência') }} · {{ criterion }}</h3>
    <p>{{ t('Shared with project readers as your attachment. Remove sensitive data before attaching. Saved items stay with this execution.', 'Quem tem acesso ao projeto verá seu anexo. Remova dados sensíveis antes de anexar. O registro fica vinculado a esta execução.') }}</p>
    <fieldset class="stack-form" :disabled="busy || disabled">
      <label>{{ t('Evidence type', 'Tipo de evidência') }}
        <select v-model="kind">
          <option value="screenshots">{{ t('Before and after screenshots', 'Capturas de tela antes e depois') }}</option>
          <optgroup :label="t('External links', 'Links externos')">
            <option v-for="type in evidenceLinks" :key="type.kind" :value="type.kind">{{ linkLabel(type.kind) }}</option>
          </optgroup>
          <option value="flow">{{ t('Flow diagram', 'Diagrama de fluxo') }}</option>
          <option value="measurement">{{ t('Measurement', 'Medição') }}</option>
          <option value="test">{{ t('Source comparison or test observation', 'Comparação ou observação de teste') }}</option>
          <option v-if="allowLab" value="lab">{{ t('Import local lab result', 'Importar resultado de laboratório local') }}</option>
        </select>
      </label>
      <label>{{ t('Title', 'Título') }}<input v-model.trim="title" required maxlength="120" /></label>
      <template v-if="allowLab && kind === 'lab'">
        <label>{{ t('Studio lab scenario', 'Cenário de laboratório do Studio') }}
          <select v-model="scenario">
            <option value="source-changed">{{ t('Issue changed during editing', 'Issue alterada durante a edição') }}</option>
            <option value="source-paused">{{ t('Source paused during editing', 'Origem pausada durante a edição') }}</option>
          </select>
        </label>
        <details>
          <summary>{{ t('Collect this evidence locally', 'Coletar esta evidência localmente') }}</summary>
          <p>{{ t('The lab runs the built Studio with a synthetic issue. From the HybridTeam checkout, run the command below for this feature.', 'O laboratório executa o Studio com uma issue simulada. Rode o comando abaixo no diretório do HybridTeam para este recurso.') }}</p>
          <pre>node workspace/lab/evidence-lab.cjs feature {{ task.deliveryReview.labTarget }} {{ criterion }} {{ scenario }}</pre>
          <p>{{ t('For multiple checks, start', 'Para várias verificações, inicie') }} <code>node workspace/lab/evidence-lab.cjs persistent</code> {{ t('once and enter one line per check. Close the input to shut it down.', 'uma vez e insira uma linha por verificação. Feche a entrada para encerrar.') }}</p>
          <pre>{{ task.deliveryReview.labTarget }} {{ criterion }} {{ scenario }}</pre>
        </details>
        <label>{{ t('Lab result JSON', 'Resultado do laboratório em JSON') }}<input ref="lab" required type="file" accept=".json,application/json" /></label>
        <p>{{ t('Check the file and conditions before sharing. This will be recorded as an owner import.', 'Confira o arquivo e as condições antes de compartilhar. A importação ficará em nome do responsável pela tarefa.') }}</p>
      </template>
      <div v-show="kind === 'screenshots'">
        <p>{{ t('Use matching viewports. PNG only, up to 1 MiB each.', 'Use a mesma área de visualização. Somente arquivos PNG de até 1 MiB cada.') }}</p>
        <div class="ev-pair">
          <label>{{ t('Before image', 'Imagem anterior') }}<input ref="left" type="file" accept="image/png" :required="kind === 'screenshots'" /></label>
          <label>{{ t('After image', 'Imagem posterior') }}<input ref="right" type="file" accept="image/png" :required="kind === 'screenshots'" /></label>
        </div>
      </div>
      <div v-if="link">
        <label>{{ t(link.label + ' URL', 'URL · ' + linkLabel(kind)) }}
          <input ref="linkInput" v-model.trim="linkUrl" type="url" required :placeholder="link.example"
            autocomplete="off" spellcheck="false" :aria-invalid="linkInvalid"
            :aria-describedby="linkInvalid ? 'evidence-url-error evidence-url-hint' : 'evidence-url-hint'"
            @blur="linkTouched = true" @invalid="linkTouched = true" />
        </label>
        <div v-if="linkInvalid" id="evidence-url-error" class="error" role="alert">
          {{ t('Enter a ' + link.label + ' page URL like ' + link.example + '. Omit credentials, query parameters and fragments.',
            'Insira a URL de ' + linkLabel(kind) + ' como ' + link.example + '. Remova credenciais, parâmetros e fragmentos.') }}
        </div>
        <small id="evidence-url-hint">{{ t('HTTPS only, up to 300 characters. Studio shows an unverified link and never fetches the page.', 'Somente HTTPS, até 300 caracteres. O Studio exibe o link sem verificar nem acessar a página.') }}</small>
      </div>
      <label v-else-if="kind === 'flow'">{{ t('Steps in order (2–10, one per line)', 'Passos em ordem (2 a 10, um por linha)') }}
        <textarea v-model="steps" rows="4" maxlength="1210" required :placeholder="t('Client\nAPI\nWorker', 'Cliente\nAPI\nProcessamento')"></textarea>
      </label>
      <template v-else-if="kind === 'measurement'">
        <div class="ev-pair">
          <label>{{ t('Before', 'Antes') }}<input v-model.number="before" type="number" step="any" min="0" max="1000000000000000" required /></label>
          <label>{{ t('After', 'Depois') }}<input v-model.number="after" type="number" step="any" min="0" max="1000000000000000" required /></label>
        </div>
        <label>{{ t('Unit', 'Unidade') }}<input v-model.trim="unit" required maxlength="24" placeholder="ms" /></label>
      </template>
      <template v-else-if="kind === 'test'">
        <p>{{ t('Describe what you checked and how. A source comparison and a test run can reveal different problems.', 'Descreva o que conferiu e como. Comparar fontes e executar testes pode revelar problemas diferentes.') }}</p>
        <label>{{ t('Expected result', 'Resultado esperado') }}<textarea v-model.trim="expected" required rows="2" maxlength="1000"></textarea></label>
        <label>{{ t('Observed result', 'Resultado observado') }}<textarea v-model.trim="observed" required rows="2" maxlength="1000"></textarea></label>
      </template>
      <label>{{ t('Source and conditions', 'Origem e condições') }}
        <textarea v-model.trim="note" required rows="2" maxlength="1000"
          :placeholder="t('Where did this come from? Include revisions and test conditions.', 'Indique a fonte, a revisão e as condições do teste.')"></textarea>
      </label>
    </fieldset>
    <p v-if="stale" class="error" role="alert">{{ t('The evidence changed. Close and review the updated delivery before attaching again.',
      'As evidências mudaram. Feche e confira a entrega atualizada antes de anexar novamente.') }}</p>
    <p v-else-if="disabled && !busy" class="error" role="alert">{{ t('Attaching is unavailable for this delivery.', 'Não é possível anexar evidências a esta entrega no momento.') }}</p>
    <p v-else-if="error" class="error" role="alert">{{ error }}</p>
    <div class="actions">
      <button class="btn primary" :disabled="busy || disabled || stale || !title || !note">{{ busy ? t('Attaching…', 'Anexando…') : t('Attach evidence', 'Anexar evidência') }}</button>
      <button type="button" class="btn" :disabled="busy" @click="emit('cancel')">{{ t('Cancel', 'Cancelar') }}</button>
    </div>
  </form>
</template>

<style scoped>
.attachment-form input[type=file]::file-selector-button {
  background:var(--accent-soft); color:var(--accent); font:inherit; font-weight:650;
  border:0; border-radius:6px; padding:5px 9px; margin-right:8px; cursor:pointer
}
.attachment-form .error { color:var(--danger) }
.attachment-form select { min-width:0; width:100%; text-overflow:ellipsis }
</style>
