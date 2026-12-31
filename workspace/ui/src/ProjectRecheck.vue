<script setup>
import { computed, nextTick, onUnmounted, ref, watch } from 'vue'
import { GitBranch, RefreshCw, TestTube2 } from 'lucide-vue-next'
import { api, when } from './shared.js'
import { t } from './locale.js'

const props = defineProps({ task: { type:Object, required:true } })
const endpoint = computed(() => 'tasks/' + encodeURIComponent(props.task.metadata.name) + '/project-check')
const execution = computed(() => props.task.status.executionId)
const panel = ref(null)
const overview = ref(null)
const snapshot = ref(null)
const pending = ref('')
const notice = ref('')
const latest = computed(() => snapshot.value?.latest)
const running = computed(() => latest.value?.state === 'running' || pending.value === 'run')
const older = computed(() => latest.value && latest.value.commit !== snapshot.value.commit)
const detailsId = computed(() => 'main-check-' + props.task.metadata.name)
const tested = computed(() => Object.keys(snapshot.value.coverage).filter(id => snapshot.value.coverage[id]))
const failure = computed(() => ({
  authorization:t('Studio could not confirm permission to run the test.', 'O Studio não conseguiu confirmar a permissão para executar o teste.'),
  cluster:t('Studio could not complete the Job on Kubernetes.', 'O Studio não conseguiu concluir o Job no Kubernetes.'),
  verification:t('Studio could not verify the test results.', 'O Studio não conseguiu verificar os resultados do teste.'),
})[latest.value?.failure] || t('No verified result was recorded.', 'Nenhum resultado verificado foi registrado.'))
const result = computed(() => {
  if (latest.value.state === 'running') return t('Test running. Refresh to check the result.', 'Teste em execução. Atualize para consultar o resultado.')
  if (latest.value.state === 'interrupted') return t('Run interrupted', 'Execução interrompida')
  if (latest.value.state === 'failed') return t('Run failed', 'Falha na execução')
  if (latest.value.suitePassed === true) return t('Full suite passed', 'O conjunto completo de testes passou')
  if (latest.value.suitePassed === false) return t('Full suite failed', 'O conjunto completo de testes falhou')
  return t('Full suite result unavailable', 'Resultado do conjunto completo indisponível')
})
const criteria = computed(() => Object.entries(snapshot.value.coverage).map(([id, group]) => {
  const passed = group ? latest.value?.checks?.[id] : null
  const label = !group ? t('No automated test','Sem teste automático') :
    passed === true ? t('Passed','Passou') : passed === false ? t('Failed','Falhou') : t('No result','Sem resultado')
  return { id, label, passed }
}))

let request = 0
function reset() {
  request++
  if (panel.value) panel.value.open = false
  pending.value = notice.value = ''
  snapshot.value = null
}
watch([endpoint, execution, () => props.task.metadata.uid, () => props.task.spec.projectCheck], reset)
onUnmounted(reset)

