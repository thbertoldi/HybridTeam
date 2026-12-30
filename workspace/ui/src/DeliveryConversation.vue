<script setup>
import { computed, nextTick, onBeforeUnmount, onDeactivated, ref, watch } from 'vue'
import {
  ArrowLeft, ArrowUp, ArrowUpRight, BookOpenText, ChevronDown, ChevronRight, CircleAlert, ClipboardCheck, FlaskConical,
  FileCode2, FileText, Focus, Layers3, Paperclip, RefreshCw, ShieldCheck, TestTube2, Workflow, X,
} from 'lucide-vue-next'
import { api, catalogLink } from './shared.js'
import { t } from './locale.js'
import { runnerLabel, testState } from './followupState.js'
import mark from './mark.svg'

const props = defineProps({ task: Object, profile: Object, active: Boolean, criterion: String, allowCheck: Boolean })
const emit = defineEmits(['close', 'inspect', 'refresh', 'focus-criterion', 'check'])
const checks = turn => props.task.deliveryReview.followups?.items?.filter(item => item.turn === turn) || []
const completed = computed(() => props.task.deliveryReview.followups?.items
  ?.filter(item => item.state === 'completed').map(item => item.id).join() || '')
const panel = ref()
const thread = ref()
const prompt = ref()
const info = ref()
const question = ref('')
const focus = ref(props.criterion || '')
const loading = ref(false)
const sending = ref(false)
const error = ref('')
const reviewSources = ref(false)
const inspecting = ref(false)
const cited = ref(null)
const back = ref()
const heading = ref()
const waiting = ref()
const path = 'tasks/' + encodeURIComponent(props.task.metadata.name) + '/conversation'
const execution = props.task.status.executionId
const receipt = props.task.deliveryReview.digest
const code = !!props.task.status.run.codeChange
const criteria = props.task.deliveryReview.criteria
const sources = computed(() => new Map((info.value?.sources || []).map(s => [s.id, s])))
const focusSource = computed(() => info.value?.sources.find(s => s.kind === 'criterion' && s.criterion === focus.value))
const turns = computed(() => info.value?.turns || [])
const running = computed(() => turns.value.some(row => row.state === 'running'))
const busy = computed(() => loading.value || sending.value || running.value)
const canSend = computed(() => info.value && !busy.value && !error.value && question.value.trim() && props.active)
const prompts = computed(() => [
  t('What changed in practice?', 'O que mudou na prática?'),
  code ? t('What do the tests actually prove?', 'O que os testes comprovam?')
    : t('Which claims still need a source?', 'O que ainda precisa de uma fonte?'),
  t('What other approach could we consider?', 'Que alternativa valeria comparar?'),
])
const icons = { summary: BookOpenText, criterion: ClipboardCheck, patch: FileCode2, diagram: Workflow,
  document: FileText, limitation: CircleAlert, attachment: Paperclip, test: TestTube2, additional: FlaskConical }
const labels = computed(() => ({
  summary: t('Summary', 'Resumo'), criterion: t('Criterion', 'Critério'), patch: t('Code', 'Código'),
  diagram: t('Diagram', 'Diagrama'), document: t('Document', 'Documento'), test: t('Check', 'Verificação'),
  limitation: t('Limit', 'Ressalva'), attachment: t('Attachment', 'Anexo'),
}))
function label(source) {
  if (source.kind === 'additional')
    return [t('Additional test','Teste adicional'), source.criterion, source.title].join(' · ')
  if (source.kind === 'patch') {
    const basename = source.title.split('/').at(-1)
    const duplicate = info.value.sources.some(s => s.kind === 'patch' && s.id !== source.id &&
      s.title.split('/').at(-1) === basename)
    return duplicate ? source.title : basename
  }
  if (source.kind === 'attachment') {
    const attachments = info.value.sources.filter(s => s.kind === 'attachment' && s.criterion === source.criterion)
    return [labels.value.attachment + ' ' + (attachments.indexOf(source) + 1), source.criterion].filter(Boolean).join(' · ')
  }
  if (source.id === 'test-module') return t('Full test suite', 'Conjunto de testes')
  if (source.id === 'document-checks') return t('Document checks', 'Conferência do documento')
  const title = source.kind === 'document' && source.criterion ? t('Passage', 'Trecho') : labels.value[source.kind]
  return [title, source.criterion].filter(Boolean).join(' · ')
}
const linked = answer => answer.sources.map(id => sources.value.get(id)).filter(Boolean)
const number = n => n == null ? '—' : n.toLocaleString(t('en', 'pt-BR'))
const shared = computed(() => turns.value.filter(row => row.state === 'completed'))
const showInReview = source => !['criterion', 'limitation'].includes(source.kind)
  && !['test-module', 'document-checks'].includes(source.id)
