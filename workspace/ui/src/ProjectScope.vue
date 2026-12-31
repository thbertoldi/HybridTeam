<script setup>
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { CheckCircle2, FileCode2, FilePenLine, FlaskConical, GitCommitHorizontal, RefreshCw, Search, Send } from 'lucide-vue-next'
import { api, catalogLink, fieldNames, validSourceRevision } from './shared.js'
import { fieldValue } from './CatalogFields.js'
import { t } from './locale.js'

const props = defineProps({
  task: Object, brief: Object, reference: String, referenceTitle: String, project: String, busy: Boolean, blocked: Boolean,
})
const emit = defineEmits(['refresh','restore'])
const scope = ref(null)
const files = ref([])
const filter = ref('')
const onlySelected = ref(false)
const loading = ref(false)
const sending = ref(false)
const problem = ref('')
const result = ref(null)
const editButton = ref(null)
const editor = ref(null)
const testDraft = ref(null)
const editing = computed(() => testDraft.value !== null)
const validation = ref('')
const validationNotice = ref(null)
const dependency = ref('')
const path = computed(() => 'tasks/' + encodeURIComponent(props.task.metadata.name) + '/scope')
const plan = computed(() => props.task.status.plan)
const proposal = computed(() => scope.value?.state === 'ready' && scope.value.proposal)
const supplied = computed(() => proposal.value?.author === 'operator')
const running = computed(() => sending.value || scope.value?.state === 'running')
const locked = computed(() => props.busy || loading.value || running.value)
const selected = computed(() => scope.value?.files.filter(item => files.value.includes(item.path)).map(item => item.path) || [])
const filtered = computed(() => scope.value?.files.filter(item => (!onlySelected.value || files.value.includes(item.path)) &&
  item.path.toLowerCase().includes(filter.value.trim().toLowerCase())))
const complete = computed(() => Object.keys(fieldNames).every(k => props.brief[k]?.trim()))
const sameFiles = (a, b) => Array.isArray(a) && a.length === b.length && b.every(file => a.includes(file))
const current = computed(() => {
  const p = proposal.value
  return p && validSourceRevision(p.digest) && p.test?.trim() && selected.value.length &&
    sameFiles(p.files, selected.value) && (p.referenceDigest || '') === props.reference &&
    Object.keys(fieldNames).every(k => props.brief[k] === p.brief?.[k])
})
const coverage = computed(() => Object.entries(proposal.value?.coverage || {}))
const manual = computed(() => coverage.value.filter(([, group]) => !group).map(([id]) => id))
const criteria = computed(() => (props.brief.acceptance || '').split(/\r?\n/).map(s => s.trim())
  .filter(Boolean).map((text,index) => ({ id:'C'+(index+1), text })))
const digest = computed(() => !editing.value && !locked.value && current.value && coverage.value.length > manual.value.length
  ? proposal.value.digest : '')
const saved = computed(() => !editing.value && proposal.value && proposal.value.digest === plan.value?.projectCheck &&
  proposal.value.digest === props.task.spec.projectCheck && scope.value.baseCommit === plan.value.baseCommit &&
  sameFiles(proposal.value.files, plan.value.sourceFiles?.map(file => file.path) || []))
const state = computed(() => loading.value || (editing.value && sending.value) ? 'loading' : running.value ? 'running' :
  !saved.value ? 'stale' : digest.value ? 'ready' : 'edited')
const allowed = computed(() => !locked.value && !props.blocked && complete.value && scope.value?.enabled &&
  !!scope.value.profile && selected.value.length && (editing.value ? !!testDraft.value.trim() : !current.value))
const usage = computed(() => !supplied.value && proposal.value?.usage)
const failure = computed(() => ({
  timeout: t('The test designer reached its time limit.', 'O agente de testes atingiu o limite de tempo.'),
  invalid: t('The proposed test did not meet the project requirements. Review the files and criteria.',
    'O teste proposto não atendeu aos requisitos do projeto. Confira os arquivos e os critérios.'),
  changed: t('The task or the authorized files changed. Review the current selection.',
    'A tarefa ou os arquivos autorizados mudaram. Confira a seleção atual.'),
  unavailable: t('The test designer was unavailable.', 'O agente de testes estava indisponível.'),
})[scope.value?.failure] || t('No checks were confirmed.', 'Nenhuma verificação foi confirmada.'))
let request = 0, timer

