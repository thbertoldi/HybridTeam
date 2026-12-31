<script setup>
import { computed } from 'vue'
import { ArrowUpRight, CircleAlert, CircleCheck, Wrench } from 'lucide-vue-next'
import { catalogLink, taskPhase, validSourceRevision } from './shared.js'
import { t } from './locale.js'

const props = defineProps({ task: { type: Object, required: true } })
const plan = computed(() => props.task.status?.plan || {})
const phase = computed(() => taskPhase(props.task))
const components = category => (plan.value.components || []).filter(c => c.category === category)
const tools = computed(() => components('Tool'))
const blocked = computed(() => phase.value === 'Blocked' || plan.value.ready === false)
const access = computed(() => plan.value.destinationAccess || {})

function accessReview(permission, destination) {
  const { method, subject, resource, verbs } = access.value
  if (method !== 'LocalSubjectAccessReview' || !subject || !resource || !verbs) return
  if (permission && (permission.subject !== subject || permission.resourceName !== resource ||
    permission.resource !== 'configmaps' || permission.verb !== 'get' ||
    destination !== permission.namespace + '/' + resource)) return
  const actions = ['get', 'patch', 'update', 'delete']
  const list = test => actions.filter(k => test(verbs[k])).join(', ').toUpperCase()
  return [
    { label: t('Allowed', 'Permitido'), values: list(v => v === true) },
    { label: t('Denied', 'Negado'), values: list(v => v === false) },
    { label: t('Unverified', 'Sem confirmação'), values: list(v => typeof v !== 'boolean') },
  ].filter(group => group.values)
}

function selectedRecord(settings) {
  const record = props.task.spec.requirements?.record
  if (plan.value.source !== 'project' || !record || !settings.destination) return
  const sources = components('KnowledgeSource').filter(c =>
    c.settings?.resource === settings.destination && c.settings.record === record)
  return sources.length === 1 ? sources[0] : null
}

// A runtime binding describes a configuration check, even when no call followed.
function serverReview(tool) {
  const ref = tool.reference?.match(/^k8s:\/\/[^/]+\/[^/]+\/namespaces\/([\w.-]+)\/remotemcpservers\/([\w.-]+)$/)
  const declared = ref && ref[1] + '/' + ref[2]
  const { executionId, run, effectStatus } = props.task.status
  const terminal = ['Succeeded', 'Failed'].includes(phase.value) && effectStatus === 'receipt-recorded' &&
    executionId && executionId === run?.executionId
  const servers = runtime => (runtime?.bindings || []).filter(b => b.kind === 'RemoteMCPServer')
  const planned = servers(plan.value.runtimeBinding)
  const received = terminal ? servers(run) : []
  if (!planned.length && !received.length) return { name: declared }
  const [binding] = planned
  if (planned.length !== 1 || !binding.namespace || !binding.name || !binding.uid ||
      !Number.isInteger(binding.generation) || binding.generation < 1 || binding.operation !== tool.settings?.operation)
    return { name: declared, conflict: true }
  const name = binding.namespace + '/' + binding.name
  const keys = ['namespace', 'name', 'uid', 'generation', 'operation']
  const conflict = (declared && name !== declared) || (terminal &&
    (received.length !== 1 || keys.some(k => binding[k] !== received[0][k])))
  return { name, binding, conflict, matched: terminal && !conflict }
}

// The workspace ties a read to the requested record, source and completed call.
// Only attribute that read to the selected tool when the identity and both
// destination probes belong to that same receipt.
function confirmedRead(settings, permission, source) {
  const { status, deliveryReview } = props.task
  const { executionId, run } = status
  if (tools.value.length !== 1 || settings.operation !== 'read_ci_report' || !source ||
      !['Succeeded', 'Failed'].includes(phase.value) || status.effectStatus !== 'receipt-recorded' ||
      !executionId || run?.executionId !== executionId || !permission?.subject ||
      permission.verb !== 'get' || permission.resource !== 'configmaps' ||
      settings.destination !== permission.namespace + '/' + permission.resourceName ||
      deliveryReview?.unavailable || !validSourceRevision(deliveryReview?.digest)) return
  return deliveryReview.inputs?.find(input => {
    if (input.role !== 'read' || input.entry !== source.name || !input.call || !input.receipt ||
        !input.uid || !validSourceRevision(input.sha256)) return false
    const calls = run.toolCalls?.filter(c => c.id === input.call)
    if (calls?.length !== 1 || calls[0].pending || !calls[0].name?.endsWith(settings.operation)) return false
    const events = (run.evidence || []).filter(e => e.receiptId === input.receipt && e.toolCallId === input.call &&
      e.namespace === permission.namespace && e.identity === permission.subject && e.uid === input.uid &&
      e.modelChoice?.executionId === executionId)
    const denied = (operation, resource) => events.some(e => e.operation === operation && e.resource === resource &&
      e.outcome === 'Denied' && e.httpStatus === 403 && (operation !== 'PATCH dry-run' || e.unchanged === true))
    return events.length === 3 && events.some(e => e.operation === settings.operation && e.resource === permission.resourceName &&
      e.outcome === 'Allowed' && e.httpStatus === 200 && e.sha256 === input.sha256) &&
      denied('PATCH dry-run', permission.resourceName) && denied('GET outside grant', permission.resourceName + '-restricted')
  })
}