let opener, timer, revision = 0

function showDetails(source, button) {
  opener = button
  inspecting.value = true
  cited.value = source
  nextTick(() => back.value?.focus({ preventScroll: true }))
}
function hideDetails() {
  inspecting.value = false
  cited.value = null
  nextTick(() => (opener?.isConnected ? opener : prompt.value)?.focus({ preventScroll: true }))
}
function inspect(source, event) {
  if (source.kind === 'additional') {
    const item = props.task.deliveryReview.followups?.items.find(row => 'check-' + row.id === source.id)
    if (item) emit('check', item)
    else showDetails(source, event.currentTarget)
    return
  }
  if (!showInReview(source)) showDetails(source, event.currentTarget)
  else emit('inspect', source)
}
function choose(text) {
  question.value = text
  edited()
  prompt.value?.focus()
}
function jumpToSources(event) {
  const target = event.currentTarget.closest('article').querySelector('.guide-notes')
  target.focus({ preventScroll: true })
  thread.value.scrollTop = target.offsetTop - 8
}
function refresh() {
  if (error.value === 'stale') emit('refresh')
  load()
}
function revealLast() {
  nextTick(() => {
    if (!thread.value) return
    const message = thread.value.lastElementChild
    if (message) thread.value.scrollTop = message.offsetTop - 8
  })
}
function pause() {
  clearTimeout(timer)
  revision++
  sending.value = false
  loading.value = false
}
onDeactivated(pause)
onBeforeUnmount(pause)
function ensureCurrent(data) {
  if (data.execution !== execution || data.receipt !== receipt || data.agent !== props.profile.agent ||
      data.model !== props.profile.model || data.effort !== props.profile.effort ||
      !data.preview || !Array.isArray(data.sources) || !Array.isArray(data.turns)) throw new Error()
}