function reset() {
  filter.value = ''
  onlySelected.value = false
  files.value = scope.value?.files.filter(file => proposal.value
    ? proposal.value.files.includes(file.path) : file.selected).map(file => file.path) || []
}
async function load() {
  clearTimeout(timer)
  const serial = ++request
  const first = !scope.value
  loading.value = true
  problem.value = ''
  try {
    const next = await api(path.value)
    if (serial !== request) return
    if (next.project !== props.project || !/^[a-f0-9]{40}$/.test(next.baseCommit) || !Array.isArray(next.files) ||
        (next.state === 'ready' && !Array.isArray(next.proposal?.files))) throw Error()
    scope.value = next
    if (first) reset()
    else files.value = selected.value
    if (next.state === 'running') timer = setTimeout(load, 2300)
  } catch (error) {
    if (serial !== request) return
    scope.value = null
    problem.value = error.status === 403 ? 'denied' : 'unavailable'
  } finally {
    if (serial === request) loading.value = false
  }
}
watch(() => props.task.metadata.resourceVersion, () => load(), { immediate:true })
onUnmounted(() => { request++; clearTimeout(timer) })

async function editTest() {
  testDraft.value = proposal.value?.test || ''
  validation.value = ''
  await nextTick()
  editor.value?.focus()
}
async function cancelEdit() {
  testDraft.value = null
  validation.value = ''
  await nextTick()
  editButton.value?.focus()
}
async function submitCheck(confirm) {
  if (!allowed.value || confirm === editing.value) return
  const serial = ++request
  const { uid, resourceVersion: revision } = props.task.metadata
  const testSource = testDraft.value
  sending.value = true
  problem.value = ''
  validation.value = ''
  try {
    const next = await api(path.value, { uid, revision, profile:scope.value.profile, previous:scope.value.attempt || null, files:selected.value,
      brief:props.brief, referenceDigest:props.reference || null, confirm, ...(confirm ? {} : {testSource}) })
    if (serial !== request) return
    if (!confirm && (next.author !== 'operator' || next.test !== testSource)) throw Error()
    scope.value = { ...scope.value, proposal:next, state:'ready', attempt:next.attempt, failure:null }
    testDraft.value = null
  } catch (error) {
    if (serial !== request) return
    if (error.status === 403) {
      scope.value = null
      problem.value = 'denied'
    } else if (error.status === 422) {
      dependency.value = error.message.match(/^Required import ([\w.]+) is outside the authorized test environment\.$/)?.[1] || ''
      validation.value = dependency.value ? 'dependency' : confirm ? 'inputs' : 'test'
    } else {
      if (error.status === 409) emit('refresh')
      // Recover by reading only. A lost response must never trigger another submission.
      await load()
      if (!confirm) {
        if (error.status === 409) validation.value = 'changed'
        else if (current.value && supplied.value && proposal.value.test === testSource) testDraft.value = null
        else validation.value = 'unconfirmed'
      } else if (!problem.value && !current.value && scope.value?.state === 'idle')
        problem.value = error.status === 409 ? 'changed' : 'uncertain'
    }
  } finally {
    sending.value = false
  }
  await nextTick()
  if (document.activeElement === document.body) (validationNotice.value || editor.value || result.value)?.focus()
}

defineExpose({ digest, state, saved, proposal, reset, load })
</script>

