<script setup>
import ExperienceSearch from './ExperienceSearch.vue'
import { ref, onMounted, computed, nextTick, watchEffect } from 'vue'
import {
  ArrowRight,
  ChartNoAxesColumn,
  ChevronRight,
  CodeXml,
  FileCheck2,
  FileText,
  FlaskConical,
  Layers3,
  MessageSquareText,
  Paperclip,
  RotateCw,
  Search,
  SquarePen,
  Plus,
  X,
  GitPullRequest,
  ClipboardCheck,
} from 'lucide-vue-next'
import { api, useAction, when, taskTitle, taskLink, catalogLink, label, validSourceRevision } from './shared.js'
import Status from './Status.vue'
import { t as tr } from './locale.js'
import { workType } from './taskTypes.js'
import DraftSource from './DraftSource.vue'
import { importedRequest, projectWork, projectActivity } from './projectWork.js'

const props = defineProps({ session: Object, source: String })
const tasks = ref([]),
  profiles = ref([]),
  editor = ref(null),
  draftSource = ref(null),
  currentSource = ref(null),
  needsReview = ref(false),
  loaded = ref(false),
  query = ref(''),
  filter = ref('All'),
  action = ref('')
const { busy, error, act } = useAction()
const project = computed(() => projectWork(props.session))
const fromCommit = computed(() => project.value && draftSource.value?.kind === 'commit')
const entry = ref('')
const internalCode = computed(() => project.value && !props.source && entry.value === 'code')
const drafts = ref({ code: '', default: '' })
const keys = { code: crypto.randomUUID(), default: crypto.randomUUID() }
const draft = computed(() => internalCode.value ? 'code' : 'default')
const request = computed({ get: () => drafts.value[draft.value], set: value => { drafts.value[draft.value] = value } })
const composing = ref(false)
const showNew = computed(() => !props.source && (project.value || documents.value) && !!props.session.codexScope && props.session.author)
const showComposer = computed(() => !showNew.value || (composing.value && (!project.value || entry.value)))
async function chooseEntry(value) {
  entry.value = value
  await nextTick()
  editor.value?.focus()
}
const filters = computed(() => ({ All: tr('All','Todas'), Mine: tr('Mine','Minhas'), 'My actions': tr('My actions','A fazer') }))
const nextLabel = computed(() => ({
  answer: tr(actions.answer,'Responder'), confirm: tr(actions.confirm,'Revisar pedido'),
  block: tr(actions.block,'Ver bloqueio'), plan: tr(actions.plan,'Revisar plano'),
  evaluate: tr(actions.evaluate,'Avaliar entrega'),
}))
const title = (task) => taskTitle(task.request) || task.name
const hasOwner = computed(() => typeof props.session.owner === 'string' && !!props.session.owner.trim())
const mine = (task) => hasOwner.value && task.owner === props.session.owner
const canEdit = computed(() => hasOwner.value && props.session.readTasks === true && props.session.editTasks === true)
const actions = {
  answer: 'Answer question',
  confirm: 'Confirm brief',
  block: 'Inspect block',
  plan: 'Review plan',
  evaluate: 'Evaluate result',
}

function nextAction(task) {
  if (!canEdit.value || !mine(task)) return
  switch (task.phase) {
    case 'Clarifying': return 'answer'
    case 'AwaitingConfirmation': return 'confirm'
    case 'Blocked': return 'block'
    case 'Planned': return task.planReady === true ? 'plan' : undefined
    case 'Succeeded':
    case 'Failed': return task.hasRun === true && task.accepted == null &&
      (!props.session.codexPilot || task.phase === 'Succeeded') ? 'evaluate' : undefined
  }
}