const revision = value => typeof value === 'string' && /^[a-f0-9]{40}$/.test(value)
function verified(data) {
  const plan = props.task.status.plan
  const last = data?.latest
  return data?.execution === execution.value && typeof data.preview === 'string' && data.preview.trim() &&
    revision(data.baseCommit) && revision(data.commit) && data.cluster && data.namespace &&
    (!plan.baseCommit || data.baseCommit === plan.baseCommit) &&
    (!plan.kubernetes || (data.cluster === plan.kubernetes.target && data.namespace === plan.kubernetes.namespace)) &&
    Array.isArray(data.files) && data.files.length && data.files.every(path => typeof path === 'string' && path.trim()) &&
    data.coverage && typeof data.coverage === 'object' && Object.values(data.coverage).some(Boolean) &&
    (last === null || (revision(last?.commit) && ['running','completed','failed','interrupted'].includes(last.state)))
}
async function update(confirm = false) {
  if (!panel.value?.open || pending.value || !execution.value || (confirm && (!snapshot.value || running.value))) return
  const serial = ++request
  pending.value = confirm ? 'run' : 'read'
  notice.value = ''
  try {
    let data
    if (confirm) {
      try {
        const { execution, preview } = snapshot.value
        data = await api(endpoint.value, { execution, preview, requestId:crypto.randomUUID(), confirm:true })
      } catch (error) {
        if (serial !== request) return
        if (error.status === 401 || error.status === 403) throw error
        // Recover only by reading. A lost response can still mean the Job started.
        notice.value = error.status === 409 ? 'changed' : 'uncertain'
        data = await api(endpoint.value)
      }
    } else data = await api(endpoint.value)
    if (serial !== request) return
    if (!verified(data)) throw Error()
    snapshot.value = data
  } catch (error) {
    if (serial !== request) return
    snapshot.value = null
    notice.value = error.status === 403 ? 'denied' : confirm ? 'uncertain' : 'unavailable'
  } finally {
    if (serial === request) pending.value = ''
  }
  await nextTick()
  if (serial !== request || !panel.value?.open) return
  if (document.activeElement === document.body) overview.value?.focus({ preventScroll:true })
  if (panel.value.contains(document.activeElement)) panel.value.scrollIntoView({ block:'nearest' })
}
</script>

<template>
  <details ref="panel" class="project-recheck" @toggle.self="update()">
    <summary>{{ t('What passes on main?', 'O que passa em main?') }}</summary>
    <div class="recheck-body">
      <div ref="overview" tabindex="-1" class="recheck-overview">
        <div class="recheck-heading">
          <b v-if="snapshot"><GitBranch :size="16" aria-hidden="true"/>{{ t('Local main','main local') }} ·
            <span :title="snapshot.commit">{{ snapshot.commit.slice(0,10) }}</span>
          </b>
          <button type="button" :disabled="!!pending" @click="update()" :aria-label="t('Refresh','Atualizar')" :title="t('Refresh','Atualizar')">
            <RefreshCw :size="16" aria-hidden="true"/><span>{{ t('Refresh','Atualizar') }}</span>
          </button>
        </div>
        <div v-if="pending" role="status">{{ pending==='run' ? t('Running the test on Kubernetes…','Executando o teste no Kubernetes…') :
          t('Reading the local main revision…','Consultando a revisão local de main…') }}</div>
        <div v-if="notice" role="alert" class="caution">
          <template v-if="notice==='changed'">{{ t('The test context changed. Review the updated details before confirming again.',
            'Os dados do teste mudaram. Confira a consulta atualizada antes de confirmar novamente.') }}</template>
          <template v-else-if="notice==='uncertain'">{{ t('The Job may have started. Check the latest result before starting another.',
            'O Job pode ter sido iniciado. Confira o último resultado antes de iniciar outro.') }}</template>
          <template v-else-if="notice==='denied'">{{ t('You do not have access to this check.', 'Você não tem acesso a esta verificação.') }}</template>
          <template v-else>{{ t('Could not verify main for this delivery. Refresh to try again.',
            'Não foi possível conferir main para esta entrega. Atualize para tentar novamente.') }}</template>
        </div>
        <div v-if="latest && !pending" class="recheck-result" role="status">
          <strong v-if="older" class="caution">{{ t('Last run on a different revision of main',
            'Última execução em outra revisão de main') }} · <span :title="latest.commit">{{ latest.commit.slice(0,10) }}</span></strong>
          <strong v-if="latest.environmentChanged" class="caution">{{ t('The previous run used a different test environment.',
            'A execução anterior usou outro ambiente de testes.') }}</strong>
          <div class="result-heading"><strong>{{ result }}</strong><small>{{ when(latest.created) }}</small></div>
          <div v-if="latest.state==='completed'" class="recheck-criteria">
            <span v-for="row in criteria" :key="row.id" :class="{pass:row.passed===true,fail:row.passed===false}">
              {{ row.id }} · {{ row.label }}
            </span>
          </div>
          <span v-else-if="!running" class="caution">{{ failure }}</span>
          <small v-if="latest.cleaned===false" class="caution">{{ t('Job cleanup unconfirmed.', 'Limpeza do Job não confirmada.') }}</small>
        </div>
        <small v-else-if="snapshot && !pending">{{ t('No check on main has been recorded for this delivery.',
          'Ainda não há verificação em main para esta entrega.') }}</small>
      </div>
      <template v-if="snapshot">
        <div :id="detailsId" class="recheck-effect">
          <b>{{ t('1 Kubernetes Job · 0 model calls','1 Job no Kubernetes · 0 chamadas ao modelo') }}</b>
          <span>{{ t('Sends the approved test and listed files from main to','Envia o teste autorizado e os arquivos listados de main para') }}
            <b>{{ snapshot.cluster }}</b> · namespace <b>{{ snapshot.namespace }}</b>.</span>
          <small>{{ t('Passing tests do not prove a merge or deployment.',
            'O teste não comprova um merge nem uma implantação.') }}</small>
        </div>
        <div class="recheck-actions">
          <details class="recheck-files">
            <summary>{{ t('Files and details','Arquivos e detalhes') }} · {{ snapshot.files.length }}</summary>
            <div v-if="snapshot.baseCommit===snapshot.commit">{{ t('Local main still points to the delivery base.',
              'A cópia local de main ainda aponta para a base da entrega.') }}</div>
            <div v-else>{{ t('Delivery base','Base da entrega') }} · <span :title="snapshot.baseCommit">{{ snapshot.baseCommit.slice(0,10) }}</span></div>
            <div>{{ t('Tested criteria','Critérios com teste') }} · {{ tested.join(', ') }}</div>
            <div v-if="latest?.cleaned===true">{{ t('Last Job cleanup confirmed.', 'Limpeza do último Job confirmada.') }}</div>
            <b>{{ t('Modules and dependencies','Módulos e dependências') }}</b>
            <div v-for="file in snapshot.files" :key="file" class="recheck-path">{{ file }}</div>
          </details>
          <button type="button" class="btn" :disabled="!!pending || running" :aria-describedby="detailsId" @click="update(true)">
            <TestTube2 :size="17" aria-hidden="true"/>{{ t('Test on main','Testar em main') }}
          </button>
        </div>
      </template>
    </div>
  </details>
