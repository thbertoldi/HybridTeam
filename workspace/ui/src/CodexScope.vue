<script setup>
import { computed } from 'vue'
import {
  BookOpen, ChevronDown, ClipboardCheck, Cpu, FileCode2, FileText, Fingerprint,
  FlaskConical, LoaderCircle, Play, Send, Server, ShieldCheck,
} from 'lucide-vue-next'
import { fieldValue } from './CatalogFields.js'
import { t } from './locale.js'
import { validSourceRevision } from './shared.js'

const props = defineProps({
  plan: Object, direct: Boolean, allowed: Boolean, enabled: Boolean, busy: Boolean, dirty: Boolean, sending: Boolean,
  scopeState: String, canRestore: Boolean, projectTest: String,
})
defineEmits(['run','inspect','restore'])

const files = computed(() => props.plan.sourceFiles || [])
const cluster = computed(() => props.plan.kubernetes)
const dependencies = computed(() => props.plan.check?.dependencies || [])
const validLimit = seconds => Number.isInteger(seconds) && seconds > 0
const destinationReady = computed(() => !cluster.value || (
  cluster.value.target && cluster.value.namespace && cluster.value.image && validLimit(cluster.value.deadlineSeconds) &&
  validSourceRevision(cluster.value.destinationSha256) && validSourceRevision(cluster.value.workerSha256) &&
  (props.direct || (props.plan.agent === 'codex-patch-author' && validLimit(cluster.value.checkDeadlineSeconds) &&
    dependencies.value.every(file => file.path && validSourceRevision(file.sha256))))))
const scoped = computed(() => props.plan.deliveryProtocol === 'studio-delivery-v1')
const model = computed(() => props.plan.components?.find(c => c.category === 'Model'))
const coverage = computed(() => Object.entries(props.plan.check?.coverage || {}))
const manual = computed(() => coverage.value.filter(([,group]) => !group).map(([id]) => id))
const requested = computed(() => model.value?.settings?.requestedModel || model.value?.displayName || model.value?.version)
const skills = computed(() => props.plan.components?.filter(c => c.category === 'Skill') || [])
const complete = computed(() => destinationReady.value && validSourceRevision(props.plan.fingerprint) && !!requested.value &&
  (!props.plan.memoryReference || validSourceRevision(props.plan.memoryReference.digest)) &&
  (props.direct ? props.plan.agent === 'codex-document-author' :
    /^[a-f0-9]{40}$/.test(props.plan.baseCommit) && (scoped.value ? files.value.length > 0 : files.value.length === 1) &&
    files.value.every(f => f.path && validSourceRevision(f.sha256)) &&
    props.plan.check?.module && validSourceRevision(props.plan.check.sha256)))
const canRun = computed(() => props.enabled && props.allowed && props.plan.ready === true)

// The contract lists optional document material only when it is part of the prompt.
const inputs = computed(() => {
  if (cluster.value && !props.direct) return t(
    'The request, confirmed brief, skill instructions and complete source files at the planned Git revision.',
    'O pedido, o escopo confirmado, as instruções das habilidades e os arquivos completos na revisão prevista do Git.',
  )
  if (scoped.value) return t(
    'Request, confirmed criteria, skills and the complete files below at the same Git revision.',
    'Pedido, critérios confirmados, habilidades e os arquivos abaixo na mesma revisão do Git.',
  )
  if (!props.direct) return t(
    'Request, confirmed brief, skill instructions and the full file with its Git revision.',
    'Pedido, definição da tarefa, instruções das habilidades e arquivo completo com a revisão Git.',
  )
  const sources = props.plan.deliveryContract?.inputs
  if (!sources) return t('Request, confirmed brief and any supplied material.', 'Pedido, definição da tarefa e material de referência, se houver.')
  return sources.some(input => input.source === 'requirements.materials')
    ? t('Request, confirmed brief and supplied material.', 'Pedido, definição da tarefa e material de referência.')
    : t('Request and confirmed brief.', 'Pedido e definição da tarefa.')
})
const details = computed(() => {
  const { origin, baseCommit, check, fingerprint, promptSha256 } = props.plan
  const internal = origin?.kind === 'project'
  return [
    [t('Source project', 'Projeto de origem'), origin?.project],
    [internal ? t('Project revision','Revisão do projeto') :
      origin?.kind === 'commit' ? t('Imported commit', 'Commit importado') : t('Imported issue', 'Issue importada'), origin?.key],
    [t('Source URL', 'URL de origem'), origin?.url],
    [internal ? t('Request fingerprint','Identificador do pedido') : t('Import revision', 'Revisão importada'), origin?.revision],
    [t('Git base commit', 'Commit base do Git'), !props.direct && !internal && baseCommit],
    ...files.value.map(f => [t('File SHA-256', 'SHA-256 do arquivo') + ' · ' + f.path, f.sha256]),
    ...dependencies.value.map(f => [(cluster.value ? t('Test dependency', 'Dependência de teste') :
      t('Local only', 'Apenas local')) + ' · ' + f.path, f.sha256]),
    [t('Test SHA-256', 'SHA-256 do teste'), !props.direct && check?.sha256],
    [t('Prompt SHA-256', 'SHA-256 da mensagem'), promptSha256],
    [t('Plan fingerprint', 'Identificador do plano'), fingerprint],
  ].filter(([, value]) => value)
})
</script>

