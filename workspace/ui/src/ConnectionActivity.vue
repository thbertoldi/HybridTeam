<script setup>
import { ref, computed, watch } from 'vue'
import { ArrowUpRight, ArrowRight, GitBranch, GitCommitHorizontal, GitPullRequest, History, ListTodo, RefreshCw, Search } from 'lucide-vue-next'
import { api, useAction, when, taskLink, catalogLink } from './shared.js'
import { historyLink } from './traceLinks.js'
import { pt, t } from './locale.js'
import { projectWork, projectActivity } from './projectWork.js'

const props = defineProps({ session: Object, selected: String })
const { busy, error, act } = useAction()
const sources = ref({ connections: [], integrations: [] })
const activity = ref([])
const loaded = ref(false)
const filter = ref('all')
const reference = ref('')
const choices = ref([])
const query = ref('')
const scope = computed(() => props.session.codexPilot && props.session.codexScope)
const project = computed(() => projectWork(props.session))
const origin = e => sources.value.connections.find(c => c.id === e.connection)
const sourceProject = e => e.project || origin(e)?.project
const sourceKey = e => e.kind === 'commit' ? e.source_key.slice(0, 12) : e.source_key
const inScope = e => project.value ? projectActivity(e, scope.value, sources.value) :
  scope.value && e.project === scope.value.project &&
  e.kind === scope.value.kind && e.source_key === scope.value.key &&
  e.site === 'github' && origin(e)?.catalogRevision?.name === 'github-hybridteam'
