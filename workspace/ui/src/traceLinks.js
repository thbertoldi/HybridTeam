import { taskLink, validSourceRevision } from './shared.js'
import { t } from './locale.js'

export function historyLink(task, stage = 'origin', criterion) {
  const query = new URLSearchParams({ view: 'history', step: stage })
  if (criterion) query.set('criterion', criterion)
  return taskLink(typeof task === 'string' ? task : task.metadata.name) + '?' + query
}

const providers = { github: 'GitHub', gitlab: 'GitLab', jira: 'Jira', gitea: 'Gitea', forgejo: 'Forgejo' }

export function provider(source) {
  return providers[source?.provider] || t('Project source', 'Fonte do projeto')
}

export function sourceName(source) {
  if (source.kind === 'project') return t('Project revision','Revisão do projeto')
  const names = { commit: 'Commit', 'pull request': 'Pull request', 'merge request': 'Merge request', issue: 'Issue' }
  const name = names[source.kind] || t('Activity', 'Atividade')
  if (source.kind === 'commit') return name
  return name + ' ' + (/^\d+$/.test(source.key) ? '#' : '') + source.key
}

// Only the server's source projection can set an external destination. Never use a raw task annotation.
export function sourceLink(trace) {
  const source = trace?.source
  if (!source || !Object.hasOwn(providers, source.provider) || !validSourceRevision(source.revision)) return ''
  if (trace.binding === 'project' || source.kind === 'project') {
    if (trace.state !== 'direct' || trace.binding !== 'project' || source.kind !== 'project' ||
        source.provider !== 'github' || !/^[a-f0-9]{40}$/.test(source.key) ||
        !/^[A-Za-z0-9-]+\/[A-Za-z0-9_-][A-Za-z0-9_.-]*$/.test(source.project) ||
        source.url !== 'https://github.com/' + source.project + '/commit/' + source.key) return ''
  } else if (!['studio','plan'].includes(trace.binding) ||
             !['current','changed','unavailable'].includes(trace.state)) return ''
  try {
    const url = new URL(source.url)
    if (url.protocol !== 'https:' || url.username || url.password || url.search || url.hash ||
        url.href !== source.url) return ''
    if (['github','gitlab'].includes(source.provider) &&
        (url.host !== source.provider + '.com' || !source.project || !url.pathname.startsWith('/' + source.project + '/'))) return ''
    return url.href
  } catch { return '' }
}

export function sourceFileLink(task, input) {
  const trace = task.provenance, source = trace?.source
  const file = input?.sourceFile, info = task.status, plan = info?.plan
  const review = task.deliveryReview
  if (!sourceLink(trace) || !['github','gitlab'].includes(source.provider) ||
      !validSourceRevision(review?.digest) || review.unavailable || !info.executionId ||
      info.run?.executionId !== info.executionId || input.role !== 'sent' ||
      !file || typeof file.path !== 'string' || !/^[a-f0-9]{40}$/.test(file.commit) ||
      plan?.origin?.project !== source.project || plan.origin.revision !== source.revision ||
      plan.baseCommit !== file.commit || info.run.codeChange?.baseCommit !== file.commit ||
      !validSourceRevision(input.sha256) || info.run.inputDigests?.files?.[file.path] !== input.sha256 ||
      !plan.sourceFiles?.some(f => f.path === file.path && f.sha256 === input.sha256)) return ''
  const parts = file.path.split('/')
  if (parts.some(part => !part.trim() || ['.', '..'].includes(part.trim()) || /[\\\u0000-\u001f]/.test(part))) return ''
  const page = source.provider === 'github' ? 'blob' : '-/blob'
  return 'https://' + source.provider + '.com/' + source.project + '/' + page + '/' + file.commit + '/' +
    parts.map(encodeURIComponent).join('/')
}