async function load(send = false, poll = false) {
  if (!props.active || loading.value || sending.value || (send && !canSend.value)) return
  clearTimeout(timer)
  const id = ++revision
  error.value = ''
  if (send) {
    reviewSources.value = false
    waiting.value = { execution, receipt, preview: info.value.preview, confirm: true,
      ...(info.value.testsDigest ? { testsDigest: info.value.testsDigest } : {}),
      requestId: crypto.randomUUID(), criterion: focus.value, question: question.value.trim() }
    sending.value = true
    question.value = ''
    revealLast()
  } else if (!poll) loading.value = true
  try {
    const response = await api(path, send ? waiting.value : undefined)
    if (id !== revision) return
    ensureCurrent(response)
    if (waiting.value && !response.turns.some(row => row.requestId === waiting.value.requestId)) {
      question.value = waiting.value.question
      if (send) throw new Error()
      reviewSources.value = true
    }
    if (question.value && info.value && info.value.testsDigest !== response.testsDigest) reviewSources.value = true
    waiting.value = null
    info.value = response
    if (running.value) timer = setTimeout(() => load(false, true), 2600)
    if (!poll || !running.value) revealLast()
  } catch (failure) {
    if (id !== revision) return
    if (send && failure.status === 409) {
      // A competing update can invalidate consent. Only read back the transcript.
      sending.value = false
      emit('refresh')
      return load()
    } else if (send && (failure.status === 422 || failure.status === 413)) {
      question.value = waiting.value.question
      waiting.value = null
      error.value = failure.status === 413 ? 'large' : 'invalid'
    } else {
      info.value = null
      inspecting.value = false
      error.value = failure.status === 403 ? 'denied' : send || waiting.value ? 'uncertain' : 'stale'
    }
  } finally {
    if (id === revision) {
      sending.value = loading.value = false
      if (send && !error.value && !running.value) nextTick(() => {
        if (!inspecting.value && document.activeElement === document.body) prompt.value?.focus({ preventScroll: true })
      })
    }
  }
}
const message = computed(() => ({
  denied: t('This session no longer has access to the conversation.', 'Esta sessão perdeu o acesso à conversa.'),
  stale: t('Refresh the delivery to check its evidence and permissions.', 'Atualize a entrega para conferir as evidências e permissões.'),
  uncertain: t('Check the conversation before asking again. The call may have been billed.', 'Confira a conversa antes de perguntar de novo. A chamada pode ter sido cobrada.'),
  invalid: t('Check your question for private data or invalid characters.', 'Confira se a pergunta inclui dados privados ou caracteres inválidos.'),
  large: t('The request exceeded the server limit. Nothing was sent.', 'O pedido ultrapassou o limite do servidor. Nada foi enviado.'),
})[error.value])
function edited() {
  if (['invalid', 'large'].includes(error.value)) error.value = ''
}
watch(() => props.criterion, id => {
  if (focus.value && !question.value && !waiting.value) focus.value = id || ''
})
watch(completed, () => {
  if (props.active && info.value && !busy.value && !error.value) load()
})
watch(() => props.active, active => {
  if (!active) {
    pause()
    info.value = null
    inspecting.value = false
    cited.value = null
    return
  }
  load()
  nextTick(() => {
    heading.value?.focus({ preventScroll: true })
    panel.value?.scrollIntoView({ block: 'nearest' })
  })
}, { immediate: true })
</script>