</template>

<style scoped>
.project-recheck { margin-block:8px; line-height:1.38; overflow-wrap:anywhere; min-width:0; container-type:inline-size }
.project-recheck summary { min-height:44px; padding-block:10px; color:var(--accent); cursor:pointer; font-weight:620 }
.recheck-body,.recheck-overview,.recheck-result,.recheck-effect { display:grid; grid-template-columns:minmax(0,1fr); gap:3px }
.recheck-body { padding:0 12px 9px; border:1px solid var(--line); border-radius:12px; font-size:.89rem; gap:7px }
.recheck-heading,.recheck-heading b,.recheck-criteria,.result-heading { display:flex; flex-wrap:wrap; gap:4px 9px; align-items:center }
.recheck-heading,.result-heading { justify-content:space-between }
.recheck-heading b { gap:5px }
.project-recheck button { min-height:44px }
.recheck-result { background:var(--subtle); padding:7px 10px; border-radius:9px }
.recheck-criteria { gap:5px 14px }
.recheck-criteria span { font-weight:590 }
.recheck-actions { display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:start; gap:4px 10px }
.recheck-files { margin:0 }
.recheck-path { font-family:monospace; padding-block:3px }
.recheck-body .caution { color:var(--warning) }
.recheck-body .pass { color:var(--success) }
.recheck-body .fail { color:var(--danger) }
.recheck-body .btn { justify-self:start; color:var(--accent) }
@container (max-width:27rem) {
  .recheck-actions { grid-template-columns:minmax(0,1fr) }
  .recheck-actions .btn { width:100% }
  .recheck-heading { flex-wrap:nowrap; gap:2px; font-size:.84rem }
  .project-recheck .recheck-heading button { padding:6px; min-width:44px }
  .recheck-heading button span,.recheck-heading b svg { display:none }
}
</style>
