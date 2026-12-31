<script setup>
import { computed } from 'vue'
import { Bot, CircleAlert, FileText, FlaskConical, Server } from 'lucide-vue-next'
import { t } from './locale.js'
import { matchesAgentDestination, originalChecksPassed } from './shared.js'

const props = defineProps({ status: { type: Object, required: true }, matched: Boolean })
const target = computed(() => props.status.plan.kubernetes)
const receipt = computed(() => props.status.run?.kubernetes)
const document = computed(() => props.status.plan.agent === 'codex-document-author')
const failed = computed(() => props.status.phase === 'Failed')
const running = computed(() => props.status.phase === 'Running')
const mismatch = computed(() => {
  const { run, executionId } = props.status
  return (run?.executionId && run.executionId !== executionId) || (receipt.value && !matchesAgentDestination(props.status))
})
const labels = computed(() => ({
  agent: document.value ? t('Document author','Autor de documentos') : t('Code agent','Agente de código'),
  original: t('Original','Original'),
  candidate: t('Proposed version','Versão proposta'),
}))
const jobs = computed(() => (receipt.value?.jobs || []).filter(job =>
  job && (job.version === 'agent' || (!document.value && ['original','candidate'].includes(job.version)))))
const clock = computed(() => new Intl.DateTimeFormat(t('en','pt-BR'), {
  hour:'numeric', minute:'2-digit', second:'2-digit',
}))
const time = value => value && Number.isFinite(Date.parse(value)) ? clock.value.format(new Date(value)) : '—'
</script>

<template>
  <section class="agent-execution" :aria-label="t('Kubernetes execution','Execução no Kubernetes')">
    <div class="agent-target">
      <strong><Server :size="18" aria-hidden="true"/>Kubernetes</strong>
      <span>Cluster <b>{{ target.target }}</b></span>
      <span>Namespace <b>{{ target.namespace }}</b></span>
    </div>
    <p v-if="mismatch || (!matched && !failed && !running)" class="agent-warning" role="status">
      <CircleAlert :size="17" aria-hidden="true"/>
      {{ t('Studio could not match the Job records to this plan and delivery.',
        'O Studio não conseguiu vincular os registros dos Jobs a este plano e à entrega.') }}
    </p>
    <template v-else>
      <p v-if="originalChecksPassed(status)" role="status">
        {{ t('The original version passed every linked check. No change was proposed.',
          'A versão original passou em todos os testes vinculados. Nenhuma alteração foi proposta.') }}
      </p>
      <p v-else-if="failed" class="agent-warning" role="status">
        <CircleAlert :size="17" aria-hidden="true"/>
        {{ jobs.length ? t('Execution failed. These records may be incomplete.',
          'A execução falhou. Os registros podem estar incompletos.') :
          t('Execution failed without a Job record.', 'A execução falhou sem registro de Job.') }}
      </p>
      <p v-else-if="!jobs.length">{{ t('No Job records available.', 'Não há registros de Jobs disponíveis.') }}</p>
      <ol v-if="jobs.length">
        <li v-for="(job,index) in jobs" :key="index">
          <component :is="job.version==='agent' ? (document ? FileText : Bot) : FlaskConical" :size="18" aria-hidden="true"/>
          <div>
            <b>{{ labels[job.version] }}</b>
            <small>{{ job.version==='agent' ? t('Agent Job','Job do agente') : 'Python unittest' }}</small>
          </div>
          <span v-if="job.started || job.finished">{{ time(job.started) }} → {{ time(job.finished) }}</span>
          <span v-else>{{ t('Times unavailable','Horários indisponíveis') }}</span>
          <span v-if="running && job.cleaned==null">{{ t('Awaiting result','Aguardando resultado') }}</span>
          <span v-else :class="{ pending:job.cleaned!==true }">{{ job.cleaned===true ?
            t('Job and Pod removed','Job e Pod removidos') : t('Removal unconfirmed','Remoção sem confirmação') }}</span>
        </li>
      </ol>
      <p v-if="failed && receipt?.modelAttempted===false">{{ t('No model request attempt was recorded.',
        'Não há registro de tentativa de chamada ao modelo.') }}</p>
      <p v-else-if="failed && receipt?.modelAttempted===true">{{ t('Codex CLI may have sent the model request. Completion is unconfirmed. Charges may apply.',
        'A Codex CLI pode ter enviado o pedido ao modelo. A conclusão não foi confirmada. Pode haver cobrança.') }}</p>
      <p v-else-if="failed">{{ t('The record does not say whether the model was called.',
        'O registro não informa se houve chamada ao modelo.') }}</p>
      <p v-else>{{ t('The operator’s Codex CLI handles the model request. Codex credentials stay outside the cluster.',
        'A Codex CLI do operador faz a chamada ao modelo. As credenciais do Codex ficam fora do cluster.') }}</p>
    </template>
  </section>
</template>

<style scoped>
.agent-execution { min-width:0; margin:0 0 18px; padding:16px 18px; border-radius:14px;
  background:var(--subtle); overflow-wrap:anywhere; font-size:.92rem; line-height:1.45; container-type:inline-size }
.agent-execution .agent-target,.agent-target strong,.agent-execution .agent-warning {
  display:flex; align-items:center; gap:9px }
.agent-target { flex-wrap:wrap; column-gap:18px }
.agent-target strong,.agent-execution li svg { color:var(--accent) }
.agent-execution svg { flex:none }
.agent-execution :is(p,span,small) { color:var(--muted); font-size:.89rem }
.agent-execution b { color:var(--ink); font-weight:630 }
.agent-execution p { margin:10px 0 0; line-height:1.5 }
.agent-execution ol { list-style:none; padding:0; margin:12px 0; border-top:1px solid var(--line) }
.agent-execution li { display:grid; grid-template-columns:auto 1.1fr 1fr 1fr; align-items:center; gap:5px 12px;
  border-bottom:1px solid var(--line); padding:10px 0 }
.agent-execution small { display:block; font-size:.84rem }
.agent-execution .pending,.agent-execution .agent-warning { color:var(--warning) }
@container (max-width:34rem) {
  .agent-execution li { grid-template-columns:auto minmax(0,1fr) }
  .agent-execution li span { grid-column:2 }
  .agent-target strong { width:100% }
}
</style>
