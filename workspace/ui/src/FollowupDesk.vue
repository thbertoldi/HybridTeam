<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  ArrowRight, ArrowUpRight, Check, CircleAlert, CircleCheck, CircleMinus, CodeXml, FileText, FlaskConical,
  LoaderCircle, MessageSquareText, Play, RefreshCw, ShieldCheck, X, XCircle,
} from 'lucide-vue-next'
import { api, catalogLink, when } from './shared.js'
import { t } from './locale.js'
import { inFlight, scores, testState } from './followupState.js'

const props = defineProps({ task:Object, target:Object, profile:Object })
const emit = defineEmits(['close','pending','refresh','draft','submitted'])
const dialog = ref()
const viewport = ref()
const heading = ref()
const preview = ref()
const record = ref()
const error = ref('')
const busy = ref('')
const goal = ref(props.target.goal || '')
const criterion = ref(props.target.criterion || props.task.deliveryReview.criteria[0]?.id)
const current = ref(props.target.id)
const url = 'tasks/' + encodeURIComponent(props.task.metadata.name) + '/followups'
const execution = props.task.status.executionId
const receipt = props.task.deliveryReview.digest
const selected = computed(() => props.task.deliveryReview.criteria.find(c => c.id === (record.value?.criterion || criterion.value)))
const context = computed(() => preview.value?.context)
const source = computed(() => record.value || context.value)
const proposal = computed(() => record.value?.proposal)
const observation = computed(() => record.value?.observation)
const original = computed(() => new Map(observation.value?.original?.map(item => [item.name,item.state])))
const active = computed(() => record.value && inFlight(record.value))
const canRun = computed(() => record.value?.state === 'proposed' && props.profile &&
  record.value.profile === props.profile.profile && record.value.agent === props.profile.agent)
const environment = computed(() => record.value?.environment || preview.value?.environment)
const design = computed(() => record.value || preview.value)
const isCode = computed(() => environment.value?.kind === 'code')
const result = computed(() => record.value && testState(record.value))
const states = computed(() => ({
  passed:[CircleCheck,t('Passed','Passou')], failed:[XCircle,t('Failed','Falhou')],
  error:[CircleAlert,t('Error','Erro')], skipped:[CircleMinus,t('Skipped','Ignorado')],
}))
const title = computed(() => observation.value ? t('Test result','Resultado do teste')
  : proposal.value ? t('Review the test','Revisar teste') : t('Request a test','Pedir teste'))
const count = value => value == null ? '—' : value.toLocaleString(t('en','pt-BR'))
let alive = true
let timer
let pendingId = props.target.pendingId

function reveal() {
  nextTick(() => {
    if (viewport.value) viewport.value.scrollTop = 0
    heading.value?.focus({preventScroll:true})
  })
}
function close() {
  if (!current.value) emit('draft',{criterion:criterion.value,goal:goal.value,pendingId})
  dialog.value?.close()
  emit('close')
}

async function request(mode='load') {
  if (busy.value || !alive) return
  const generate = mode === 'design', run = mode === 'run'
  if (generate && (!preview.value || !selected.value || !props.profile || record.value)) return
  if (run && !canRun.value) return
  clearTimeout(timer)
  let path = url
  let body
  const changing = generate || run
  if (generate) {
    pendingId = crypto.randomUUID()
    body = { execution, receipt, turn: props.target.turn, preview: preview.value.preview,
      criterion: criterion.value, goal: goal.value.trim(), requestId: pendingId, confirm:true }
  } else if (run) {
    path += '/' + encodeURIComponent(current.value) + '/run'
    body = { execution, receipt, proposalDigest: record.value.proposalDigest, confirm:true }
  } else if (current.value || pendingId) path += '/' + encodeURIComponent(current.value || pendingId)
  else path += '?turn=' + encodeURIComponent(props.target.turn)
  busy.value = mode
  error.value = ''
  if (changing) emit('pending',true)
  try {
    const data = await api(path, body)
    if (!alive) return
    if (data.execution !== execution || data.receipt !== receipt) throw new Error()
    const id = current.value || pendingId
    if (id) {
      const item = changing ? data.items?.find(row => row.id === id) : data.item
      if (!item || item.id !== id || item.turn !== props.target.turn ||
          (run && item.proposalDigest !== record.value.proposalDigest)) throw new Error()
      if (pendingId) emit('submitted')
      current.value = id
      pendingId = null
      record.value = item
      preview.value = null
      if (inFlight(item)) timer = setTimeout(() => request('poll'),2400)
      if (mode !== 'poll' || !inFlight(item)) {
        emit('refresh')
        reveal()
      }
    } else {
      if (data.turn !== props.target.turn || !data.preview || !data.context || !props.profile ||
          data.profile !== props.profile.profile || data.agent !== props.profile.agent) throw new Error()
      preview.value = data
      reveal()
    }
  } catch (err) {
    if (!alive) return
    if (generate && [413,422].includes(err.status)) {
      pendingId = null
      error.value = err.status === 413 ? 'size' : 'input'
    } else if (pendingId && !changing && err.status === 404) {
      pendingId = null
      error.value = 'missing'
    } else {
      preview.value = record.value = null
      error.value = err.status === 403 ? 'denied' : run ? 'local' : (generate || pendingId) ? 'uncertain' : 'changed'
      emit('refresh')
    }
  } finally {
    if (alive) {
      if (changing) emit('pending',false)
      busy.value = ''
    }
  }
}