<template>
  <aside class="delivery-chat" ref="panel" id="delivery-conversation" aria-labelledby="guide-heading"
    @keydown.esc.stop="inspecting ? hideDetails() : emit('close')">
    <header class="guide-heading">
      <button v-if="inspecting" ref="back" type="button" class="guide-icon"
        :aria-label="t('Back to conversation','Voltar à conversa')" @click="hideDetails"><ArrowLeft :size="21" /></button>
      <img v-else :src="mark" width="36" height="36" alt="" />
      <div>
        <h2 ref="heading" id="guide-heading" tabindex="-1">{{ inspecting ? t('Shared context','Contexto da conversa') : t('Delivery guide','Entenda a entrega') }}</h2>
        <button v-if="!inspecting && info" type="button" class="guide-details" @click="showDetails(null, $event.currentTarget)">
          <Layers3 :size="15" />{{ t('What is shared?', 'O que é enviado?') }}<ChevronRight :size="15" />
        </button>
      </div>
      <button type="button" class="guide-icon" :aria-label="t('Close conversation', 'Fechar conversa')" @click="emit('close')">
        <X :size="20" />
      </button>
    </header>

    <section v-if="inspecting && info" class="guide-inspection" tabindex="0">
      <template v-if="!cited">
        <a :href="catalogLink(info.agent)" target="_blank" rel="noopener noreferrer" class="guide-catalog"
          :aria-label="t('Agent in catalog (new tab)','Agente no catálogo (nova aba)')">{{ t('Agent in catalog','Agente no catálogo') }} <ArrowUpRight :size="16" /></a>
        <p>{{ t('Requested model', 'Modelo solicitado') }} · {{ info.model }} · {{ info.effort }}</p>
        <p>{{ t('Each question sends the sources below and the completed exchanges in this conversation. The focus guides the answer. It does not limit what is sent.',
          'Cada pergunta envia as fontes abaixo e as trocas concluídas nesta conversa. O foco orienta a resposta. Todas as fontes seguem com a pergunta.') }}</p>
        <p>{{ t('No image files, private review notes or second opinions. The agent cannot run tools or decide for you.',
          'Imagens, notas de avaliação e pareceres ficam de fora. O agente não pode executar ferramentas nem decidir por você.') }}</p>
      </template>
      <details v-for="s in (cited ? [cited] : info.sources)" :key="s.id" :open="Boolean(cited)">
        <summary>{{ label(s) }}</summary>
        <pre tabindex="0">{{ s.text }}</pre>
        <small class="source-meta">{{ s.title }} · {{ s.kind }} · {{ s.id }}</small>
      </details>
      <details v-if="!cited && turns.length">
        <summary>{{ t('Calls and token usage','Chamadas e consumo de tokens') }}</summary>
        <div v-for="(row,i) in turns" :key="row.requestId" class="guide-usage">
          <b>{{ i + 1 }} · {{ row.question }}</b>
          <small>{{ t('Input', 'Entrada') }} {{ number(row.usage?.inputTokens) }} · {{ t('Output','Saída') }} {{ number(row.usage?.outputTokens) }}</small>
          <small>{{ t('Cached input included','Cache incluído na entrada') }} {{ number(row.usage?.cachedInputTokens) }}</small>
        </div>
        <small>{{ t('A dash means usage was not reported.','O traço indica consumo não informado.') }}</small>
      </details>
    </section>
    <div v-show="!inspecting" class="guide-content">
      <div ref="thread" class="guide-thread" tabindex="0" role="log" aria-live="polite" aria-relevant="additions text"
        :aria-label="t('Conversation history','Histórico da conversa')">
        <div v-if="!turns.length && !waiting && info" class="guide-welcome">
          <h3>{{ t('What would you like to understand?', 'O que você quer entender?') }}</h3>
          <p>{{ t('Ask about a decision, explore another approach or check what the evidence shows.',
            'Tire uma dúvida, explore alternativas ou confira o que as evidências demonstram.') }}</p>
          <button v-for="text in (question ? [] : prompts)" :key="text" type="button" class="guide-suggestion" @click="choose(text)">
            {{ text }}<ArrowUpRight :size="17" />
          </button>
        </div>
        <article v-for="row in turns" :key="row.requestId" class="guide-turn">
          <div class="guide-question"><small v-if="row.criterion">{{ row.criterion }}</small>{{ row.question }}</div>
          <template v-if="row.state==='completed'">
            <button v-if="row.answer.limitation || row.answer.sources.length" class="guide-jump" type="button" @click="jumpToSources">
              <BookOpenText :size="16" />{{ row.answer.limitation ? t('Sources and limits','Fontes e ressalvas') : t('Sources','Fontes') }}
              <ChevronDown :size="16" />
            </button>
            <button v-if="allowCheck" type="button" class="guide-check" aria-haspopup="dialog"
              @click="emit('check', { turn: row.requestId, criterion: row.criterion || focus })">
              <FlaskConical :size="16"/>{{ t('Request a test','Pedir teste') }}
            </button>
            <p class="guide-response">{{ row.answer.text }}</p>
            <div class="guide-notes" tabindex="-1">
              <p v-if="row.answer.limitation" class="guide-caveat"><CircleAlert :size="16" />{{ row.answer.limitation }}</p>
              <div v-if="linked(row.answer).length" class="guide-refs">
                <small>{{ t('Sources','Fontes') }}</small>
                <button v-for="s in linked(row.answer)" :key="s.id" type="button" class="guide-ref" @click="inspect(s, $event)">
                  <component :is="icons[s.kind]" :size="16" /><span>{{ label(s) }}</span><ArrowUpRight :size="14" />
                </button>
              </div>
              <button v-for="item in checks(row.requestId)" :key="item.id" type="button" class="guide-check-link"
                :data-tone="testState(item).tone" aria-haspopup="dialog" @click="emit('check', item)">
                <FlaskConical :size="17"/><span>{{ item.title || t('Additional test','Teste adicional') }}
                  <small>{{ item.criterion }} · {{ runnerLabel(item.runner) }} · {{ testState(item).text }}</small>
                </span>
                <ArrowUpRight :size="15"/>
              </button>
            </div>
          </template>
          <p v-else-if="row.state==='failed'" class="guide-caveat"><CircleAlert :size="16" />{{ t(
            'No verified response was saved. A charge is possible. No automatic retry.',
            'Nenhuma resposta verificada foi salva. Pode ter havido cobrança. Não há reenvio automático.') }}</p>
        </article>
        <div v-if="waiting && sending" class="guide-question">{{ waiting.question }}</div>
        <div v-if="loading || running || sending" role="status" class="guide-wait">
          <span aria-hidden="true"></span>{{ sending || running ? t('Reading the evidence…','Conferindo as evidências…') : t('Checking the delivery…','Verificando a entrega…') }}
        </div>
      </div>
      <div v-if="error" class="guide-error">
        <p role="alert">{{ message }}</p>
        <button v-if="!info" type="button" @click="refresh" :disabled="busy">
          <RefreshCw :size="16"/>{{ error === 'stale' ? t('Refresh delivery', 'Atualizar entrega') : t('Check status', 'Conferir estado') }}
        </button>
      </div>
      <form v-if="info" class="guide-form" :aria-busy="busy" @submit.prevent="load(true)">
        <button v-if="reviewSources" class="guide-notice" type="button" @click="showDetails(null, $event.currentTarget)">
          <RefreshCw :size="16"/>{{ t('Draft saved. Review the current sources before sending.',
            'Rascunho preservado. Confira as fontes atuais antes de enviar.') }}
        </button>
        <div v-if="criteria.length" class="guide-target">
          <label class="guide-focus">
            <Focus :size="17" />
            <select v-model="focus" :disabled="busy" @change="emit('focus-criterion', $event.target.value)"
              :aria-label="t('Question focus','Foco da pergunta')">
              <option value="">{{ t('Whole delivery','Entrega completa') }}</option>
              <option v-for="criterion in criteria" :key="criterion.id" :value="criterion.id">{{ labels.criterion }} {{ criterion.id }}</option>
            </select><ChevronDown :size="16" />
          </label>
          <button v-if="focusSource" type="button" @click="showDetails(focusSource, $event.currentTarget)">
            {{ t('Read criterion', 'Ler critério') }}
          </button>
        </div>
        <div class="guide-compose">
          <textarea ref="prompt" rows="2" v-model="question" @input="edited" :disabled="busy"
            :aria-label="t('Your question','Sua pergunta')" :aria-invalid="Boolean(error)" aria-describedby="guide-cost"
            :placeholder="shared.length ? t('Ask a follow-up…','Continue a conversa…') : t('Ask about the delivery…','Pergunte sobre a entrega…')"
            @keydown.ctrl.enter.prevent="load(true)" @keydown.meta.enter.prevent="load(true)" />
          <button class="guide-send" type="submit" :aria-label="t('Send question','Enviar pergunta')" :disabled="!canSend">
            <ArrowUp :size="22" :stroke-width="2.4" />
          </button>
        </div>
        <small id="guide-cost"><ShieldCheck :size="16" />{{ info.testsDigest ? t(
          'Codex receives the sources, additional test results and chat history. Charges may apply.',
          'O Codex recebe as fontes, os resultados dos testes adicionais e a conversa. Pode haver cobrança.') : t('Each question sends sources and chat history to Codex. Charges may apply.',
          'O Codex recebe as fontes e a conversa a cada envio. Pode haver cobrança.') }}</small>
      </form>
    </div>
  </aside>
</template>

<style scoped src="./delivery-conversation.css"></style>
