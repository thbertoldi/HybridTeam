<script setup>
import { computed, onDeactivated, onMounted, ref } from 'vue'
import { ArrowRight, FilePenLine, Sparkles } from 'lucide-vue-next'
import { api, useAction } from './shared.js'
import { kindName } from './CurationDocuments.js'
import { pt, t } from './locale.js'

const props = defineProps({ task: Object, linked: Array })
const emit = defineEmits(['saved', 'open'])
const { act, busy, error } = useAction()
const result = ref(null)
const confirmed = ref(false)
const path = 'memory/learning/' + encodeURIComponent(props.task.metadata.name)
const draft = computed(() => result.value?.document)
const saved = computed(() => props.linked?.find(row =>
  [row.saved, ...row.saved.history].some(rev => rev.digest === result.value?.draftDigest)))
const labels = computed(() => ({
  file: t('Module', 'Módulo'), test: t('Regression test', 'Teste de regressão'), original: 'Original',
  candidate: t('Candidate', 'Proposta'), criterion: t('Scope criterion', 'Critério de escopo'),
  summary: t('Summary', 'Resumo'), artifactExcerpt: t('Document excerpt', 'Trecho do documento'),
  reviewCriteria: t('Review criteria', 'Critérios de revisão'), limits: t('Limits', 'Limites'),
}))
const receipt = () => ({ execution: props.task.status.executionId, receipt: props.task.deliveryReview.digest })
const count = value => value == null ? t('Unreported', 'Não informado') : value.toLocaleString(pt.value ? 'pt-BR' : 'en')
const title = computed(() => t('Learning proposal', 'Proposta de aprendizado'))
const effort = computed(() => ({
  low: t('low', 'baixo'), medium: t('medium', 'médio'), high: t('high', 'alto'), xhigh: t('very high', 'muito alto'),
})[result.value?.effort] || result.value?.effort)

function request(action) {
  act(async () => {
    let body
    if (action === 'learn') {
      if (!confirmed.value || result.value?.state !== 'ready') return
      body = { ...receipt(), confirm: true }
    } else if (action === 'save') {
      if (result.value?.state !== 'proposed' || !result.value?.proposalDigest) return
      body = { ...receipt(), proposalDigest: result.value.proposalDigest }
    }
    confirmed.value = false
    const next = await api(path + (action === 'save' ? '/draft' : ''), body)
    if (next.execution !== receipt().execution || next.receipt !== receipt().receipt) {
      throw new Error(t('The delivery changed. Reload the task to check its evidence.',
        'A entrega mudou. Recarregue a tarefa para conferir as evidências.'))
    }
    result.value = next
    if (action === 'save' && next.state === 'saved') emit('saved')
  })
}
onMounted(() => request('read'))
onDeactivated(() => { confirmed.value = false })
</script>