function observation(settings, permission, source, server) {
  if (phase.value === 'Processing') return { text: t('Updating plan…', 'Atualizando o plano…') }
  if (blocked.value) return { warning: true, text: t('Plan blocked. Review the configuration.', 'Plano bloqueado. Revise a configuração.') }
  if (phase.value === 'Planned') return { text: t('Selected in plan · Awaiting execution', 'Selecionada no plano · Aguarda execução') }
  if (phase.value === 'Queued') return { text: t('Waiting for an execution slot', 'Aguardando uma vaga para executar') }
  if (phase.value === 'Running') return { text: t('Awaiting destination receipt', 'Aguardando recibo do destino') }
  const { run, executionId, effectStatus } = props.task.status
  if (effectStatus === 'unknown' || !executionId || run?.executionId !== executionId)
    return { warning: true, text: t('Outcome unknown. Check the destination.', 'Resultado incerto. Confira o destino.') }
  if (server.conflict)
    return { warning: true, text: t('Use unconfirmed for this server.', 'Uso sem confirmação para este servidor.') }
  const read = confirmedRead(settings, permission, source)
  if (read) return { read, text: t('Read confirmed · HTTP 200', 'Leitura confirmada · HTTP 200') }
  if (run.toolCalls?.length === 0) return { text: t('No calls recorded', 'Nenhuma chamada registrada') }
  return { warning: true, text: t('Use unconfirmed. No matching receipt.', 'Uso sem confirmação. Falta um recibo correspondente.') }
}

const rows = computed(() => tools.value.map(tool => {
  const settings = tool.settings || {}
  const grants = components('Permission').filter(c => c.name === settings.requiredGrant)
  const grant = grants.length === 1 ? grants[0] : null
  const permission = grant?.settings
  const source = selectedRecord(settings)
  const server = serverReview(tool)
  return {
    tool, settings, grant, permission, source, server,
    review: permission && accessReview(permission, settings.destination),
    observation: observation(settings, permission, source, server),
  }
}))
// The planner omits the tool and grant when the destination review fails.
const rejected = computed(() => !rows.value.length && blocked.value && plan.value.source === 'project')
const rejectedReview = computed(() => rejected.value && accessReview())
</script>

