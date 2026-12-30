<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import {
  ArrowLeft, ArrowRight, ArrowUpRight, Check, CircleAlert, CircleCheck, CircleMinus, CodeXml, FileText, FlaskConical,
  LoaderCircle, MessageSquareText, Play, RefreshCw, Server, ShieldCheck, X, XCircle,
} from 'lucide-vue-next'
import { api, catalogLink, validSourceRevision, when } from './shared.js'
import { t } from './locale.js'
import { inFlight, runnerLabel, scores, testState } from './followupState.js'

const props = defineProps({ task:Object, target:Object, profile:Object })
const emit = defineEmits(['close','pending','refresh','draft','submitted'])
const dialog = ref()
const viewport = ref()
const heading = ref()
const preview = ref()
const recheck = ref()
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
const observation = computed(() => recheck.value ? null : record.value?.observation)
const original = computed(() => new Map(observation.value?.original?.map(item => [item.name,item.state])))
const active = computed(() => record.value && inFlight(record.value))
const design = computed(() => record.value || preview.value)
const environment = computed(() => recheck.value?.environment || design.value?.environment)
const cluster = computed(() => environment.value?.kubernetes)
const jobs = computed(() => observation.value?.kubernetes?.jobs || [])
const attempts = computed(() => !recheck.value && record.value?.state === 'failed'
  ? Object.values(record.value.dispatches || {}) : [])
const diagnosis = computed(() => {
  if (!cluster.value || recheck.value || record.value?.state !== 'failed') return
  switch (record.value.failure) {
    case 'isolation': return t('Studio could not verify the network policy for this namespace.',
      'O Studio não conseguiu verificar a política de rede deste namespace.')
    case 'admission': return t('The cluster did not confirm the required admission rules for the Job and its inputs.',
      'O cluster não confirmou as regras de admissão exigidas para o Job e seus dados.')
    case 'authentication': return t('Studio could not authenticate to the cluster. Ask the operator to check its credentials.',
      'O Studio não conseguiu se autenticar no cluster. Peça ao operador para conferir as credenciais.')
    case 'permission': return t('Kubernetes denied access. Ask the operator to check permissions in this namespace.',
      'O Kubernetes negou o acesso. Peça ao operador para conferir as permissões neste namespace.')
    case 'deadline': return t('The Job did not report completion within the time limit.',
      'O Job não informou a conclusão dentro do prazo.')
    case 'connection': return t('Studio could not confirm communication with the cluster.',
      'O Studio não conseguiu confirmar a comunicação com o cluster.')
    case 'environment': return t('Studio could not verify the approved execution environment.',
      'O Studio não conseguiu verificar o ambiente de execução autorizado.')
    case 'image': return t('Studio could not verify the container image against the approved image.',
      'O Studio não conseguiu confirmar se a imagem do contêiner corresponde à autorizada.')
  }
})
const sameDesigner = computed(() => props.profile && design.value?.profile === props.profile.profile &&
  design.value?.agent === props.profile.agent)
const eligible = computed(() => sameDesigner.value && proposal.value && validSourceRevision(record.value.proposalDigest))
const canRun = computed(() => eligible.value && (recheck.value || record.value.state === 'proposed') &&
  matchesTarget(environment.value, props.profile.kubernetes))
const canRecheck = computed(() => eligible.value && props.profile.kubernetes && !recheck.value && !canRun.value &&
  ['proposed','completed','failed'].includes(record.value.state))
const isCode = computed(() => environment.value?.kind === 'code')
const result = computed(() => record.value && testState(record.value))
const states = computed(() => ({
  passed:[CircleCheck,t('Passed','Passou')], failed:[XCircle,t('Failed','Falhou')],
  error:[CircleAlert,t('Error','Erro')], skipped:[CircleMinus,t('Skipped','Ignorado')],
}))
const title = computed(() => recheck.value ? t('Review a new run','Revisar nova execução')
  : observation.value ? t('Test result','Resultado do teste')
  : record.value?.state === 'failed' ? t('No verified result','Sem resultado verificado')
  : proposal.value ? t('Review the test','Revisar teste') : t('Request a test','Pedir teste'))