<template>
  <section class="scope" id="codex-scope" tabindex="-1" aria-labelledby="scope-title">
    <header>
      <h2 id="scope-title">
        <span class="plan-icon"><component :is="direct ? FileText : FileCode2" :size="22" aria-hidden="true" /></span>
        {{ direct ? t('Document plan', 'Plano do documento') : t('Code change plan', 'Plano de alteração') }}
      </h2>
      <div class="model" id="scope-model">
        <span><Cpu :size="17" aria-hidden="true" />{{ t('Requested model', 'Modelo solicitado') }}</span>
        <strong>{{ requested || t('Unavailable', 'Indisponível') }}</strong>
        <span v-if="model?.settings?.effort">{{ t('Effort', 'Esforço') }} · {{ fieldValue('effort', model.settings.effort) }}</span>
      </div>
    </header>

    <div v-if="cluster" id="scope-destination" class="destination">
      <strong><Server :size="19" aria-hidden="true"/>{{ direct ? t('Document author', 'Autor de documentos') : t('Code agent','Agente de código') }} · Kubernetes</strong>
      <span>Cluster <b>{{ cluster.target || '—' }}</b></span>
      <span>Namespace <b>{{ cluster.namespace || '—' }}</b></span>
    </div>

    <div class="scope-columns" :class="{ remote: cluster }">
      <div id="scope-inputs">
        <h3><Send :size="18" aria-hidden="true" />{{ cluster ? t('What the model receives','O que vai para o modelo') :
          t('What Codex will receive', 'O que vai para o Codex') }}</h3>
        <p>{{ inputs }}</p>
        <strong v-if="cluster && !direct">{{ t('Source files','Arquivos de código') }} · {{ files.length }}</strong>
        <template v-else><strong v-for="file in files" :key="file.path">{{ file.path }}</strong></template>
        <strong v-if="!direct && !files.length">{{ t('File unavailable', 'Arquivo indisponível') }}</strong>
        <p v-if="cluster && !direct">{{ t('The test module and its dependencies stay out of the model request.',
          'O módulo de teste e suas dependências ficam fora da chamada ao modelo.') }}</p>
        <p v-if="plan.memoryReference" class="selected-ref">
          <BookOpen :size="16" aria-hidden="true" />
          <span>{{ cluster ? t('Full reference','Referência completa') : t('Reference', 'Referência') }} · {{ plan.memoryReference.title }} · R{{ plan.memoryReference.revision }}</span>
        </p>
      </div>
      <div :id="cluster ? 'scope-cluster' : undefined">
        <h3>
          <component :is="direct ? ClipboardCheck : FlaskConical" :size="19" aria-hidden="true" />
          {{ cluster ? t('What Kubernetes receives', 'O que vai para o Kubernetes') :
            direct ? t('Local checks', 'Verificações locais') : t('Local regression test', 'Teste de regressão local') }}
        </h3>
        <p v-if="cluster">{{ t('The same inputs, all materials in the plan, the model response and the delivery.',
          'Os mesmos dados, todos os materiais do plano, a resposta do modelo e a entrega.') }}</p>
        <p v-if="cluster && direct">{{ t('One Job prepares the document. Studio checks the inputs, format and saved copy. You review the content.',
          'Um Job prepara o documento. O Studio confere os dados, o formato e a cópia salva. Você avalia o conteúdo.') }}</p>
        <p v-else-if="direct">{{ t(
          'The operator checks inputs, format and the saved copy. You review the content.',
          'O operador confere os insumos, o formato e a cópia salva. Você avalia o conteúdo.',
        ) }}</p>
        <template v-else>
          <template v-if="cluster">
            <strong v-if="plan.checkAuthor==='operator'">{{ t('Owner’s test · Python unittest','Teste do responsável · Python unittest') }}</strong>
            <strong v-else-if="plan.projectCheck">{{ t('Generated test · Python unittest','Teste gerado · Python unittest') }}</strong>
            <strong v-else>{{ t('Test module','Módulo de teste') }} · {{ plan.check?.module || '—' }}</strong>
            <p>{{ t('Test dependencies','Dependências de teste') }} · {{ dependencies.length }}</p>
            <p>{{ t('One Job runs the agent. Two separate Jobs run Python unittest on the original and the proposal.',
              'Um Job executa o agente. Outros dois Jobs executam o Python unittest, um no original e outro na proposta.') }}</p>
          </template>
          <p v-else-if="scoped">{{ t('The agent explains the change with a diagram. The Studio checks each criterion against both versions in isolation.',
            'O agente explica a alteração com um diagrama. O Studio verifica cada critério nas duas versões em ambiente isolado.') }}</p>
          <p v-else>{{ t(
            'The test must fail on the original and pass on the proposal. Both runs are isolated.',
            'O teste deve falhar no original e passar na proposta. As duas execuções são isoladas.',
          ) }}</p>
          <div v-if="coverage.length" class="check-coverage">
            <p>{{ t('Automated checks','Verificações automáticas') }} · {{ coverage.length - manual.length }} / {{ coverage.length }}</p>
            <p v-if="manual.length" role="status">{{ t('Requires human review','Exige revisão humana') }} · {{ manual.join(', ') }}</p>
          </div>
          <strong v-if="!cluster">{{ plan.check?.module || t('Test unavailable', 'Teste indisponível') }}</strong>
        </template>
      </div>
    </div>

    <details v-if="projectTest" :key="'test-'+plan.projectCheck" class="cluster-settings">
      <summary><FlaskConical :size="18" aria-hidden="true"/>{{ t('Test in this plan','Teste deste plano') }}
        <ChevronDown class="chevron" :size="17" aria-hidden="true"/></summary>
      <pre tabindex="0">{{ projectTest }}</pre>
    </details>
    <details v-if="cluster" :key="'jobs-'+plan.fingerprint" class="cluster-settings">
      <summary>
        <Server :size="18" aria-hidden="true"/>{{ direct ? t('Job settings','Configuração do Job') :
          t('Files and Job settings','Arquivos e configuração dos Jobs') }}
        <ChevronDown class="chevron" :size="17" aria-hidden="true"/>
      </summary>
      <dl>
        <template v-if="files.length">
          <dt>{{ t('Model and cluster','Modelo e cluster') }}</dt>
          <dd><div v-for="file in files" :key="file.path">{{ file.path }}</div></dd>
        </template>
        <template v-if="!direct">
          <dt>{{ t('Only for testing in Kubernetes','Só para testes no Kubernetes') }}</dt>
          <dd>{{ plan.check?.module }}<div v-for="file in dependencies" :key="file.path">{{ file.path }}</div></dd>
          <dt>{{ t('Time limit per test Job','Limite por Job de teste') }}</dt><dd>{{ cluster.checkDeadlineSeconds }} s</dd>
        </template>
        <dt>{{ t('Agent time limit','Limite do agente') }}</dt><dd>{{ cluster.deadlineSeconds }} s</dd>
        <template v-if="cluster.runtimeClassName"><dt>RuntimeClass</dt><dd>{{ cluster.runtimeClassName }}</dd></template>
      </dl>
    </details>
    <details :key="plan.fingerprint">
      <summary>
        <Fingerprint :size="18" aria-hidden="true" />{{ t('Technical details', 'Detalhes técnicos') }}
        <ChevronDown class="chevron" :size="17" aria-hidden="true" />
      </summary>
      <dl>
        <template v-if="!direct && skills.length">
          <dt>{{ t('Skills', 'Habilidades') }}</dt>
          <dd>{{ skills.map(s => [s.displayName || s.name, s.version].join(' · ')).join(', ') }}</dd>
        </template>
        <template v-for="[label, value] in details" :key="label">
          <dt>{{ label }}</dt><dd><code>{{ value }}</code></dd>
        </template>
      </dl>
    </details>

    <footer>
      <div class="decision">
        <ShieldCheck :size="20" aria-hidden="true" />
        <div id="dispatch-effect">
          <p v-if="coverage.length && coverage.length === manual.length" class="problem" role="alert">
            {{ t('No criterion matches a check authorized for this profile. Link a test or choose a different executor.',
              'Nenhum critério corresponde a um teste autorizado para este perfil. Vincule um teste ou escolha outro executor.') }}
          </p>
          <p v-else-if="!complete || plan.ready !== true" class="problem" role="alert">
            {{ t('The plan is incomplete. Rebuild it before running.', 'O plano está incompleto. Atualize o plano antes de executar.') }}
          </p>
          <p v-else-if="!enabled" role="status">{{ t(
            'This pilot has no available run allowance. You can still review the plan.',
            'Não há execução disponível no piloto. Você ainda pode consultar o plano.',
          ) }}</p>
          <p v-else-if="!allowed">{{ t('You have read-only access to this plan.', 'Você pode apenas consultar este plano.') }}</p>
          <p v-else-if="scopeState==='loading'" role="status">{{ t('Checking the latest test proposal…','Conferindo a proposta de teste…') }}</p>
          <p v-else-if="scopeState==='running'" role="status">{{ t('Wait for the test designer before updating this plan.',
            'Aguarde a conclusão do agente de testes antes de atualizar o plano.') }}</p>
          <template v-else-if="dirty && scopeState">
            <p role="status">{{ t('The latest checks and brief must match this plan before you can run it.',
              'As últimas verificações e a definição da tarefa precisam corresponder ao plano antes da execução.') }}</p>
            <button type="button" class="text-btn" :disabled="busy" @click="$emit('inspect')">{{ t('Review files and checks','Revisar arquivos e verificações') }}</button>
            <button v-if="canRestore" type="button" class="text-btn" :disabled="busy" @click="$emit('restore')">{{ t('Discard edits','Descartar edições') }}</button>
          </template>
          <p v-else-if="dirty" role="status">{{ t(
            'Rebuild the plan to include your changes before running.',
            'Atualize o plano para incluir suas alterações antes de executar.',
          ) }}</p>
          <p v-else-if="cluster">{{ t('Authorize this plan in', 'Autorize este plano em') }}
            <strong>{{ cluster.target }} / {{ cluster.namespace }}</strong>
            {{ t('and one potentially billable model request through the operator’s Codex CLI.',
              'e uma chamada ao modelo pela Codex CLI do operador. Pode haver cobrança.') }}</p>
          <p v-else>{{ t(
            'Running authorizes one Codex call using the local operator account.',
            'Ao executar, você autoriza uma única chamada ao Codex pela conta do operador local.',
          ) }}</p>
          <p v-if="cluster" class="limit">{{ t('Codex credentials stay outside the cluster. This run cannot write to the repository.',
            'As credenciais do Codex ficam fora do cluster. A execução não pode gravar no repositório.') }}</p>
          <p v-else class="limit">{{ direct
            ? t('No tools or repository access. The document stays in this task for review.',
              'Sem ferramentas nem acesso ao repositório. O documento fica na tarefa para sua revisão.')
            : t('Codex proposes a change without tools. Your working tree stays unchanged.',
              'O Codex propõe a alteração sem usar ferramentas. Seus arquivos permanecem intactos.') }}</p>
        </div>
      </div>
      <button v-if="canRun" :key="plan.fingerprint" class="btn primary" type="button"
        :aria-busy="sending" :aria-describedby="cluster ? 'dispatch-effect scope-destination scope-inputs scope-cluster scope-model' :
          'dispatch-effect scope-inputs scope-model'"
        :disabled="busy || sending || dirty || !complete" @click="$emit('run', plan.fingerprint)">
        <LoaderCircle v-if="sending" :size="17" class="spinner" aria-hidden="true" />
        <Play v-else :size="17" aria-hidden="true" />
        {{ cluster ? (sending ? t('Submitting plan…','Enviando plano…') : t('Run on Kubernetes','Executar no Kubernetes')) :
          sending ? t('Sending to Codex…', 'Enviando ao Codex…') : t('Run with Codex', 'Executar com Codex') }}
      </button>
    </footer>
  </section>