<template>
  <section class="project-scope" id="project-scope" aria-labelledby="project-scope-title" tabindex="-1"
    :aria-busy="loading || running">
    <header>
      <h3 id="project-scope-title"><FileCode2 :size="19" aria-hidden="true"/>{{ t('Code files','Arquivos de código') }}</h3>
      <span v-if="scope" class="revision"><GitCommitHorizontal :size="17" aria-hidden="true"/>{{ scope.project }} · {{ scope.baseCommit.slice(0,10) }}</span>
    </header>
    <p v-if="loading && !scope" role="status">{{ t('Reading authorized files…','Buscando arquivos autorizados…') }}</p>
    <p v-if="problem" role="alert" class="warning">
      <template v-if="problem==='denied'">{{ t('You no longer have permission to prepare these checks.',
        'Você perdeu a permissão para preparar estas verificações.') }}</template>
      <template v-else-if="problem==='changed'">{{ t('The task or scope changed. Review the selection before generating checks.',
        'A tarefa ou o escopo mudou. Revise a seleção antes de gerar as verificações.') }}</template>
      <template v-else-if="problem==='uncertain'">{{ t('No proposal was recovered. The model request may have been billed.',
        'Nenhuma proposta foi recuperada. A chamada ao modelo pode ter sido cobrada.') }}</template>
      <template v-else>{{ t('The authorized files and latest checks could not be verified.',
        'Não foi possível conferir os arquivos autorizados e as verificações mais recentes.') }}</template>
    </p>
    <button v-if="!scope && !loading" type="button" class="btn" @click="load()">
      <RefreshCw :size="16" />{{ t('Reload scope','Atualizar escopo') }}
    </button>
    <template v-if="scope">
      <p>{{ t('Review the suggested files. Only selected files can be changed in the proposal.',
        'Revise os arquivos sugeridos. A proposta só poderá alterar os arquivos selecionados.') }}</p>
      <div class="file-tools">
        <span role="status">{{ t('Selected','Selecionados') }} · {{ selected.length }} / {{ scope.files.length }}</span>
        <button v-if="scope.files.length > 5" type="button" class="text-btn" :aria-pressed="onlySelected"
          @click="onlySelected=!onlySelected; filter=''">{{ onlySelected ? t('Show all','Ver todos') : t('Show selected','Ver selecionados') }}</button>
        <label v-if="scope.files.length > 5" class="file-search inline">
          <Search :size="16" aria-hidden="true"/>
          <input type="search" v-model="filter" :placeholder="t('Find a file','Buscar arquivo')"
            :aria-label="t('Find an authorized file','Buscar arquivo autorizado')" @keydown.enter.prevent />
        </label>
      </div>
      <div class="files" role="group" aria-labelledby="project-scope-title">
        <label v-for="file in filtered" :key="file.path" class="file inline">
          <input type="checkbox" v-model="files" :value="file.path" :disabled="locked" @change="validation=''" />
          <span><b>{{ file.path.split('/').at(-1) }}</b><small>{{ file.path.slice(0,file.path.lastIndexOf('/')+1) }}</small></span>
          <small v-if="file.reason==='mentioned'">{{ t('Mentioned','Citado') }}</small>
          <small v-else-if="file.reason==='related'">{{ t('Related','Relacionado') }}</small>
        </label>
        <p v-if="!filtered.length" role="status">{{ t('No matching files.','Nenhum arquivo encontrado.') }}</p>
      </div>
      <header>
        <h3><FlaskConical :size="19" aria-hidden="true"/>{{ t('Proposed checks','Verificações propostas') }}</h3>
        <span v-if="!editing && !(current && supplied)"><a v-if="scope.agent" :href="catalogLink(scope.agent)" target="_blank" rel="noopener">{{ t('Initial test designer','Agente de testes iniciais') }}</a>
          {{ scope.model }} · {{ t('Effort','Esforço') }} {{ fieldValue('effort',scope.effort) }}</span>
      </header>
      <div v-if="running && !(editing && sending)" role="status" class="sending">
        {{ t('The test designer is preparing checks. Studio will look for the result automatically.',
          'O agente de testes está preparando as verificações. O Studio vai buscar o resultado automaticamente.') }}
      </div>
      <p v-if="validation" ref="validationNotice" class="warning" id="check-error" role="alert" tabindex="-1">
        <template v-if="validation==='dependency'">
          {{ t('The test environment does not allow the required import','O ambiente de teste não permite a dependência obrigatória') }}
          <code>{{ dependency }}</code>. {{ t('Review the selected files or ask for access.','Revise os arquivos selecionados ou solicite acesso.') }}
        </template>
        <template v-else-if="validation==='inputs'">{{ t('Check the selected files and give each acceptance criterion a distinct description.',
          'Revise os arquivos selecionados e use uma descrição diferente para cada critério de aceite.') }}</template>
        <template v-else-if="validation==='test'">{{ t('Check the test structure, imports and criterion IDs. Use a different description for each criterion.',
          'Confira a estrutura do teste, as importações e os identificadores dos critérios. Use uma descrição diferente para cada critério.') }}</template>
        <template v-else-if="validation==='changed'">{{ t('The task or checks changed. Review the updated selection and validate your test again.',
          'A tarefa ou as verificações mudaram. Revise a seleção atualizada e valide o teste novamente.') }}</template>
        <template v-else>{{ t('Studio could not confirm the saved test. Review your draft before validating again.',
          'O Studio não conseguiu confirmar se o teste foi salvo. Confira o rascunho antes de validar novamente.') }}</template>
        <template v-if="!editing">{{ t('No model request was made or charged for this attempt.', 'Esta tentativa não gerou chamada ao modelo nem cobrança.') }}</template>
      </p>
      <div v-if="editing" class="test-editor">
        <label for="operator-test">{{ t('Python unittest module','Módulo Python unittest') }}</label>
        <p id="test-help">{{ t('Write a complete module with a unittest.TestCase class. Start method names with test_c1_ for C1, test_c2_ for C2 and so on. Each method must use a selected module and a self.assert… check.',
          'Escreva um módulo completo com uma classe unittest.TestCase. Comece os nomes dos métodos com test_c1_ para C1, test_c2_ para C2 e assim por diante. Cada método deve usar um módulo selecionado e uma verificação self.assert…') }}</p>
        <details v-if="criteria.length">
          <summary>{{ t('Criterion IDs and imports','Critérios e importações') }}</summary>
          <p v-for="{ id,text } in criteria" :key="id"><b>{{ id }}</b> · {{ text }}</p>
          <p>{{ t('Import selected modules before the test classes.','Importe os módulos selecionados antes das classes de teste.') }}</p>
          <code v-for="file in selected" :key="file">{{ file.startsWith('workspace/') ? 'from hybridteam_workspace import ' : 'import ' }}{{ file.split('/').at(-1).replace(/\.py$/, '') }}</code>
        </details>
        <textarea id="operator-test" ref="editor" v-model="testDraft" rows="10" spellcheck="false"
          autocorrect="off" autocapitalize="off" autocomplete="off" :disabled="locked" :aria-invalid="validation==='test'"
          :aria-describedby="validation ? 'test-help check-error' : 'test-help'" @input="validation=''" />
        <p id="validate-effect">{{ t('Validation sends this code to Studio to check its structure and save it for this scope. Studio does not run the test or call a model.',
          'Ao validar, você envia o código ao Studio para conferir a estrutura e salvar o teste neste escopo. O Studio não executa o teste nem chama o modelo.') }}</p>
        <p v-if="!scope.enabled" class="warning">{{ t('Test validation is unavailable.','A validação de testes está indisponível.') }}</p>
        <p v-else-if="!selected.length" role="status">{{ t('Choose at least one file.','Selecione pelo menos um arquivo.') }}</p>
        <p v-else-if="!complete" role="status">{{ t('Complete the brief first.','Preencha a definição da tarefa.') }}</p>
        <div class="test-actions">
          <button type="button" class="btn primary" aria-describedby="validate-effect" :disabled="!allowed" @click="submitCheck(false)">
            <CheckCircle2 :size="16" aria-hidden="true"/>{{ sending ? t('Validating…','Validando…') : t('Validate test','Validar teste') }}
          </button>
          <button type="button" class="text-btn" :disabled="sending" @click="cancelEdit">{{ t('Cancel','Cancelar') }}</button>
        </div>
      </div>
      <template v-else-if="!running">
        <p v-if="!validation && ['failed','interrupted'].includes(scope.state)" class="warning" role="alert">
          {{ failure }}
          {{ t('A previous model request may have been billed. Retrying authorizes a new request.',
            'Pode ter havido cobrança. Tentar de novo autoriza uma nova chamada ao modelo.') }}
        </p>
        <p v-else-if="proposal && !current" class="warning" role="status">
          {{ t('The files, brief or reference changed. Edit the test, generate checks or restore the original inputs.',
            'Os arquivos, o pedido ou a referência mudaram. Ajuste o teste, gere verificações ou restaure os dados anteriores.') }}
        </p>
        <button v-if="proposal && !current" type="button" class="btn" :disabled="locked" @click="emit('restore',proposal)">
          {{ t('Restore proposal inputs','Usar dados da proposta') }}
        </button>
        <div v-if="current" ref="result" class="checks" tabindex="-1">
          <strong><CheckCircle2 :size="18" aria-hidden="true"/>{{ t('Automated criteria','Critérios com teste') }} ·
            {{ coverage.length - manual.length }} / {{ coverage.length }}</strong>
          <p v-if="supplied">{{ t('Test supplied by the task owner. Review the assertions before running it.',
            'Teste fornecido pelo responsável pela tarefa. Confira as asserções antes de executar.') }}</p>
          <p v-else>{{ proposal.summary }}</p>
          <p v-if="manual.length" class="warning">{{ t('Needs human review','Exige revisão humana') }} · {{ manual.join(', ') }}</p>
          <details v-if="criteria.length > 1">
            <summary>{{ t('Coverage by criterion','Verificação por critério') }}</summary>
            <div v-for="{ id,text } in criteria" :key="id" class="criterion">
              <b :class="{warning:!proposal.coverage[id]}">{{ id }} · {{ proposal.coverage[id] ?
                t('Test proposed','Teste proposto') : t('Human review','Revisão humana') }}</b>
              <p>{{ text }}</p>
            </div>
          </details>
          <details :key="proposal.digest">
            <summary>{{ supplied ? t('Inspect supplied test','Conferir teste fornecido') : t('Inspect generated test','Conferir teste gerado') }}</summary>
            <pre tabindex="0">{{ proposal.test }}</pre>
          </details>
          <small v-if="usage">
            {{ t('Test designer tokens','Tokens do agente de testes') }} · {{ usage.inputTokens ?? '—' }} {{ t('input','de entrada') }}
            · {{ usage.outputTokens ?? '—' }} {{ t('output','de saída') }}
            <template v-if="usage.cachedInputTokens != null"> · {{ usage.cachedInputTokens }} {{ t('cached input','de entrada em cache') }}</template>
          </small>
          <p v-if="plan && !saved">{{ t('The test has not run. Update the plan to use it.',
            'O teste ainda não foi executado. Atualize o plano para usá-lo.') }}</p>
          <p v-else-if="plan">{{ t('The test has not run. Review the plan before authorizing execution.',
            'O teste ainda não foi executado. Revise o plano antes de autorizar a execução.') }}</p>
          <p v-else>{{ t('The test has not run. Confirm the brief to review the execution plan.',
            'O teste ainda não foi executado. Confirme o pedido para revisar o plano de execução.') }}</p>
        </div>
        <div v-else class="consent">
          <div id="check-effect">
            <strong>{{ t('One model request by the test designer. Charges may apply.',
              'O agente de testes fará uma chamada ao modelo. Pode haver cobrança.') }}</strong>
            <p>{{ t('The model receives the request, brief, full contents of the selected files and test dependency names.',
              'O modelo recebe o pedido, a definição da tarefa, os arquivos selecionados completos e os nomes das dependências de teste.') }}</p>
            <p v-if="reference">{{ t('Full reviewed reference','Referência revisada completa') }} · {{ referenceTitle }}</p>
            <p>{{ t('This step proposes a test. Running it and preparing a code change need separate authorization.',
              'Esta etapa propõe um teste. A execução e a proposta de alteração de código exigem autorização separada.') }}</p>
          </div>
          <details v-if="selected.length">
            <summary>{{ t('Files for the model','Arquivos para o modelo') }} · {{ selected.length }}</summary>
            <div v-for="name in selected" :key="name">{{ name }}</div>
          </details>
          <p v-if="!scope.enabled" class="warning">{{ t('Test design is unavailable.','A geração de testes está indisponível.') }}</p>
          <p v-else-if="!selected.length" role="status">{{ t('Choose at least one file.','Selecione pelo menos um arquivo.') }}</p>
          <p v-else-if="!complete" role="status">{{ t('Complete the brief first.','Preencha a definição da tarefa.') }}</p>
          <button type="button" class="btn primary" aria-describedby="check-effect" :disabled="!allowed" @click="submitCheck(true)">
            <Send :size="16" aria-hidden="true"/>{{ t('Generate checks','Gerar verificações') }}
          </button>
        </div>
        <button type="button" ref="editButton" class="text-btn" :disabled="locked || !scope.enabled" @click="editTest">
          <FilePenLine :size="16" aria-hidden="true"/>{{ proposal ? t('Edit test','Ajustar teste') : t('Use my test','Usar meu teste') }}
        </button>
      </template>
    </template>
  </section>