const groups = computed(() => {
  const term = query.value.trim().toLowerCase()
  const matches = tasks.value
    .filter((task) => !term || title(task).toLowerCase().includes(term))
    .map((task) => ({ task, next: nextAction(task) }))
  const views = { All: matches, Mine: matches.filter(({ task }) => mine(task)) }
  const queue = Object.fromEntries(Object.keys(actions).map((key) => [key, []]))
  if (canEdit.value) {
    for (const row of views.Mine) {
      if (row.next) queue[row.next].push(row)
    }
    views['My actions'] = Object.values(queue).flat()
  }
  return { views, queue }
})
const inQueue = computed(() => canEdit.value && filter.value === 'My actions')
const visible = computed(() => {
  if (inQueue.value && action.value) return groups.value.queue[action.value]
  return groups.value.views[filter.value] || []
})
const missingSource = computed(() => Boolean(props.source && !draftSource.value))
const documents = computed(() => props.session.documentTasks && !props.source && !internalCode.value)
const scopedCode = computed(() => props.session.codexDelivery === true && (!!props.source || internalCode.value))
const requestLimit = computed(() => {
  if (scopedCode.value) return undefined
  return props.session.codexPilot && !documents.value ? 1500 : 8000
})
const tooLong = computed(() => requestLimit.value !== undefined && request.value.length > requestLimit.value)
const sourceReady = computed(() => currentSource.value?.sourceEnabled === true &&
  validSourceRevision(currentSource.value.sourceRevision))
const canStart = computed(() => props.session.author && !busy.value && !tooLong.value && !!request.value.trim() &&
  (!props.session.codexPilot || documents.value || internalCode.value || Boolean(props.source && draftSource.value)) &&
  (!props.source || (sourceReady.value && !needsReview.value)))

function profileTitle(entry) {
  if (props.session.codexPilot) {
    if (entry.name==='project-check-designer') return tr('Initial test designer','Agente de testes iniciais')
    if (entry.name==='codex-test-designer') return tr('Additional test designer','Agente de testes adicionais')
    if (entry.name==='codex-delivery-guide') return tr(label(entry),'Guia da entrega')
    if (entry.name==='codex-delivery-reviewer') return tr(label(entry),'Revisor da entrega')
  }
  if (entry.name==='task-elicitor') return tr(label(entry),'Agente de elicitação')
  if (entry.name==='codex-patch-author') return tr(label(entry),'Agente de código')
  if (entry.name==='codex-document-author') return tr(label(entry),'Autor de documentos')
  return label(entry)
}

function agentIcon(entry) {
  if (['project-check-designer','codex-test-designer'].includes(entry.name)) return FlaskConical
  if (entry.name==='codex-delivery-reviewer') return ClipboardCheck
  if (entry.name==='codex-delivery-guide') return MessageSquareText
  return profileIcon(entry.spec)
}
function profileIcon(spec) {
  if (spec.capabilities?.includes('code.revise')) return CodeXml
  if (spec.capabilities?.includes('docs.write')) return FileText
  if (spec.capabilities?.includes('task.clarify') || spec.settings?.role === 'Elicitation') return MessageSquareText
  if (spec.capabilities?.includes('engineering.deliver')) return CodeXml
  if (spec.capabilities?.includes('ci.read-report')) return ChartNoAxesColumn
  if (spec.capabilities?.includes('ci.summarize')) return FileCheck2
  return Layers3
}
async function refresh() {
  const [items, entries] = await Promise.all([api('tasks'), api(props.session.catalogViews ? 'catalog?view=agents' : 'catalog')])
  tasks.value = items
  profiles.value = entries.filter((e) => e.spec.category === 'Agent' &&
    (props.session.localCodexReview || props.session.codexPilot || e.spec.enabled))
  loaded.value = true
  if (missingSource.value) await readSource()
}

async function readSource() {
  currentSource.value = null
  const [activity, sources] = await Promise.all([api('activity?item=' + encodeURIComponent(props.source)),
    project.value ? api('connections') : null])
  const item = activity.find((e) => e.id === props.source)
  if (!item) throw Error(tr('This source item is unavailable.','A atividade não está disponível.'))
  const scope = props.session.codexPilot && props.session.codexScope
  if (project.value && !projectActivity(item, scope, sources))
    throw Error(tr('Choose an issue or commit from the active GitHub connection for this project.',
      'Escolha uma issue ou um commit da conexão ativa do GitHub deste projeto.'))
  if (scope && !project.value && (item.kind !== scope.kind || item.source_key !== scope.key || item.project !== scope.project))
    throw Error(tr('Choose the selected pilot item in Activity.','Escolha a atividade autorizada na aba Atividades.'))
  currentSource.value = item
  // Only the first import seeds the editor. A refreshed item is a comparison, even after a pause.
  if (!draftSource.value) {
    draftSource.value = item
    // A commit records a previous change. Let the owner state what to do next.
    const imported = fromCommit.value ? '' : importedRequest(item)
    request.value = scopedCode.value ? imported : imported.slice(0, 8000)
  }
  if (!sourceReady.value || item.sourceRevision !== draftSource.value.sourceRevision) needsReview.value = true
}