onMounted(() => {
  dialog.value.showModal()
  request()
})
onBeforeUnmount(() => {
  alive = false
  clearTimeout(timer)
  dialog.value?.close()
  emit('pending',false)
})
const message = computed(() => ({
  denied:t('This session cannot access this request.', 'Esta sessão não tem acesso ao pedido.'),
  missing:t('No saved request was found. Recheck what will be shared before submitting.',
    'Não encontramos o pedido salvo. Confira de novo o que será enviado antes de prosseguir.'),
  local:t('Check the saved result before continuing. The local runner does not call the model.',
    'Confira o estado da execução antes de continuar. O teste local não aciona o modelo.'),
  uncertain:t('Check the saved request before continuing. A model call may have been billed. Nothing will be repeated automatically.',
    'Confira o pedido salvo antes de continuar. Uma chamada ao modelo pode ter sido cobrada. Não haverá repetição automática.'),
  changed:t('The test or its evidence could not be verified. Refresh the delivery.',
    'Não foi possível verificar o teste ou as evidências. Atualize a entrega.'),
  input:t('Check the criterion and remove sensitive data from the goal.', 'Confira o critério e remova dados sensíveis do objetivo.'),
  size:t('This request exceeds the server limit. Shorten the goal.', 'O pedido excede o limite do servidor. Reduza o objetivo.'),
})[error.value])
</script>