<template>
  <section v-if="rows.length || rejected" class="panel task-tools" aria-labelledby="task-tools-title">
    <div class="section-header">
      <h2 id="task-tools-title">{{ t('Tool access', 'Acesso a ferramentas') }}</h2>
      <Wrench :size="20" aria-hidden="true" />
    </div>
    <template v-if="rejected">
      <p class="signal warning"><CircleAlert :size="17" aria-hidden="true" />
        {{ t('Plan blocked · No tool selected', 'Plano bloqueado · Nenhuma ferramenta selecionada') }}
      </p>
      <p>{{ t('Check the record and grant. GET must be allowed and PATCH, UPDATE and DELETE denied.',
        'Confira o registro e a permissão. O destino deve permitir GET e negar PATCH, UPDATE e DELETE.') }}</p>
      <dl v-if="rejectedReview">
        <dt>{{ t('Resource checked', 'Recurso verificado') }}</dt><dd>{{ access.resource }}</dd>
        <dt>{{ t('Identity', 'Identidade') }}</dt><dd>{{ access.subject }}</dd>
        <template v-for="group in rejectedReview" :key="group.label">
          <dt>{{ group.label }}</dt><dd>{{ group.values }}</dd>
        </template>
      </dl>
    </template>
    <article v-for="{ tool, settings, server, source, grant, permission, review, observation } in rows" :key="tool.name">
      <h3><a :href="catalogLink(tool.name)">{{ tool.displayName || tool.name }} <ArrowUpRight :size="14" aria-hidden="true" /></a></h3>
      <code>{{ settings.operation || t('Operation missing', 'Operação ausente') }}</code>
      <dl>
        <dt>{{ server.binding ? t('MCP server checked at planning', 'Servidor MCP verificado no plano') : t('MCP declared in plan', 'MCP declarado no plano') }}</dt>
        <dd v-if="server.name || !settings.gateway">
          <template v-if="server.name">{{ server.name }}</template>
          <span v-else class="warning">{{ t('Not specified', 'Não informado') }}</span>
          <small v-if="server.binding">{{ t('Generation', 'Geração') }} {{ server.binding.generation }}
            <template v-if="server.matched"> · {{ t('Same at dispatch', 'Conferida no envio') }}</template>
          </small>
        </dd>
        <dd v-if="settings.gateway"><a :href="catalogLink(settings.gateway)">{{ settings.gateway }} <ArrowUpRight :size="13" aria-hidden="true" /></a></dd>
        <dd v-if="server.conflict" class="warning">{{ t('MCP bindings are inconsistent or incomplete.', 'Os vínculos do MCP divergem ou estão incompletos.') }}</dd>
        <dt>{{ t('Destination', 'Destino') }}</dt>
        <dd>{{ settings.destination || t('Not specified', 'Não informado') }}</dd>
        <dd v-if="source"><a :href="catalogLink(source.name)">{{ source.settings.record }} <ArrowUpRight :size="13" aria-hidden="true" /></a></dd>
        <dt>{{ t('Required permission', 'Permissão necessária') }}</dt>
        <dd v-if="grant"><a :href="catalogLink(grant.name)">{{ grant.displayName || grant.name }} <ArrowUpRight :size="13" aria-hidden="true" /></a>
          <span v-if="grant.version"> · {{ grant.version }}</span>
          <div v-if="review">{{ t('Read this ConfigMap (GET)', 'Ler este ConfigMap (GET)') }}</div>
          <div v-else-if="permission">{{ permission.verb?.toUpperCase() }} {{ permission.resource }}</div>
        </dd>
        <dd v-else class="warning">{{ settings.requiredGrant }} {{ t('Missing from plan', 'Ausente no plano') }}</dd>
      </dl>
      <details v-if="permission">
        <summary>{{ t('Identity and access checks', 'Identidade e verificações') }}</summary>
        <dl>
          <template v-if="server.binding">
            <dt>{{ t('Planned MCP server UID', 'UID do servidor MCP no plano') }}</dt>
            <dd>{{ server.binding.uid }}</dd>
          </template>
          <dt>{{ t('Connector identity', 'Identidade do conector') }}</dt>
          <dd>{{ permission.subject || '—' }}</dd>
          <dt>{{ t('Permission target', 'Destino da permissão') }}</dt>
          <dd>{{ permission.namespace }}/{{ permission.resourceName }}</dd>
          <template v-for="group in review" :key="group.label">
            <dt>{{ group.label }}</dt><dd>{{ group.values }}</dd>
          </template>
        </dl>
        <small v-if="review">LocalSubjectAccessReview · {{ t('at planning time', 'na revisão do plano') }}</small>
      </details>
      <p v-if="grant && !review" class="warning">{{ t('No matching access check in this plan.', 'O plano não registra uma verificação de acesso correspondente.') }}</p>
      <p class="signal" role="status" :class="{ warning: observation.warning, confirmed: observation.read }">
        <CircleCheck v-if="observation.read" :size="17" aria-hidden="true" />
        <CircleAlert v-else-if="observation.warning" :size="17" aria-hidden="true" />
        {{ observation.text }}
      </p>
      <p v-if="observation.read">{{ t('The destination denied both tests (403) — simulated PATCH and GET on another record.',
        'O destino negou os dois testes (403) — PATCH simulado e GET em outro registro.') }}</p>
    </article>
  </section>
</template>

<style scoped>
.task-tools { overflow-wrap: anywhere; font-size: .9rem; line-height: 1.45 }
article + article { border-top: 1px solid var(--line); padding-top: 16px; margin-top: 16px }
h3 { margin: 0 0 3px }
code, dt, small, p { color: var(--muted) }
code { font-size: .84rem }
dt { margin-top: 10px; font-size: .8rem }
dd { margin: 0; font-weight: 550 }
summary { color: var(--accent); padding: 4px 0 }
small { display: block; font-size: .79rem; margin-top: 8px }
dd small { margin-top: 2px; font-weight: 450 }
p { margin-top: 8px }
.signal { display: flex; align-items: baseline; gap: 7px; background: var(--subtle); border-radius: 9px; padding: 10px 12px; font-weight: 620; font-size: .87rem }
.signal svg { align-self: flex-start; margin-top: 2px }
.signal.confirmed { color: var(--success); background: var(--success-soft) }
.signal.warning { background: var(--warning-soft) }
.task-tools .warning { color: var(--warning) }
</style>