const tasksFor = event => event.tasks ?? event.localTasks ?? []
const kind = key => ({
  all: t('All activity', 'Todas as atividades'), tasks: t('With tasks', 'Com tarefas'),
  linked: t('Linked to a run', 'Com execução'),
  issue: t('Issue', 'Issue'), commit: 'Commit', 'pull request': 'Pull request', 'merge request': 'Merge request',
})[key] || key
const phase = value => pt.value ? ({
  Clarifying: 'A esclarecer', AwaitingConfirmation: 'Em confirmação', Planned: 'Planejada', Queued: 'Na fila',
  Blocked: 'Bloqueada', Running: 'Em execução', Succeeded: 'Concluída', Failed: 'Falhou', Processing: 'Atualizando',
})[value] || value : value === 'AwaitingConfirmation' ? 'Awaiting confirmation' : value
function taskLabel(event, task, index) {
  const label = props.session.codexPilot && !project.value ? t('Local task', 'Tarefa local') : t('Task', 'Tarefa')
  const number = tasksFor(event).length > 1 ? ' ' + (index + 1) : ''
  return label + number + ' · ' + phase(task.phase)
}
function revisionLabel(task) {
  if (task.current !== true && task.current !== false) return t('Revision not recorded', 'Revisão não registrada')
  if (task.binding === 'annotations')
    return task.current ? t('Task declares the current revision', 'A tarefa indica a revisão atual')
      : t('Task declares a different revision', 'A tarefa indica outra revisão')
  return task.current ? t('Current import revision', 'Revisão atual da importação')
    : t('Earlier import revision', 'Revisão anterior da importação')
}
function matchesFilter(event) {
  if (filter.value === 'tasks') return tasksFor(event).length > 0
  if (filter.value === 'linked') return event.refs.some(r => r.task)
  return filter.value === 'all' || event.kind === filter.value
}
const filtered = computed(() => {
  const rows = activity.value.filter(e =>
    (!props.selected || props.selected === e.id) &&
    matchesFilter(e) &&
    [e.title, e.connection_name, e.source_key, sourceProject(e)].join(' ').toLowerCase().includes(query.value.trim().toLowerCase()))
  if (scope.value) rows.sort((a, b) => Number(inScope(b)) - Number(inScope(a)))
  return rows
})
const message = computed(() => {
  if (!pt.value) return error.value
  if (/No synced/.test(error.value)) return 'Item não encontrado. Confira o link e sincronize a conexão ativa.'
  if (/Too many/.test(error.value)) return 'Use o link completo ou mais caracteres do SHA.'
  if (/Paste/.test(error.value)) return 'Use um link HTTPS sem credenciais, uma chave Jira ou pelo menos sete caracteres do SHA.'
  return 'Não foi possível consultar as atividades. Tente novamente.'
})
async function load() {
  const [data, events] = await Promise.all([api('connections'),
    api('activity' + (props.selected ? '?item=' + encodeURIComponent(props.selected) : ''))])
  sources.value = data
  activity.value = events
  loaded.value = true
}
watch(() => props.selected, () => {
  filter.value = 'all'
  query.value = reference.value = ''
  choices.value = []
  act(load)
}, { immediate: true })
function draftFromReference() {
  act(async () => {
    choices.value = []
    const input = reference.value.trim().split(/[?#]/, 1)[0]
    if (input.includes('@')) throw new Error('Paste a source link without credentials.')
    const matches = await api('activity/resolve', { reference: input })
    if (matches.length === 1) location.hash = '#/studio?source=' + matches[0].id
    else choices.value = matches
  })
}
</script>

<template>
  <div class="cx">
    <header class="page-title cx-line">
      <div>
        <h1>{{ t('Activity', 'Atividades') }}</h1>
        <p v-if="project">{{ t('Start a code task from an issue or commit in the authorized GitHub repository.',
          'Inicie uma tarefa de código a partir de uma issue ou um commit do repositório autorizado no GitHub.') }}</p>
        <p v-else-if="scope">{{ t('Only the item selected for this pilot can start a task.', 'Só o item selecionado para o piloto pode iniciar uma tarefa.') }}</p>
        <p v-else-if="session.codexPilot">{{ t('Read-only imports. They cannot authorize code changes.', 'Importações somente para leitura. Elas não autorizam alterações de código.') }}</p>
        <p v-else>{{ t('Review commits and work items imported into this project.', 'Confira commits e itens importados para o projeto.') }}</p>
      </div>
    </header>
    <p v-if="error" class="cx-problem" role="alert">{{ message }}</p>
    <div v-if="project" class="cx-line cx-tip">
      <span><GitBranch :size="16" aria-hidden="true" /> {{ scope.project }} · {{ scope.key }}</span>
      <a v-if="loaded && !activity.some(inScope)" href="#/connections">{{ t('Check connections','Conferir conexões') }} <ArrowRight :size="15" /></a>
    </div>
    <section v-else-if="scope && !selected" class="cx-sheet cx-scope">
      <h2>{{ t('Pilot selection', 'Seleção do piloto') }}</h2>
      <p>{{ scope.project }} · {{ kind(scope.kind) }} {{ scope.kind === 'commit' ? scope.key.slice(0, 12) : scope.key }}</p>
      <p v-if="loaded && !activity.some(inScope)" class="cx-tip">{{ t('Sync the selected repository in Connections.', 'Sincronize o repositório selecionado em Conexões.') }}</p>
    </section>
    <form v-else-if="!session.codexPilot && session.author && !selected" class="cx-sheet cx-lookup" @submit.prevent="draftFromReference">
      <label for="activity-reference">{{ t('Draft from a synced item', 'Criar rascunho a partir de um item sincronizado') }}</label>
      <div class="cx-line">
        <input id="activity-reference" v-model="reference" :disabled="busy" maxlength="1600"
          :placeholder="t('HTTPS link, Jira key or Git SHA', 'Link HTTPS, chave Jira ou SHA do Git')" autocomplete="off"
          spellcheck="false" aria-describedby="lookup-scope" required @input="choices = []" />
        <button class="btn primary" :disabled="busy || !reference.trim()">{{ t('Open draft', 'Abrir rascunho') }}<ArrowRight :size="16" /></button>
      </div>
      <p class="cx-tip" id="lookup-scope">{{ t('Use a link without credentials. Studio only searches synced activity.',
        'Use um link sem credenciais. O Studio pesquisa apenas as atividades sincronizadas.') }}</p>
      <div v-if="choices.length" role="status">
        <p>{{ t('Choose the source for your draft.', 'Escolha a origem do rascunho.') }}</p>
        <p v-for="match in choices" :key="match.id"><a :href="'#/studio?source=' + match.id">
          {{ match.connection_name }} · {{ match.project }}{{ match.ref ? ' · ' + match.ref : '' }} · {{ match.source_key }} · {{ match.title }}
        </a></p>
      </div>
    </form>
    <a v-if="selected" class="text-link" href="#/activity">{{ t('View all activity', 'Ver todas as atividades') }}</a>
    <div v-else class="cx-line cx-tools">
      <label><Search :size="18" /><input v-model="query" type="search" :aria-label="t('Search activity', 'Buscar atividades')"
        :placeholder="t('Search activity', 'Buscar atividades')" /></label>
      <select v-model="filter" :aria-label="t('Activity filter', 'Filtrar atividades')">
        <option v-for="f in ['all', 'tasks', 'linked', ...new Set(activity.map(e => e.kind))]" :key="f" :value="f">{{ kind(f) }}</option>
      </select>
      <button class="btn" :aria-label="t('Refresh activity', 'Atualizar atividades')" :disabled="busy" @click="act(load)">
        <RefreshCw :size="17" :class="{ 'cx-spin': busy }" />
      </button>
    </div>
    <p v-if="!loaded && busy" role="status">{{ t('Loading activity…', 'Carregando atividades…') }}</p>
    <div v-else-if="loaded && !filtered.length" class="cx-sheet cx-empty">
      <ListTodo :size="32" />
      <h2>{{ activity.length || selected ? t('No matching activity', 'Nenhuma atividade encontrada') : t('No imports yet', 'Nenhuma atividade importada') }}</h2>
      <button v-if="query || filter !== 'all'" class="text-btn" @click="query = ''; filter = 'all'">{{ t('Clear filters', 'Limpar filtros') }}</button>
    </div>
    <div v-else-if="filtered.length" class="cx-sheet cx-feed">
      <article v-for="e in filtered" :key="e.id" class="activity-row">
        <span class="row-icon"><component :is="e.kind === 'commit' ? GitCommitHorizontal : e.kind.includes('request') ? GitPullRequest : ListTodo" :size="19" /></span>
        <div class="row-body">
          <small>
            <strong v-if="!project && inScope(e)">{{ t('Selected for this pilot', 'Seleção do piloto') }}</strong>
            {{ sourceProject(e) || e.connection_name }} · {{ kind(e.kind) }} {{ sourceKey(e) }}
            <template v-if="e.recorded"> · {{ when(e.recorded) }}</template>
          </small>
          <h2>{{ e.title }}</h2>
          <small v-if="e.sourceEnabled === false">{{ t('Source paused', 'Origem pausada') }}</small>
          <div v-for="(task, index) in tasksFor(e)" :key="task.name" class="cx-activity-task">
            <div>
              <a :href="taskLink(task.name)" :aria-describedby="'revision-' + e.id + '-' + index">
                {{ taskLabel(e, task, index) }} <ArrowRight :size="14" aria-hidden="true" />
              </a>
              <small :id="'revision-' + e.id + '-' + index">{{ revisionLabel(task) }}</small>
            </div>
            <a :href="historyLink(task.name)" :aria-describedby="'revision-' + e.id + '-' + index"
              :aria-label="t('Task history', 'Histórico da tarefa') + (tasksFor(e).length > 1 ? ' ' + (index + 1) : '') + ' · ' + e.title">
              <History :size="15" aria-hidden="true" /> {{ t('History', 'Histórico') }}
            </a>
          </div>
          <div v-for="r in e.refs" :key="r.id" class="run-link">
            <template v-if="r.task">
              <a :href="taskLink(r.task)">{{ t('Recorded run', 'Execução registrada') }} <ArrowUpRight :size="14" /></a>
              <a v-if="r.agent" :href="catalogLink(r.agent)">{{ r.agent }}</a>
              <small v-if="r.runtimeAgent">{{ t('Executor', 'Executor') }} · {{ r.runtimeAgent }}</small>
            </template>
            <small v-else>{{ t('Unmatched run reference', 'Execução não encontrada') }} · {{ r.id }}</small>
          </div>
        </div>
        <div class="activity-actions">
          <a v-if="e.url" :href="e.url" target="_blank" rel="noopener noreferrer">{{ t('Source', 'Origem') }} <ArrowUpRight :size="15" /></a>
          <a v-if="session.author && e.sourceEnabled !== false && (!session.codexPilot || inScope(e))"
            class="btn" :class="{ primary: scope }" :href="'#/studio?source=' + encodeURIComponent(e.id)">{{ project
              ? t('Start task', 'Iniciar tarefa') : t('Draft task', 'Criar rascunho') }} <ArrowRight :size="15" /></a>
        </div>
      </article>
    </div>
  </div>
</template>
