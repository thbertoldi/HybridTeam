<script setup>
import { computed, onDeactivated, ref, watch } from 'vue'
import { MessageSquareText, X } from 'lucide-vue-next'
import { api, catalogLink, when } from './shared.js'
import { t } from './locale.js'

const props = defineProps({ task: Object, criterion: String })
const dialog = ref()
const info = ref()
const busy = ref(false)
const error = ref('')
const confirmed = ref(false)
const question = ref('')
const title = computed(() => t('Second opinion', 'Segunda opinião'))
const same = computed(() => info.value?.opinions.find(row => row.question === question.value.trim()))
const running = computed(() => info.value?.opinions.some(row => row.state === 'running'))
const data = computed(() => info.value?.input)
const count = n => n == null ? t('unreported', 'não informado') : n.toLocaleString(t('en', 'pt-BR'))
const outcome = passed => passed ? t('passed', 'passou') : t('failed', 'falhou')
let revision = 0

function close() {
  revision++
  dialog.value?.close()
  confirmed.value = false
  info.value = null
  busy.value = false
  question.value = ''
}
watch([() => props.criterion, () => props.task.status.executionId, () => props.task.deliveryReview.digest], close)
watch(question, () => { confirmed.value = false })
onDeactivated(close)

async function request(send = false) {
  if (busy.value || (send && (!confirmed.value || same.value || !info.value))) return
  const { criterion, task } = props
  const execution = task.status.executionId
  const receipt = task.deliveryReview.digest
  const path = 'tasks/' + encodeURIComponent(task.metadata.name) + '/opinion'
  const id = ++revision
  const body = send ? { execution, receipt, criterion, preview: info.value.preview,
    question: question.value.trim(), confirm: true } : undefined
  confirmed.value = false
  busy.value = true
  error.value = ''
  if (!dialog.value.open) dialog.value.showModal()
  try {
    const result = await api(path + (send ? '' : '?criterion=' + encodeURIComponent(criterion)), body)
    if (revision !== id) return
    if (result.execution !== execution || result.receipt !== receipt || result.input.criterion !== criterion ||
        (send && result.preview !== body.preview)) throw new Error()
    info.value = result
  } catch (e) {
    if (revision !== id) return
    info.value = null
    error.value = send && e.status === 413
      ? t('The complete request exceeds 3 MiB. Shorten the question. Nothing was sent.',
        'O pedido completo excede 3 MiB. Reduza a dúvida. Nada foi enviado.')
      : send && e.status === 422
      ? t('Check the question for sensitive data or control characters. Nothing was sent.',
        'Confira se há dados sensíveis ou caracteres de controle na dúvida. Nada foi enviado.')
      : send ? t('No verified response. The call may have been billed. Check its status before continuing.',
        'Sem resposta verificada. Pode ter havido cobrança. Consulte o estado antes de continuar.')
        : t('Could not verify this delivery and its permissions. Refresh the task to check the evidence.',
          'Não foi possível verificar a entrega e as permissões. Atualize a tarefa para conferir as evidências.')
  } finally {
    if (revision === id) busy.value = false
  }
}
</script>