</template>

<style scoped>
.project-scope { display:grid; gap:10px; container-type:inline-size; min-width:0; grid-template-columns:minmax(0,1fr);
  border-block:1px solid var(--line); padding:16px 0; scroll-margin-top:1rem;
  line-height:1.45; font-size:.93rem; overflow-wrap:anywhere }
.project-scope header,.project-scope h3,.project-scope header span,.file-tools,.checks strong {
  display:flex; align-items:center; gap:7px; margin:0 }
.project-scope header,.file-tools { justify-content:space-between; flex-wrap:wrap }
.project-scope header span { flex-wrap:wrap }
.project-scope h3 { font-size:1.03rem; letter-spacing:-.01em }
.project-scope h3 svg,.file-tools span { color:var(--accent) }
.project-scope .text-btn { min-height:44px; justify-self:start }
.project-scope :is(header span,small,p) { color:var(--muted); margin:0 }
.project-scope :is(small,header span) { font-size:.86rem }
.file-search { display:flex; position:relative; flex:0 1 16rem; min-width:0 }
.file-search svg { position:absolute; left:10px; color:var(--muted) }
.project-scope .file-search input[type=search] { width:100%; padding-left:33px; min-height:42px }
.files { overflow:auto; max-height:15rem; scrollbar-width:thin; margin-bottom:10px }
.file { cursor:pointer; display:grid; grid-template-columns:20px 1fr auto; align-items:center; gap:4px 10px;
  min-height:46px; border-top:1px solid var(--line); padding:8px 6px; font-size:.93rem }