<template>
  <Teleport to="body">
    <dialog ref="dialog" class="test-desk" aria-labelledby="additional-title" @cancel.prevent="close">
      <header>
        <div class="test-stamp"><FlaskConical :size="23"/></div>
        <h2 id="additional-title" ref="heading" tabindex="-1">{{ title }}</h2>
        <button type="button" class="icon" :aria-label="t('Close test', 'Fechar teste')" @click="close"><X :size="20"/></button>
      </header>
      <div ref="viewport" class="test-body" tabindex="0">
        <div v-if="error" class="test-warning">
          <p role="alert">{{ message }}</p>
          <button v-if="!preview && error!=='denied'" class="btn" :disabled="!!busy" @click="request()">
            <RefreshCw :size="16"/>{{ error==='missing' ? t('Refresh preview','Atualizar prévia') : t('Check status','Conferir estado') }}
          </button>
        </div>
        <div v-if="busy && busy!=='poll' || active" class="test-wait" role="status">
          <LoaderCircle :size="23"/>
          {{ busy==='design' || record?.state==='planning' ? t('Designing the test…','Preparando o teste…') :
             busy==='run' || record?.state==='running' ? t('Running in isolation…','Executando em ambiente isolado…') :
             t('Verifying the evidence…','Conferindo as evidências…') }}
        </div>
        <template v-if="source">
          <template v-if="record">
            <p class="test-kicker" :data-tone="result.tone">{{ record.criterion }} · {{ result.text }} · {{ when(record.finished || record.created) }}</p>
            <h3 v-if="proposal">{{ proposal.title }}</h3>
            <p v-if="record.reason">{{ record.reason }}</p>
            <p class="test-warning" v-if="record.state==='failed'">{{ proposal ?
              t('The isolated run returned no verifiable observation. This does not establish a test failure.',
                'A execução isolada ficou sem resultado verificável. Isso não comprova uma falha na entrega.') :
              t('No verified proposal was saved. The model call may have been billed.',
                'Nenhuma proposta verificável foi salva. A chamada pode ter sido cobrada.') }}</p>
            <div v-if="observation" class="test-scores">
              <section v-for="score in scores(observation)" :key="score.key" :data-tone="score.tone">
                <b>{{ score.label }}</b>
                <span><strong>{{ score.count }}</strong> {{ t('passed',score.passed===1 ? 'passou' : 'passaram') }}</span>
                <span v-if="score.failed">{{ t('Failures','Falhas') }} · {{ score.failed }}</span>
                <span v-if="score.unknown">{{ t('Inconclusive','Inconclusivos') }} · {{ score.unknown }}</span>
              </section>
            </div>
            <div v-if="proposal && !observation" class="test-expect">
              <b>{{ t('Test criterion','Critério do teste') }} · {{ record.criterion }}</b>
              <p>{{ selected?.text }}</p>
              <template v-if="record.goal">
                <b>{{ t('Requested scenario', 'Cenário solicitado') }}</b>
                <p>{{ record.goal }}</p>
              </template>
            </div>
            <div v-if="proposal" class="test-expect"><b>{{ t('Expected behavior','Comportamento esperado') }}</b><p>{{ proposal.expected }}</p></div>
            <p v-if="proposal" class="test-limit"><CircleAlert :size="18"/>{{ proposal.limitation }}</p>
            <details v-if="observation" class="test-breakdown">
              <summary><FlaskConical :size="18"/>{{ t('Scenario results','Resultados por cenário') }} · {{ observation.candidate.length }}</summary>
              <div class="test-table" tabindex="0" :aria-label="t('Scenario results','Resultados por cenário')">
                <table>
                  <thead><tr><th>{{ t('Scenario','Cenário') }}</th><th v-if="observation.original">{{ t('Original','Original') }}</th><th>{{ t('Delivery','Entrega') }}</th></tr></thead>
                  <tbody>
                    <tr v-for="item in observation.candidate" :key="item.name">
                      <th scope="row"><code>{{ item.name }}</code></th>
                      <td v-for="(state,index) in (observation.original ? [original.get(item.name),item.state] : [item.state])" :key="index">
                        <span :data-state="state"><component :is="states[state][0]" :size="16"/>{{ states[state][1] }}</span>
                      </td>
                    </tr>
                  </tbody>
                </table>
              </div>
              <p class="test-caption">{{ isCode ?
              t('Each version was checked separately. Errors and skipped scenarios do not establish success.',
                'Cada versão foi verificada separadamente. Erros e cenários ignorados deixam a comparação incompleta.') :
              t('This test examined the delivered text. External facts still need independent sources.',
                'O teste examinou o texto entregue. Os fatos externos ainda precisam de fontes independentes.') }}</p>
            </details>
            <details v-if="proposal" class="test-code">
              <summary><CodeXml :size="18"/>{{ t('Test code', 'Código do teste') }} · Python</summary>
              <pre tabindex="0">{{ proposal.test }}</pre>
            </details>
          </template>
          <div class="test-origin">
            <b><MessageSquareText :size="18"/>{{ t('Original question','Pergunta de origem') }} {{ design.originalCriterion || '' }}</b>
            <p class="test-question" tabindex="0">{{ source.question }}</p>
          </div>
          <details>
            <summary>{{ t('Guide’s response','Resposta do guia') }}</summary>
            <p>{{ source.answer.text }}</p>
            <p v-if="source.answer.limitation" class="test-caption">{{ source.answer.limitation }}</p>
            <p v-if="record?.goal && (observation || !proposal)">{{ t('Requested check', 'Objetivo solicitado') }} · {{ record.goal }}</p>
          </details>
          <template v-if="preview">
            <label class="test-field">{{ t('What should this test check?', 'O que o teste deve verificar?') }}
              <select v-model="criterion" :disabled="!!busy" :aria-label="t('Test criterion','Critério do teste')">
                <option v-for="c in task.deliveryReview.criteria" :key="c.id" :value="c.id">{{ t('Criterion','Critério') }} {{ c.id }}</option>
              </select>
            </label>
            <p class="test-criterion" tabindex="0">{{ selected?.text }}</p>
            <label class="test-field">{{ t('Specific scenario (optional)','Cenário específico (opcional)') }}
              <textarea v-model="goal" rows="3" :disabled="!!busy"
                :placeholder="t('Describe a situation and what should happen.','Descreva uma situação e o resultado esperado.')"
                @input="error=''" />
            </label>
            <details>
              <summary><FileText :size="18"/>{{ t('What goes to the specialist?', 'O que será enviado ao especialista?') }}</summary>
              <p>{{ t('The question and answer above, the selected criterion, your scenario, the listed file names and these texts. Other exchanges and private review notes stay out.',
                'A pergunta e a resposta acima, o critério, o cenário, os nomes dos arquivos e os textos abaixo. As demais trocas e as notas privadas ficam de fora.') }}</p>
              <details v-for="src in context.sources" :key="src.id"><summary>{{ src.title }}</summary><pre tabindex="0">{{ src.text }}</pre></details>
              <details v-for="(text,file) in context.originals" :key="file"><summary>{{ t('Original','Original') }} · {{ file }}</summary><pre tabindex="0">{{ text }}</pre></details>
              <p>{{ t('File names', 'Nomes dos arquivos') }} · {{ context.files.join(', ') }}</p>
              <p v-if="context.localOnly.length">{{ t('Contents kept local', 'Conteúdo mantido localmente') }} · {{ context.localOnly.join(', ') }}</p>
            </details>
          </template>
          <details class="test-runner">
            <summary><ShieldCheck :size="18"/>{{ t('Agent, environment and usage', 'Agente, ambiente e consumo') }}</summary>
            <a v-if="profile?.profile===design.profile" :href="catalogLink(design.agent)" target="_blank" rel="noopener noreferrer">
              {{ t('Test designer in catalog','Especialista no catálogo') }} <ArrowUpRight :size="16"/>
            </a>
            <p>{{ design.agent }} · {{ t('Requested model', 'Modelo solicitado') }} · {{ design.model }} · {{ design.effort }}</p>
            <p>{{ environment.runner }} · {{ environment.files.join(', ') }}</p>
            <template v-if="record">
              <p>{{ t('Input tokens','Tokens de entrada') }} {{ count(record.usage?.inputTokens) }} ·
                {{ t('Output','Saída') }} {{ count(record.usage?.outputTokens) }} ·
                {{ t('Cached input included','Cache incluído na entrada') }} {{ count(record.usage?.cachedInputTokens) }}</p>
              <p>{{ t('A dash means usage was not reported.', 'O traço indica consumo não informado.') }}</p>
              <p>{{ t('Requested','Solicitado') }} · {{ when(record.created) }}</p>
              <p v-if="record.started">{{ t('Run authorized','Execução autorizada') }} · {{ when(record.started) }}</p>
              <p v-if="record.proposalDigest">{{ t('Proposal digest','Identificador da proposta') }} · {{ record.proposalDigest }}</p>
            </template>
          </details>
        </template>
      </div>
      <footer v-if="preview || canRun">
        <template v-if="preview">
          <p>{{ isCode ? t('One billable Codex call shares this exchange, all listed sources and the original changed files. Running requires separate approval.',
            'Uma chamada ao Codex envia esta troca, todas as fontes e os originais dos arquivos alterados. Pode haver cobrança. A execução exige autorização separada.') :
            t('One Codex call shares this exchange, the document and all listed sources. Charges may apply. Authorize execution separately.',
              'Uma chamada ao Codex envia esta troca, o documento e todas as fontes. Pode haver cobrança. A execução exige autorização separada.') }}</p>
          <button type="button" class="btn primary" @click="request('design')" :disabled="!!busy || !profile || !selected">
            {{ t('Generate proposal','Gerar proposta') }}<ArrowRight :size="18"/>
          </button>
        </template>
        <template v-else>
          <p>{{ isCode ? t('Runs on both versions locally without network access or another model call.',
            'Roda nas duas versões em isolamento, sem rede ou nova chamada ao modelo.') :
            t('Checks the document locally without network access or another model call.',
              'Verifica o documento em isolamento, sem rede ou nova chamada ao modelo.') }}</p>
          <button type="button" class="btn primary" @click="request('run')" :disabled="!!busy">
            <Play :size="18"/>{{ t('Authorize and run', 'Autorizar e executar') }}
          </button>
        </template>
      </footer>
      <footer v-else-if="record && !active">
        <p>{{ record.state==='proposed' ? t('This test can only be viewed in the current session.', 'Nesta sessão, o teste está disponível apenas para consulta.') :
          t('The original delivery and your decision remain separate.', 'A entrega original foi preservada. A decisão continua com você.') }}</p>
        <button class="btn" type="button" @click="close"><Check :size="18"/>{{ t('Back to review','Voltar à revisão') }}</button>
      </footer>
    </dialog>
  </Teleport>
</template>
<style scoped src="./followup-desk.css"></style>