<template>
  <button v-if="criterion && task.status.phase === 'Succeeded'" type="button" class="opinion-open"
    aria-haspopup="dialog" @click="request()">
    <MessageSquareText :size="17" aria-hidden="true" /> {{ title }} · {{ criterion }}
  </button>
  <Teleport to="body">
    <dialog ref="dialog" class="opinion" aria-labelledby="opinion-title" @cancel.prevent="close">
      <header>
        <h2 id="opinion-title">{{ title }} · {{ criterion }}</h2>
        <button type="button" class="icon" :aria-label="t('Close', 'Fechar')" @click="close"><X :size="20" /></button>
      </header>
      <div class="content">
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <p v-if="busy" role="status">{{ info
          ? t('Requesting one review. Closing this window will not cancel the call.',
              'Solicitando um parecer. Fechar esta janela mantém a chamada em andamento.')
          : t('Checking this delivery…', 'Conferindo esta entrega…') }}</p>
        <template v-if="info">
          <p class="criterion">{{ data.text }}</p>
          <p><a :href="catalogLink(info.agent)" @click="close">{{ t('Codex reviewer', 'Revisor Codex') }}</a>
            · {{ t('Requested model', 'Modelo solicitado') }} {{ info.model }} · {{ t('effort', 'esforço') }} {{ info.effort }}</p>
          <p>{{ t('A separate session uses the same model profile. You decide whether to accept. The reviewer cannot run tests or edit code.',
            'Uma sessão separada usa o mesmo perfil de modelo. Você decide o aceite. O revisor não pode executar testes nem editar código.') }}</p>
          <article v-for="row in info.opinions" :key="row.question">
            <h3>{{ row.question || t('General review', 'Análise geral') }}</h3>
            <small>{{ when(row.created) }}</small>
            <template v-if="row.answer">
              <p>{{ row.answer.observation }}</p>
              <pre>{{ row.answer.path }}{{ '\n' }}{{ row.answer.line }}</pre>
              <b>{{ t('Limit', 'Limite') }}</b>
              <p>{{ row.answer.limitation }}</p>
              <b>{{ t('Suggested test · not run', 'Teste sugerido · não executado') }}</b>
              <p>{{ row.answer.suggestedTest }}</p>
            </template>
            <p v-else-if="row.state === 'running'" role="status">{{ t('Review in progress.', 'Análise em andamento.') }}</p>
            <p v-else role="status">{{ t('No verified opinion was saved. Charges may apply. This request will not repeat.',
              'Nenhum parecer verificado foi salvo. Pode ter havido cobrança. Este pedido não será repetido.') }}</p>
            <small v-if="row.state !== 'running'">
              {{ t('Input tokens', 'Tokens de entrada') }} {{ count(row.usage?.inputTokens) }}
              <span v-if="row.usage?.cachedInputTokens != null">({{ t('includes', 'inclui') }} {{ count(row.usage.cachedInputTokens) }} {{ t('cached', 'em cache') }})</span>
              · {{ t('Output tokens', 'Tokens de saída') }} {{ count(row.usage?.outputTokens) }}
            </small>
          </article>
          <details>
            <summary>{{ t('Data for this criterion', 'Dados deste critério') }} · {{ Object.keys(data.files).length }}
              {{ t('file(s) + patch', 'arquivo(s) + patch') }}</summary>
            <p>{{ data.language }} · {{ data.criterion }} · {{ data.text }}</p>
            <p v-if="data.check">{{ data.check.module }} · Original {{ outcome(data.check.originalPassed) }}
              · {{ t('Candidate', 'Proposta') }} {{ outcome(data.check.candidatePassed) }}</p>
            <p v-else>{{ t('No linked test result.', 'Sem resultado de teste vinculado.') }}</p>
            <div class="source" tabindex="0" :aria-label="t('Original code and patch', 'Código original e patch')">
              <div v-for="(text, path) in data.files" :key="path"><b>{{ path }}</b><pre>{{ text }}</pre></div>
              <b>Patch</b><pre>{{ data.patch }}</pre>
            </div>
            <small>{{ t('Local receipt', 'Recibo local') }} · {{ info.receipt }}</small>
          </details>
          <label>{{ t('Question for the reviewer (optional)', 'Dúvida para o revisor (opcional)') }}
            <textarea v-model="question" :disabled="busy" rows="2" autocomplete="off"
              :placeholder="t('Which edge case is missing?', 'Que caso ficou de fora?')"></textarea>
          </label>
          <p v-if="same">{{ t('This request is recorded above. A different question requires a new confirmation.',
            'Este pedido está registrado acima. Uma nova dúvida requer outra confirmação.') }}</p>
          <template v-else>
            <p>{{ t('Each call sends the selected criterion, the original changed modules, the patch, the recorded test result, reply language and your question. Attachments, other conversations and raw logs stay out. Studio saves the prompt and opinion locally.',
              'Cada chamada envia o critério selecionado, os originais dos módulos alterados, o patch, o resultado de teste registrado, o idioma e sua dúvida. Anexos, outras conversas e logs brutos ficam de fora. O Studio guarda a consulta e o parecer localmente.') }}</p>
            <label class="consent">
              <input v-model="confirmed" :disabled="busy" type="checkbox" />
              {{ t('I authorize sharing this data with Codex for one additional call on the local account. Charges may apply.',
                'Autorizo compartilhar esses dados com o Codex em uma chamada adicional pela conta local. Pode haver cobrança.') }}
            </label>
            <button type="button" class="btn primary" :disabled="busy || !confirmed" @click="request(true)">
              {{ t('Ask for a second opinion', 'Pedir segunda opinião') }}
            </button>
          </template>
        </template>
        <button v-if="error || running" type="button" class="btn" :disabled="busy" @click="request()">
          {{ t('Check status', 'Consultar estado') }}
        </button>
      </div>
    </dialog>
  </Teleport>
</template>

<style scoped>
.review-desk button.opinion-open { color:var(--accent); font-size:.92rem; padding-inline:4px; min-height:42px; text-align:left }
.opinion { width:min(700px,95vw); max-height:92dvh; margin:auto; padding:0; border:1px solid var(--line); border-radius:var(--radius); color:var(--ink); background:var(--surface); font-size:.94rem; line-height:1.5; overflow-wrap:anywhere }
.opinion::backdrop { background:#10224252; backdrop-filter:blur(6px) }
.opinion header { position:sticky; top:0; background:var(--surface); border-bottom:1px solid var(--line); display:flex; align-items:center; justify-content:space-between; padding:10px 18px }
.opinion h2 { margin:0; font-size:1.12rem }
.opinion h3 { margin:0; font-size:1rem; white-space:pre-wrap }
.opinion header button { width:42px; height:42px; flex:none }
.content { display:grid; grid-template-columns:minmax(0,1fr); gap:12px; padding:clamp(16px,3vw,24px) }
.opinion p { margin:0 }
.opinion small { color:var(--muted); font-size:.84rem }
.opinion .criterion { font-weight:650 }
.opinion article { display:grid; grid-template-columns:minmax(0,1fr); gap:6px; padding:16px; background:var(--subtle); border-radius:12px }
.opinion a, .opinion summary { color:var(--accent); font-weight:630; cursor:pointer }
.opinion summary { padding-block:8px }
.opinion pre { white-space:pre-wrap; font-size:.85rem; margin:6px 0 10px }
.source { max-height:32dvh; overflow:auto; padding:12px; background:var(--subtle); margin-block:10px }
.opinion .consent { display:flex; align-items:flex-start; gap:10px; cursor:pointer }
.consent input { flex:0 0 18px; width:18px; height:18px; margin:3px 0 0; accent-color:var(--primary) }
</style>