const count = value => value == null ? '—' : value.toLocaleString(t('en','pt-BR'))
let alive = true
let timer
let pendingId = props.target.pendingId
let authorized

function matchesTarget(plan, target) {
  if (!target) return !plan?.kubernetes && plan?.runner === 'Bubblewrap · Python unittest'
  return plan?.runner === 'Kubernetes · Python unittest' && plan.kubernetes && target.target && target.namespace &&
    ['target','namespace','destinationSha256','image','deadlineSeconds','runtimeClassName']
      .every(key => plan.kubernetes[key] === target[key])
}

function sameInputs(plan, previous) {
  return ['kind','originalSha256','candidateSha256'].every(key => plan[key] === previous[key]) &&
    ['files','localOnly'].every(key => JSON.stringify(plan[key]) === JSON.stringify(previous[key]))
}

function matchesRun(item) {
  const { previous, plan, reuse } = authorized
  return (reuse ? item.parent === previous.id && item.parentDigest === previous.proposalDigest &&
      validSourceRevision(item.proposalDigest) && ['running','completed','failed'].includes(item.state)
    : item.proposalDigest === previous.proposalDigest) &&
    item.agent === previous.agent && item.profile === previous.profile &&
    item.criterion === previous.criterion && item.goal === previous.goal &&
    ['test','title','expected','limitation'].every(key => item.proposal?.[key] === previous.proposal[key]) &&
    matchesTarget(item.environment, plan.kubernetes) && sameInputs(item.environment, plan) &&
    item.environment.runnerSha256 === plan.runnerSha256
}