function useMessage() {
  if (!fromCommit.value || request.value || busy.value || !sourceReady.value || needsReview.value) return
  request.value = importedRequest(draftSource.value)
  editor.value.focus()
}

function useCurrentRevision() {
  if (!sourceReady.value || busy.value) return
  draftSource.value = currentSource.value
  needsReview.value = false
  error.value = ''
  editor.value.focus()
}
onMounted(() => act(refresh))
// Follow active project runs without reloading the catalog or disturbing an open draft.
watchEffect(onCleanup => {
  if (!project.value || busy.value || !tasks.value.some(task => ['Queued', 'Running'].includes(task.phase))) return
  let current = true
  const timer = setTimeout(async () => {
    try {
      const items = await api('tasks')
      if (current) tasks.value = items
    } catch (e) {
      if (current) error.value = e.message
    }
  }, 5000)
  onCleanup(() => {
    current = false
    clearTimeout(timer)
  })
})
function selectView(name) {
  filter.value = name
  action.value = ''
}
function clearFilters() {
  query.value = ''
  selectView('All')
}
function start() {
  if (!canStart.value) return
  act(async () => {
    const body = { request: request.value, key: keys[draft.value] }
    if (internalCode.value) body.projectCode = true
    else body.source = draftSource.value?.id || null
    if (draftSource.value) body.sourceRevision = draftSource.value.sourceRevision
    try {
      const t = await api('tasks', body)
      location.hash = taskLink(t.metadata.name)
    } catch (e) {
      if (!props.source || e.status !== 409) throw e
      await readSource()
      // A catalog or task-key conflict also returns 409. Adopting the same import cannot resolve it.
      if (sourceReady.value && currentSource.value.sourceRevision === draftSource.value.sourceRevision) throw e
    }
  })
}
</script>
<template>
  <header class="page-title studio-title">
    <h1>{{ tr('Task studio','Tarefas') }}</h1>
    <button v-if="showNew" type="button" class="btn" :class="{primary:!composing}" @click="composing=!composing"
      :aria-expanded="composing" aria-controls="task-choices">
      <component :is="composing?X:Plus" :size="18" />{{ composing ? tr('Close','Fechar') : request.trim() ? tr('Resume draft','Retomar rascunho') : tr('New task','Nova tarefa') }}
    </button>
    <a v-else-if="session.readTasks !== false" class="text-link" href="#/usage">
      <ChartNoAxesColumn :size="17" />{{ tr('Usage metrics','Consumo') }}<ArrowRight :size="14" />
    </a>
  </header>
  <div v-if="showNew" id="task-choices" class="entry-points" :class="{ 'project-entries': project && session.documentTasks }" v-show="composing">
    <a href="#/activity">
      <span class="choice-icon"><GitPullRequest :size="23" /></span><span>
        <b>{{ project ? tr('GitHub activity','Atividade do GitHub') : tr('Code change','Alteração de código') }} <ArrowRight :size="16" /></b>
        <small v-if="project">{{ tr('Use a synced issue or commit as the starting point.', 'Comece com uma issue ou um commit sincronizado.') }}</small>
        <small v-else>{{ tr('Choose a repository activity. Compare the patch and the test result.', 'Escolha uma atividade do repositório. Compare a alteração e o resultado do teste.') }}</small>
        <small v-if="!project && session.codexRunEnabled===false" class="plan-only">{{ tr('Planning only · the run was used','Somente planejamento · execução já utilizada') }}</small>
      </span>
    </a>
    <button v-if="project" type="button" :aria-pressed="internalCode" :disabled="busy" @click="chooseEntry('code')">
      <span class="choice-icon"><CodeXml :size="23" /></span><span>
        <b>{{ tr('Internal code request','Pedido interno de código') }} <ArrowRight :size="16" /></b>
        <small>{{ tr('Describe a change in','Descreva uma alteração em') }} {{ session.codexScope.project }}.</small>
      </span>
    </button>
    <button v-if="session.documentTasks" type="button" :aria-pressed="project ? entry==='document' : undefined"
      :disabled="busy" @click="chooseEntry('document')">
      <span class="choice-icon"><FileText :size="23" /></span><span>
        <b>{{ tr('Document or analysis','Documento ou análise') }} <ArrowRight :size="16" /></b>
        <small v-if="project">{{ tr('Draft text from a brief and supporting materials.', 'Crie um texto a partir do pedido e dos materiais de referência.') }}</small>
        <small v-else>{{ tr('Use the request below. Compare the resulting text with the supplied materials.', 'Descreva o pedido abaixo. Confira o texto entregue com os materiais fornecidos.') }}</small>
      </span>
    </button>
  </div>
  <div class="studio-grid" :class="{overview: showNew && !composing}">
    <div>
      <section v-if="session.localCodexReview" class="composer batch-overview">
        <h2>Local Codex batch</h2>
        <p>Open a task to compare the proposed patch with the original file, inspect its inputs and check the regression result.</p>
        <small>Read only · A passing check leaves the decision with the task owner.</small>
      </section>
      <section v-else-if="session.codexPilot && !source && !documents && !project" class="composer batch-overview">
        <h2>Start from imported activity</h2>
        <p>Select <strong>Draft task</strong> on the synced item to review the brief and the proposed file.</p>
        <p v-if="session.codexRunEnabled === false" class="notice">Plan only · No Codex run is available in this session.</p>
        <a class="btn primary" href="#/activity">Open activity <ArrowRight :size="16" aria-hidden="true" /></a>
      </section>
      <form v-else v-show="showComposer" class="composer" @submit.prevent="start">
        <label class="composer-title" for="task-request">
          <SquarePen :size="20" />{{ documents ? tr('What should the document cover?','O que o documento precisa abordar?') :
            project ? tr('What should change in the code?','O que precisa mudar no código?') : tr('What needs doing?','O que precisa ser feito?') }}
        </label>
        <DraftSource v-if="draftSource" :draft="draftSource" :current="currentSource" :branch="project ? session.codexScope.key : undefined"
          :busy="busy" :ready="sourceReady" :review="needsReview"
          @refresh="act(readSource)" @use-current="useCurrentRevision" />
        <p v-if="documents && !showNew" class="meta">{{ tr('Ask for a document, analysis or procedure. Define how to check it, then review the plan before sending it to Codex.','Peça um documento, uma análise ou um procedimento. Defina como conferir o resultado e revise o plano antes da execução.') }}</p>
        <p v-else-if="project && !documents" class="meta">
          <template v-if="!draftSource">{{ session.codexScope.project }} · {{ session.codexScope.key }}. </template>
          {{ tr('Starting the task opens a conversation. You choose the files and authorize each model request separately.',
            'A tarefa começa com uma conversa. Você escolhe os arquivos e autoriza cada chamada ao modelo separadamente.') }}</p>
        <p v-else-if="session.codexPilot && !documents" class="meta">{{ tr('Starting a task opens a conversation. Review the plan before sending anything to Codex.','Ao criar a tarefa, você poderá esclarecer o pedido e revisar o plano antes de executar.') }}</p>
        <div v-if="draftSource" class="draft-label">
          <span>{{ fromCommit ? tr('Next change','Próxima alteração') : tr('Your draft','Seu pedido') }}</span>
          <button v-if="fromCommit && !request && session.author" type="button" class="text-btn"
            :disabled="busy || !sourceReady || needsReview" @click="useMessage">
            {{ tr('Use commit message','Usar mensagem do commit') }}
          </button>
        </div>
        <textarea
          id="task-request"
          ref="editor"
          :aria-describedby="tooLong ? 'request-length' : draftSource ? 'source-status' : undefined"
          :aria-invalid="tooLong || undefined"
          v-model="request"
          :maxlength="requestLimit"
          :rows="draftSource ? 5 : 3"
          :placeholder="fromCommit ? tr('What should happen after this change? How will you check it?', 'O que ainda precisa ser feito a partir dessa mudança? Como conferir o resultado?') :
            tr('Describe the outcome and how to verify it…','Descreva o resultado e como conferi-lo…')"
          :disabled="!session.author || missingSource"
          aria-keyshortcuts="Control+Enter Meta+Enter"
          required
          @keydown.ctrl.enter.prevent="start"
          @keydown.meta.enter.prevent="start"
        ></textarea>
        <p v-if="tooLong" role="alert" id="request-length" class="error">{{ tr('Shorten the imported text to 1,500 characters to start.','Resuma o texto importado em até 1.500 caracteres.') }}</p>
        <div class="composer-bottom">
          <a v-if="!showNew && !source && (!session.codexPilot || session.codexScope !== null)" href="#/activity"><Paperclip :size="16" /> {{ tr('Import activity','Importar atividade') }}</a>
          <small v-if="requestLimit && request.length >= requestLimit * .9">{{ request.length }} / {{ requestLimit }}</small>
          <small v-else class="shortcut">Ctrl or ⌘ + Enter</small>
          <button class="btn primary" :disabled="!canStart" :title="tr('Start a task (Ctrl or ⌘ + Enter)','Criar tarefa (Ctrl ou ⌘ + Enter)')">
            {{ tr('Start a task','Criar tarefa') }} <ArrowRight :size="16" />
          </button>
        </div>
        <ExperienceSearch v-if="session.experienceSearch" :request="request" :local="session.codexPilot" />
        <p v-if="!session.author" class="notice">
          You can’t create tasks in this project. <a v-if="!session.codexPilot" href="#/permissions">Check project access</a>
        </p>
      </form>
      <p v-if="busy && missingSource" class="notice" role="status">{{ tr('Loading activity…','Carregando atividade…') }}</p>
      <p v-if="error" class="error" role="alert">
        {{ error }}
        <button v-if="!loaded || missingSource" class="text-btn" @click="act(refresh)">{{ tr('Try again','Tentar novamente') }}</button>
        <a v-if="missingSource" href="#/activity">{{ tr('View activity','Ver atividade') }}</a>
      </p>
      <section class="section project-tasks" aria-labelledby="project-tasks">
        <div class="section-header">
          <h2 id="project-tasks">{{ tr('Project tasks', 'Neste projeto') }}</h2>
          <label class="search">
            <Search :size="16" />
            <input v-model="query" :aria-label="tr('Search tasks','Buscar tarefas')" type="search" :placeholder="tr('Search tasks','Buscar tarefas')" />
          </label>
          <button class="icon" :aria-label="tr('Refresh tasks','Atualizar tarefas')" :title="tr('Refresh tasks','Atualizar tarefas')" :disabled="busy" @click="act(refresh)">
            <RotateCw :size="16" />
          </button>
        </div>
        <div class="filters" role="group" :aria-label="tr('Filter tasks','Filtrar tarefas')">
          <button
            v-for="(items, name) in groups.views"
            :key="name"
            :aria-pressed="filter === name"
            @click="selectView(name)"
          >
            {{ filters[name] }}
            <span v-if="loaded" class="count" :class="{ pending: name === 'My actions' && items.length }">
              {{ items.length }}
            </span>
          </button>
          <select v-if="inQueue" v-model="action" :aria-label="tr('Filter by action','Filtrar por ação')">
            <option value="">{{ tr('All actions','Todas as ações') }}</option>
            <option v-for="(text, key) in actions" :key="key" :value="key">
              {{ nextLabel[key] }} ({{ groups.queue[key].length }})
            </option>
          </select>
        </div>
        <div class="task-list">
          <p v-if="!loaded" role="status">{{ busy ? tr('Loading tasks…','Buscando tarefas…') : tr('Tasks unavailable.','Tarefas indisponíveis.') }}</p>
          <p v-else-if="!visible.length" class="empty" role="status">
            <template v-if="query.trim()">{{ tr('No matching tasks in this view.','Nenhuma tarefa encontrada.') }}</template>
            <template v-else-if="inQueue">{{ action ? tr('No tasks need this action.','Nenhuma tarefa requer essa ação.') : tr('No tasks need your attention.','Tudo em dia.') }}</template>
            <template v-else>{{ tr('No tasks in this view.','Nenhuma tarefa aqui.') }}</template>
            <button v-if="query || filter !== 'All'" class="text-btn" @click="clearFilters">
              {{ tr('Clear filters','Limpar filtros') }}
            </button>
          </p>
          <a v-for="{ task: t, next } in visible" :key="t.name" :href="taskLink(t.name)" class="task-row">
            <span class="task-glyph" :class="{actionable:next}"><component :is="workType(t).icon" :size="22" /></span>
            <span class="row-body">
              <strong>{{ title(t) }}</strong>
              <small>
                {{ workType(t).label }} · {{ mine(t) ? tr('You','Você') : t.owner }} · {{ when(t.created) }}
                <template v-if="t.scheduled"> · {{ tr('Scheduled','Agendada') }}</template>
              </small>
              <small v-if="t.phase === 'Queued'">{{ tr('Waiting for an execution slot','Aguardando uma vaga para executar') }}</small>
            </span>
            <span class="task-state">
              <span v-if="t.phase === 'Planned' && t.planReady !== true" class="status">{{ tr('Planned','Planejada') }}</span>
              <span v-else-if="t.phase === 'Succeeded' && t.hasRun && t.accepted == null" class="status pending-review"><ClipboardCheck :size="15" />{{ tr('Awaiting review','Aguardando avaliação') }}</span>
              <span class="status" v-else-if="t.accepted" :class="{approved:t.accepted==='accepted'}">
                {{ t.accepted==='accepted' ? tr('Accepted','Aceita') : tr('Changes requested','Ajustes solicitados') }}
              </span>
              <Status v-else :value="t.phase" />
              <span v-if="next" class="next-action">{{ nextLabel[next] }}</span>
            </span>
            <ChevronRight :size="16" class="row-arrow" />
          </a>
        </div>
      </section>
    </div>
    <aside class="profile-panel" aria-labelledby="agents-heading">
      <div class="section-header">
        <h2 id="agents-heading">{{ session.localCodexReview ? tr('Batch agents','Agentes do lote') :
          session.codexPilot && !project ? tr('Local profiles','Agentes disponíveis') : tr('Project agents','Agentes do projeto') }}</h2>
        <span v-if="loaded" class="count">{{ profiles.length }}</span>
      </div>
      <p v-if="!loaded" role="status">{{ busy ? tr('Loading agents…','Buscando agentes…') : tr('Agents unavailable.','Agentes indisponíveis.') }}</p>
      <p v-else-if="!profiles.length">{{ tr('No enabled agents in this project.','Nenhum agente habilitado neste projeto.') }}</p>
      <a v-for="e in profiles" :key="e.name" class="profile-link" :href="catalogLink(e.name)">
        <span class="agent-icon"><component :is="agentIcon(e)" :size="19" /></span>
        <span>
          <strong>{{ profileTitle(e) }}</strong>
          <small>
            {{ e.name==='task-elicitor' ? tr('Task definition','Definição de tarefas') : e.spec.category==='Agent' && !e.spec.settings?.role ? tr('Agent','Agente') : e.spec.settings?.role || e.spec.category }}
            <template v-if="e.spec.version"> · {{ e.spec.version }}</template>
          </small>
        </span>
        <ChevronRight :size="15" />
      </a>
      <a class="text-link" href="#/catalog">{{ tr('Explore catalog','Explorar catálogo') }} <ArrowRight :size="16" /></a>
    </aside>
  </div>
</template>

<style scoped src="./studio-queue.css"></style>
<style scoped>
.batch-overview h2 { margin: 0; font-size: 1.2rem }
.batch-overview p { margin: 8px 0 12px; max-width: 68ch }
.draft-label { display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 0 12px; margin-top: 12px; min-height: 36px; font-weight: 650; font-size: .88rem; }
.draft-label .text-btn { min-height: 36px; }
.draft-label + textarea { margin-top: 6px; }
.draft-label ~ .composer-bottom > .btn { margin-left: auto; }
.entry-points [aria-pressed=true] { border-color:var(--accent); background:var(--accent-soft) }
.entry-points b svg { flex:none }
.entry-points small { overflow-wrap:anywhere }
@media (min-width: 941px) {
  .project-entries { grid-template-columns: repeat(3,minmax(0,1fr)); gap:14px }
  .project-entries > :is(a,button) { padding:17px; gap:10px; min-width:0 }
  .project-entries > * > span:last-child { min-width:0; overflow-wrap:anywhere }
}
</style>