<template>
  <section class="cur-sheet learning" aria-labelledby="learning-title">
    <header>
      <h2 id="learning-title"><Sparkles :size="20" aria-hidden="true" /> {{ title }}</h2>
      <span v-if="result">{{ t('Requested model', 'Modelo solicitado') }} · {{ result.model }} ·
        {{ t(effort + ' effort', 'esforço ' + effort) }}</span>
    </header>
    <template v-if="error">
      <p class="error" role="alert">{{ error }}</p>
      <button class="btn" type="button" :disabled="busy" @click="request('read')">{{ t('Check status', 'Consultar estado') }}</button>
    </template>
    <template v-else-if="result">
      <p v-if="result.state === 'ready'">
        {{ t('Codex can suggest a skill, write a note or explain why there is not enough evidence.',
          'O Codex pode sugerir uma skill, redigir uma nota ou explicar por que faltam evidências.') }}
      </p>
      <p v-else-if="result.state === 'failed'" role="status">
        {{ t('No verified proposal was saved. The call may have been billed and will not repeat.',
          'Nenhuma proposta verificada foi salva. A chamada pode ter sido cobrada e não será repetida.') }}
      </p>
      <p v-else-if="result.state === 'running'" role="status">{{ t('Codex is checking this delivery.', 'O Codex está analisando esta entrega.') }}</p>
      <div v-else-if="result.state === 'abstained'" role="status">
        <strong>{{ t('Codex found no lesson to keep.', 'O Codex não encontrou aprendizado para guardar.') }}</strong>
        <p>{{ result.reason }}</p>
      </div>
      <article v-else-if="draft">
        <span>{{ kindName(draft.kind) }} · {{ t('Original proposal', 'Proposta original') }}</span>
        <h3>{{ draft.title }}</h3>
        <p>{{ result.reason }}</p>
        <p class="lesson">{{ draft.body }}</p>
        <dl class="bounds">
          <div><dt>{{ t('When to reuse', 'Quando reutilizar') }}</dt><dd>{{ draft.applies }}</dd></div>
          <div><dt>{{ t('Limits', 'Limites') }}</dt><dd>{{ draft.exception }}</dd></div>
        </dl>
        <details><summary>{{ t('Evidence', 'Evidências') }}</summary><p>{{ draft.source }}</p></details>
      </article>
      <p v-if="result.usage" class="usage">
        <strong>{{ t('Learning call', 'Chamada de aprendizado') }}</strong> · {{ t('Input tokens', 'Tokens de entrada') }} {{ count(result.usage.inputTokens) }}
        <span v-if="result.usage.cachedInputTokens != null"> ({{ t('includes', 'inclui') }} {{ count(result.usage.cachedInputTokens) }} {{ t('cached', 'em cache') }})</span>
        · {{ t('Output tokens', 'Tokens de saída') }} {{ count(result.usage.outputTokens) }}
      </p>
      <details v-if="result.input" :open="result.state === 'ready'">
        <summary>{{ result.state === 'ready' ? t('Project data to send', 'Dados do projeto a enviar') :
          t('Project data for this call', 'Dados usados nesta chamada') }}</summary>
        <dl class="inputs" tabindex="0" :aria-label="t('Project data', 'Dados do projeto')">
          <div v-for="(value, key) in result.input" :key="key">
            <dt>{{ labels[key] || key }}</dt>
            <dd>{{ Array.isArray(value) ? value.join('\n') : value }}</dd>
          </div>
        </dl>
      </details>
      <template v-if="result.state === 'ready'">
        <label class="consent">
          <input v-model="confirmed" :disabled="busy" type="checkbox" />
          {{ t('I can share this data with Codex for one additional call using the local account. Charges may apply.',
            'Posso compartilhar estes dados com o Codex em uma chamada adicional pela conta local. Pode haver cobrança.') }}
        </label>
        <button type="button" class="btn primary" :disabled="!confirmed || busy" :aria-busy="busy" @click="request('learn')">
          <Sparkles :size="16" aria-hidden="true" />{{ busy ? t('Asking Codex…', 'Consultando o Codex…') : t('Ask Codex for a proposal', 'Pedir proposta ao Codex') }}
        </button>
      </template>
      <button v-else-if="result.state === 'running'" class="btn" type="button" :disabled="busy" @click="request('read')">
        {{ t('Check status', 'Consultar estado') }}
      </button>
      <template v-else-if="result.state === 'proposed'">
        <p>{{ t('Saving creates a private draft. Reuse requires owner acceptance and a separate review in Curation.',
          'Salvar cria um rascunho privado. Para reutilizar, o responsável precisa aceitar a entrega e a curadoria precisa revisar o rascunho.') }}</p>
        <button type="button" class="btn primary" :disabled="busy" @click="request('save')">
          <FilePenLine :size="16" aria-hidden="true" />
          {{ busy ? t('Saving…', 'Salvando…') : draft.kind === 'Skill' ? t('Save skill draft', 'Salvar rascunho de skill') :
            t('Save knowledge draft', 'Salvar rascunho de nota') }}
        </button>
      </template>
      <div v-else-if="result.state === 'saved'" class="actions">
        <span role="status">{{ t('Saved as revision 1. Review the latest revision separately.',
          'Proposta salva como revisão 1. Revise a versão mais recente separadamente.') }}</span>
        <button v-if="saved" type="button" class="btn" @click="emit('open', saved)">
          {{ t('Open saved item', 'Abrir item salvo') }} <ArrowRight :size="15" aria-hidden="true" />
        </button>
      </div>
    </template>
    <p v-else role="status">{{ t('Checking the execution receipt…', 'Conferindo o comprovante de execução…') }}</p>
  </section>
</template>

<style scoped>
.learning { padding: clamp(16px, 2.7vw, 28px); overflow-wrap: anywhere; font-size: .94rem; line-height: 1.55 }
.learning header, .learning h2 { display: flex; align-items: center; gap: 9px }
.learning header { flex-wrap: wrap; justify-content: space-between; margin-bottom: 12px }
.learning h2 svg { color: var(--accent) }
.learning h3 { margin: 4px 0 8px; font-size: 1.1rem }
.learning p { margin-block: 6px 10px }
.learning dt, .learning header span, .learning article span { font-weight: 620; color: var(--muted); font-size: .86rem }
.learning dd { margin: 0; white-space: pre-wrap; min-width: 0 }
.learning summary { color: var(--accent); font-weight: 650; cursor: pointer; padding-block: 10px }
.inputs, .lesson { padding: 16px; border-radius: 12px; background: var(--subtle); margin: 4px 0 14px }
.inputs { max-height: 20rem; overflow: auto }
.inputs > div { display: grid; grid-template-columns: minmax(7rem, 18%) 1fr; gap: 8px }
.inputs > div + div { margin-top: 6px }
p.lesson { white-space: pre-wrap; margin-block: 14px }
.bounds { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 19rem), 1fr)); gap: 12px; margin: 14px 0 }
.learning .usage { color: var(--muted); font-size: .86rem; border-top: 1px solid var(--cur-line); margin-top: 15px; padding-top: 12px }
.learning .consent { display: flex; align-items: flex-start; gap: 10px; margin: 12px 0 17px; cursor: pointer }
.consent input { flex: 0 0 18px; height: 18px; margin: 3px 0 0; accent-color: var(--primary) }
@media (max-width: 560px) {
  .inputs > div { display: block }
}
</style>