function reveal() {
  nextTick(() => {
    if (dialog.value) dialog.value.scrollTop = 0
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
  const generate = mode === 'design', prepare = mode === 'prepare', run = mode === 'run'
  if (generate && (!preview.value || !selected.value || !sameDesigner.value || record.value)) return
  if (prepare && !canRecheck.value) return
  if (run && !canRun.value) return
  clearTimeout(timer)
  let path = url
  let body
  const changing = generate || run
  if (generate) {
    pendingId = crypto.randomUUID()
    body = { execution, receipt, turn: props.target.turn, preview: preview.value.preview,
      criterion: criterion.value, goal: goal.value.trim(), requestId: pendingId, confirm:true }
  } else if (prepare || run) {
    path += '/' + encodeURIComponent(current.value) + (prepare || recheck.value ? '/recheck' : '/run')
  } else if (authorized || current.value || pendingId) path += '/' + encodeURIComponent(authorized?.id || current.value || pendingId)
  else path += '?turn=' + encodeURIComponent(props.target.turn)
  if (run) {
    body = { execution, receipt, proposalDigest: record.value.proposalDigest, confirm:true }
    if (recheck.value) Object.assign(body, { preview:recheck.value.preview, requestId:crypto.randomUUID() })
    // Keep the authorized inputs and new ID across a lost response. Recovery only reads that ID.
    authorized = { id:body.requestId || current.value, previous:record.value, plan:environment.value, reuse:!!recheck.value }
  }
  busy.value = mode
  error.value = ''
  if (changing) emit('pending',true)
  try {
    const data = await api(path, body)
    if (!alive) return
    if (data.execution !== execution || data.receipt !== receipt) throw new Error()
    const id = authorized?.id || current.value || pendingId
    if (prepare) {
      if (!canRecheck.value || data.proposalDigest !== record.value.proposalDigest || !validSourceRevision(data.preview) ||
          !matchesTarget(data.environment, props.profile.kubernetes) || !sameInputs(data.environment, record.value.environment))
        throw new Error()
      recheck.value = data
      reveal()
    } else if (id) {
      const item = changing ? data.items?.find(row => row.id === id) : data.item
      if (!item || item.id !== id || item.turn !== props.target.turn ||
          (authorized && !matchesRun(item))) throw new Error()
      const destination = item.environment.kubernetes, observed = item.observation?.kubernetes
      if (item.observation && (observed?.target !== destination?.target || observed?.namespace !== destination?.namespace))
        throw new Error()
      if (pendingId) emit('submitted')
      current.value = id
      pendingId = null
      record.value = item
      preview.value = recheck.value = null
      if (inFlight(item)) timer = setTimeout(() => request('poll'),2400)
      else authorized = null
      if (mode !== 'poll' || !inFlight(item)) {
        emit('refresh')
        reveal()
      }
    } else {
      if (data.turn !== props.target.turn || !data.preview || !data.context || !props.profile ||
          !matchesTarget(data.environment, props.profile.kubernetes) ||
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
      preview.value = recheck.value = record.value = null
      error.value = err.status === 403 ? 'denied' : authorized ? 'run' : (generate || pendingId) ? 'uncertain' : 'changed'
      if (authorized?.reuse && !changing && err.status === 404) {
        current.value = authorized.previous.id
        authorized = null
        error.value = 'missingRun'
      }
      emit('refresh')
    }
    reveal()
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
  run:t('Check the run status before continuing. No model call or automatic retry.',
    'Confira o estado da execução antes de continuar. Não há chamada ao modelo nem repetição automática.'),
  missingRun:t('No record of this run was found. Return to the saved test to review the destination again.',
    'Não encontramos esta execução. Volte ao teste salvo para conferir o destino de novo.'),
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
            <RefreshCw :size="16"/>{{ error==='missing' ? t('Refresh preview','Atualizar prévia') :
              error==='missingRun' ? t('Back to saved test','Voltar ao teste salvo') : t('Check status','Conferir estado') }}
          </button>
        </div>
        <div v-if="busy && busy!=='poll' || active" class="test-wait" role="status">
          <LoaderCircle :size="23"/>
          {{ busy==='design' || record?.state==='planning' ? t('The specialist is designing the test…','O especialista está preparando o teste…') :
             busy==='prepare' ? t('Verifying the Kubernetes destination…','Conferindo o destino no Kubernetes…') :
             busy==='run' || record?.state==='running' ? (cluster ? t('Waiting for Kubernetes…','Aguardando o Kubernetes…') :
               t('Running locally…','Executando localmente…')) :
             t('Verifying the evidence…','Conferindo as evidências…') }}
        </div>
        <template v-if="source">
          <template v-if="record">
            <button v-if="recheck" class="btn test-return" type="button" :disabled="!!busy" @click="recheck=null; reveal()">
              <ArrowLeft :size="16"/>{{ t('Back to saved test','Voltar ao teste salvo') }}
            </button>
            <p v-else class="test-kicker" :data-tone="result.tone">{{ record.criterion }} · {{ result.text }} · {{ when(record.finished || record.created) }}</p>
            <h3 v-if="proposal">{{ proposal.title }}</h3>
            <p v-if="record.state==='abstained'">{{ record.reason }}</p>
            <p class="test-warning" v-if="!recheck && record.state==='failed'">
              <strong v-if="diagnosis">{{ diagnosis }}</strong>{{ proposal ?
              t('The run returned no verifiable observation. This does not establish a test failure.',
                'A execução ficou sem resultado verificável. Isso não comprova uma falha na entrega.') :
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
            <p v-if="record.parent && !recheck" class="test-caption">{{ t('This run reused the saved test without a new model call.',
              'Esta execução reutilizou o teste salvo sem nova chamada ao modelo.') }}</p>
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
            <section v-if="proposal" class="test-destination">
              <b><Server :size="18"/>{{ t('Test environment','Ambiente do teste') }} · {{ runnerLabel(environment.runner) }}</b>
              <template v-if="cluster">
                <p class="test-target">{{ cluster.target }} · Namespace <strong>{{ cluster.namespace }}</strong></p>
                <template v-if="canRun">
                  <p v-if="isCode">{{ t('The cluster receives the test and the full contents of','O cluster recebe o teste e o conteúdo completo de') }}
                    <strong>{{ environment.files.length }} {{ environment.files.length===1 ? t('file','arquivo') : t('files','arquivos') }}</strong>
                    {{ t('per version. The original and delivery run in separate Jobs.',
                      'por versão. O original e a entrega rodam em Jobs separados.') }}</p>
                  <p v-else>{{ t('The cluster receives the test and the full text of the delivered document for one Job.',
                    'O cluster recebe o teste e o texto completo do documento entregue em um único Job.') }}</p>
                  <p v-if="environment.localOnly.length">{{ t('Files shared with the designer by name only',
                    'Arquivos informados ao especialista apenas pelo nome') }} · <strong>{{ environment.localOnly.length }}</strong></p>
                  <p class="test-caption">{{ t('Each Job uses a temporary identity without Kubernetes API credentials. Network policy requests a block on incoming and outgoing traffic. Enforcement depends on the cluster network plugin.',
                    'Cada Job usa uma identidade temporária sem credenciais da API do Kubernetes. A política de rede solicita o bloqueio do tráfego de entrada e saída. A aplicação depende do plugin de rede do cluster.') }}</p>
                </template>
                <p v-if="jobs.some(job => !job.cleaned) || attempts.some(job => !job.cleaned)" class="test-warning">{{ t('Removal of all Jobs and Pods could not be confirmed.',
                  'Não foi possível confirmar a remoção de todos os Jobs e Pods.') }}</p>
                <details :key="jobs.length" class="test-cluster">
                  <summary>{{ jobs.length || attempts.length ? t('Jobs and execution details','Jobs e detalhes da execução') : t('Files and Job settings','Arquivos e configuração dos Jobs') }}</summary>
                  <p v-for="entry in attempts" :key="entry.name">
                    {{ entry.version==='original' ? t('Original','Original') : t('Delivery','Entrega') }} ·
                    {{ entry.name }} · {{ entry.uid || t('Creation unconfirmed','Criação sem confirmação') }} ·
                    {{ entry.cleaned ? t('Removal confirmed','Remoção confirmada') : t('Removal unconfirmed','Remoção sem confirmação') }}
                  </p>
                  <p>{{ t('Job inputs in Kubernetes Secrets','Arquivos do Job em Secrets do Kubernetes') }} · check.py, cases.json</p>
                  <ul class="test-files">
                    <li v-for="file in environment.files" :key="file">{{ file }}
                      <small v-if="environment.localOnly.includes(file)">{{ t('Contents excluded from the designer’s prompt',
                        'Conteúdo fora do pedido ao especialista') }}</small>
                    </li>
                  </ul>
                  <p>{{ t('Image','Imagem') }} · {{ cluster.image }}</p>
                  <p>{{ t('Time limit per Job','Limite por Job') }} · {{ cluster.deadlineSeconds }} s</p>
                  <p v-if="cluster.runtimeClassName">RuntimeClass · {{ cluster.runtimeClassName }}</p>
                  <details v-for="job in jobs" :key="job.uid">
                    <summary>{{ job.version==='original' ? t('Original','Original') : t('Delivery','Entrega') }} · {{ when(job.finished) }}</summary>
                    <p>{{ when(job.started) }} → {{ when(job.finished) }}</p>
                    <p>{{ job.cleaned ? t('Job and Pod removal confirmed','Remoção do Job e do Pod confirmada') :
                      t('Job and Pod removal unconfirmed','Remoção do Job e do Pod sem confirmação') }}</p>
                    <p>Job · {{ job.name }} · {{ job.uid }}</p>
                    <p>Pod · {{ job.pod }}<template v-if="job.podUID"> · {{ job.podUID }}</template></p>
                    <p>ServiceAccount · {{ job.serviceAccount }}</p>
                    <p>{{ t('Image ID','Identificador da imagem') }} · {{ job.imageID }}</p>
                  </details>
                </details>
              </template>
              <p v-else class="test-caption">{{ environment.runner }}</p>
            </section>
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
              <p v-if="context.localOnly.length">{{ t('Contents excluded from the specialist’s prompt', 'Conteúdo fora do pedido ao especialista') }} · {{ context.localOnly.join(', ') }}</p>
            </details>
            <p v-if="cluster" class="test-caption">{{ t('Only a separate run authorization sends test inputs to Kubernetes.',
              'Os dados do teste só seguem para o Kubernetes após autorização separada.') }} {{ cluster.target }} · Namespace {{ cluster.namespace }}</p>
          </template>
          <details class="test-runner">
            <summary><ShieldCheck :size="18"/>{{ t('Agent, environment and usage', 'Agente, ambiente e consumo') }}</summary>
            <a v-if="profile?.profile===design.profile" :href="catalogLink(design.agent)" target="_blank" rel="noopener noreferrer">
              {{ t('Test designer in catalog','Especialista no catálogo') }} <ArrowUpRight :size="16"/>
            </a>
            <p>{{ design.agent }} · {{ t('Requested model', 'Modelo solicitado') }} · {{ design.model }} · {{ design.effort }}</p>
            <p v-if="!cluster">{{ environment.runner }} · {{ environment.files.join(', ') }}</p>
            <template v-if="record">
              <p v-if="recheck || record.parent">{{ t('The saved proposal requires no new model call.', 'A proposta salva dispensa nova chamada ao modelo.') }}</p>
              <template v-else>
                <p>{{ t('Input tokens','Tokens de entrada') }} {{ count(record.usage?.inputTokens) }} ·
                  {{ t('Output','Saída') }} {{ count(record.usage?.outputTokens) }} ·
                  {{ t('Cached input included','Cache incluído na entrada') }} {{ count(record.usage?.cachedInputTokens) }}</p>
                <p>{{ t('A dash means usage was not reported.', 'O traço indica consumo não informado.') }}</p>
                <p>{{ t('Requested','Solicitado') }} · {{ when(record.created) }}</p>
              </template>
              <p v-if="!recheck && record.started">{{ t('Run authorized','Execução autorizada') }} · {{ when(record.started) }}</p>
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
          <button type="button" class="btn primary" @click="request('design')" :disabled="!!busy || !sameDesigner || !selected">
            {{ t('Generate proposal','Gerar proposta') }}<ArrowRight :size="18"/>
          </button>
        </template>
        <template v-else>
          <p id="run-consent" v-if="cluster">{{ t('Send the test and listed inputs to Kubernetes.',
            'Enviar o teste e os dados indicados ao Kubernetes.') }} {{ cluster.target }} / {{ cluster.namespace }} ·
            {{ t('No new model call.', 'Sem nova chamada ao modelo.') }}</p>
          <p id="run-consent" v-else>{{ t('Run this exact test locally without another model call.',
            'Executar este teste localmente sem nova chamada ao modelo.') }}</p>
          <button type="button" class="btn primary" aria-describedby="run-consent" @click="request('run')" :disabled="!!busy">
            <Play :size="18"/>{{ t('Authorize and run', 'Autorizar e executar') }}
          </button>
        </template>
      </footer>
      <footer v-else-if="record && !active">
        <button v-if="canRecheck" class="btn" type="button" :disabled="!!busy" @click="request('prepare')">
          <Server :size="18"/>{{ t('Test on Kubernetes','Testar no Kubernetes') }}<ArrowRight :size="16"/>
        </button>
        <p v-else>{{ record.state==='proposed' ? t('This test can only be viewed in the current session.', 'Nesta sessão, o teste está disponível apenas para consulta.') :
          t('The original delivery and your decision remain separate.', 'A entrega original foi preservada. A decisão continua com você.') }}</p>
        <button class="btn" type="button" @click="close"><Check :size="18"/>{{ t('Back to review','Voltar à revisão') }}</button>
      </footer>
    </dialog>
  </Teleport>
</template>
<style scoped src="./followup-desk.css"></style>