</template>

<style scoped>
.scope {
  container-type: inline-size;
  background: var(--surface);
  color: var(--ink);
  border: 1px solid var(--line);
  border-radius: var(--radius);
  box-shadow: var(--shadow);
  padding: clamp(16px, 2vw, 25px);
  margin-bottom: 20px;
  scroll-margin-top: 1rem;
  overflow-wrap: anywhere;
  font-size: .94rem;
  line-height: 1.5;
}
.scope :is(header, h2, h3, summary, footer, .model, .model span, .selected-ref, .decision) {
  display: flex;
  align-items: center;
  gap: 8px;
}
.scope :is(header, footer) { justify-content: space-between; flex-wrap: wrap; gap: 16px }
.scope h2 { gap: 12px; font-size: 1.25rem }
.plan-icon {
  display: grid;
  place-items: center;
  background: var(--accent-soft);
  color: var(--accent);
  flex: none;
  width: 42px;
  height: 42px;
  border-radius: 13px;
}
.scope .model { flex-wrap: wrap; gap: 4px 12px; color: var(--muted); font-size: .875rem }
.model strong { color: var(--ink); font-size: .94rem }
.destination {
  display:flex;align-items:center;flex-wrap:wrap;gap:6px 18px;background:var(--subtle);
  border-radius:12px;padding:13px 16px;margin-top:18px;font-size:.94rem;
}
.destination strong { display:flex;align-items:center;gap:8px }
.destination svg { color:var(--accent);flex:none }
.destination span { color:var(--muted) }
.destination b { color:var(--ink);font-weight:610;margin-left:3px }
.scope .remote { margin-top:0;border-top:0 }
.scope details.cluster-settings { margin-bottom:0 }
.cluster-settings pre { background:var(--subtle); border-radius:10px; padding:12px; margin:0 }
.decision .text-btn { min-height:44px; margin-right:14px; text-align:left; white-space:normal }
.scope-columns {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 7px 22px;
  border-block: 1px solid var(--line);
  padding-block: 18px;
  margin-top: 18px;
}
.scope-columns > div { display: grid; align-content: start; gap: 7px }
.scope-columns > div + div { border-left: 1px solid var(--line); padding-left: 22px }
.scope h3 { font-size: 1rem; letter-spacing: -.015em }
.scope-columns svg, .scope .model svg { color: var(--accent) }
.scope-columns > div + div svg, .decision > svg { color: var(--success) }
.scope-columns p, .limit, .scope dt { color: var(--muted) }
.scope-columns strong { font-size: .91rem; font-weight: 630 }
.scope .selected-ref { align-items: baseline; color: var(--ink); font-size: .9rem }
.scope details { margin: 2px 0 12px; font-size: .9rem }
.scope summary { min-height: 44px; width: fit-content; color: var(--accent); list-style: none; border-radius: 8px }
.scope summary::-webkit-details-marker { display: none }
.scope summary:hover { text-decoration: underline; text-underline-offset: .2em }
details[open] .chevron { transform: scaleY(-1) }
.scope dl {
  display: grid;
  grid-template-columns: minmax(9rem, auto) minmax(0, 1fr);
  gap: 10px 18px;
  background: var(--subtle);
  border-radius: 12px;
  padding: 14px;
}
.scope dt { font-weight: 600 }
.scope dd { margin: 0 }
.scope code { font-size: .84rem; white-space: normal }
.scope footer { border-radius: 14px; padding: 16px; background: color-mix(in srgb, var(--accent-soft) 60%, var(--surface)) }
.scope .decision { flex: 1 1 24rem; align-items: flex-start; gap: 10px; font-weight: 590 }
.decision > svg { margin-top: 2px }
.scope .problem { color: var(--danger) }
.limit { margin-top: 3px; font-size: .88rem; font-weight: 450 }
.scope .btn { min-height: 46px; font-size: .94rem; border-radius: 12px }
@container (width > 43rem) {
  .scope-columns:not(.remote):has(strong) > div { grid-row: span 3; grid-template-rows: subgrid }
  .scope-columns:not(.remote):has(strong):has(.selected-ref) > div { grid-row: span 4 }
}
@container (max-width: 43rem) {
  .scope-columns { grid-template-columns: 1fr; gap: 16px }
  .scope-columns > div + div { border: 0; padding-left: 0 }
  .scope .btn { width: 100%; white-space:normal }
  .scope dl { grid-template-columns: minmax(0, 1fr); gap: 3px }
  .scope dt:not(:first-child) { margin-top: 9px }
}
@container (max-width: 24rem) {
  .scope .model { gap: 2px 10px }
  .model span:first-child { width: 100% }
  .scope footer { padding: 12px }
  .decision > svg { display: none }
}
@media (prefers-reduced-motion: no-preference) {
  .chevron { transition: transform .15s }
  .spinner { animation: spin .9s linear infinite }
  @keyframes spin { to { transform: rotate(360deg) } }
}
</style>