.file:focus-within,.file:hover { background:var(--subtle) }
.file input { width:18px; height:18px; margin:0 }
.file b,.file small { display:block }
.project-scope :is(.consent,.checks,.sending,.test-editor) { display:grid; grid-template-columns:minmax(0,1fr); gap:8px;
  background:var(--subtle); border-radius:12px; padding:15px }
.test-editor textarea { width:100%; font-family:monospace; tab-size:4; white-space:pre-wrap; overflow-wrap:anywhere }
.test-editor details code { display:block; margin-block:5px }
.test-actions { display:flex; gap:8px; flex-wrap:wrap }
.project-scope #check-effect { display:grid; gap:6px }
.project-scope .warning { color:var(--warning) }
.checks strong { color:var(--success) }
.criterion { padding-block:7px; border-top:1px solid var(--line) }
.project-scope details { margin:0; font-size:.91rem }
.project-scope summary { color:var(--accent); line-height:1.5; padding-block:10px; min-height:44px }
.project-scope pre { width:100%; background:var(--surface); border-radius:8px; padding:12px; margin:0 }
.project-scope .btn { justify-self:start; min-height:44px; white-space:normal }
@container (max-width:27rem) {
  .file { grid-template-columns:20px minmax(0,1fr) }
  .file > small { grid-column:2 }
  .file-search { flex-basis:100% }
  .project-scope .btn { width:100% }
}
</style>
