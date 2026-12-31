import { ref, onMounted, onUnmounted } from 'vue'

import { t } from './locale.js'

export async function api(path, body) {
  const options = { headers: { Accept: 'application/json' }, cache: 'no-store' }
  if (body !== undefined) {
    options.method = 'POST'
    options.headers['Content-Type'] = 'application/json'
    options.headers['X-HybridTeam-Workspace'] = '1'
    options.body = JSON.stringify(body)
  }
  let response
  try {
    response = await fetch('/api/' + path, options)
  } catch {
    throw new Error('The workspace is unreachable. Check the connection and try again.')
  }
  const data = await response.json().catch(() => ({}))
  if (!response.ok) {
    if (response.status === 401 && !['login', 'session'].includes(path))
      window.dispatchEvent(new Event('workspace-session-ended'))
    const detail = Array.isArray(data.detail) ? data.detail.map((e) => e.msg).join('. ') : data.detail
    throw Object.assign(new Error(detail || 'The workspace could not complete this request.'), {
      status: response.status,
    })
  }
  return data
}

export function useAction() {
  const busy = ref(false),
    error = ref('')
  async function act(fn) {
    if (busy.value) return
    busy.value = true
    error.value = ''
    try {
      await fn()
    } catch (e) {
      error.value = e.message
    } finally {
      busy.value = false
    }
  }
  return { busy, error, act }
}

function readRoute() {
  const [path, query] = (window.location.hash.slice(1) || '/studio').split('?')
  const [, page = 'studio', id = ''] = path.split('/')
  return { page, id: decodeURIComponent(id), query: new URLSearchParams(query) }
}

export function useRoute() {
  const route = ref(readRoute())
  function update() {
    const previous = route.value, next = readRoute()
    route.value = next
    if (next.page !== 'task' || previous.page !== 'task' || next.id !== previous.id ||
        (previous.query.get('view') !== 'history' && next.query.get('view') !== 'history')) window.scrollTo(0, 0)
  }
  onMounted(() => window.addEventListener('hashchange', update))
  onUnmounted(() => window.removeEventListener('hashchange', update))
  return route
}

export const labels = {
  Processing: 'Updating',
  Clarifying: 'Needs a reply',
  AwaitingConfirmation: 'Review brief',
  Planned: 'Ready to run',
  Blocked: 'Needs review',
  Queued: 'Queued',
  Running: 'Running',
  Succeeded: 'Completed',
  Failed: 'Failed',
}
export const queueMessage = () => t(
  'Waiting for an execution slot. This run has not sent anything to the model yet.',
  'Aguardando uma vaga para executar. Esta execução ainda não enviou dados ao modelo.',
)
export const fieldNames = {
  outcome: 'Outcome',
  context: 'Context',
  constraints: 'Constraints',
  acceptance: 'Acceptance criteria',
}
export const duration = {
  1: 'Every minute',
  15: 'Every 15 minutes',
  60: 'Hourly',
  360: 'Every 6 hours',
  1440: 'Daily',
  10080: 'Weekly',
}
export const when = (value) =>
  value
    ? new Intl.DateTimeFormat(t('en', 'pt-BR'), {
        month: 'short',
        day: 'numeric',
        hour: 'numeric',
        minute: '2-digit',
      }).format(new Date(typeof value === 'number' ? value * 1000 : value))
    : '—'
const profileLabels = new Map([
  ['local-check', ['Local patch check', 'Verificação local da alteração']],
  ['revise-code', ['Revise supplied code', 'Revisar código fornecido']],
  ['generate-evidence', ['Generate delivery evidence', 'Gerar evidências da entrega']],
  ['task-elicitor', ['Task elicitor', 'Agente de elicitação']],
  ['clarify-task-local', ['Clarify the task', 'Esclarecer a tarefa']],
  ['codex-intake-cli', ['Codex CLI · Task intake', 'Codex CLI · Elicitação']],
  ['read-linked-issue', ['Read a linked issue', 'Ler uma issue relacionada']],
  ['allow-linked-issue-title', ['Read issue titles', 'Ler títulos de issues']],
])
export function componentLabel({ name, displayName }) {
  const localized = profileLabels.get(name)
  return localized && displayName === localized[0] ? t(...localized) : displayName || name
}
export function label(entry) {
  return componentLabel({ name: entry.name, displayName: entry.spec.displayName })
}
export const taskTitle = (request) =>
  (request || '')
    .split('\n')[0]
    .replace(/^Outcome:\s*/i, '')
    .trim()
export const catalogLink = (name) => '#/catalog/' + encodeURIComponent(name)
export const taskLink = (name) => '#/task/' + encodeURIComponent(name)
export const validSourceRevision = (value) => typeof value === 'string' && /^[0-9a-f]{64}$/.test(value)

export function matchesAgentDestination({ plan, run }) {
  const target = plan?.kubernetes, receipt = run?.kubernetes
  if (!target) return !receipt
  return !!(target.target && target.namespace && target.target === receipt?.target && target.namespace === receipt.namespace &&
    (!receipt.workerSha256 || receipt.workerSha256 === target.workerSha256) &&
    (!receipt.planFingerprint || receipt.planFingerprint === plan.fingerprint))
}

export function originalChecksPassed(status) {
  const { phase, plan, run, executionId } = status
  const k = run?.kubernetes
  return phase === 'Failed' && plan?.kubernetes && plan.check && !run?.codeChange &&
    executionId && run?.executionId === executionId && matchesAgentDestination(status) &&
    k?.modelAttempted === false && k.originalPassed === true && Array.isArray(k.jobs) &&
    k.jobs.some(job => job?.version === 'original') && !k.jobs.some(job => job?.version === 'candidate')
}

export function canDraftFromRun({ plan, run }) {
  if (!matchesAgentDestination({plan, run})) return false
  const receipt = run?.kubernetes, calls = run?.toolCalls
  if (!Array.isArray(calls)) return false
  if (!receipt) return calls.length === 0
  const jobs = receipt.jobs, tools = plan.components?.filter(part => part.category === 'Tool')
  if (plan.agent !== 'codex-patch-author' || tools?.length !== 1 || tools[0].name !== 'python-unittest' ||
      !Array.isArray(jobs) || jobs.length !== 3 || jobs[0]?.version !== 'agent' || calls.length !== 2 ||
      !jobs.every(job => typeof job?.uid === 'string' && job.uid) || new Set(jobs.map(job => job.uid)).size !== 3) return false
  return ['original','candidate'].every((version, i) => {
    const job = jobs[i + 1], call = calls[i]
    return job.version === version && call?.name === 'python-unittest' && call.version === version && call.jobUID === job.uid
  })
}

export function taskPhase(task) {
  return task.metadata.generation === task.status?.observedGeneration ? task.status.phase : 'Processing'
}
