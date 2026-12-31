import { validSourceRevision } from './shared.js'

export const projectWork = session => session.codexPilot === true && session.projectWork === true &&
  session.codexScope?.kind === 'project'

// A provider can store the commit subject separately and also as the first line of its message.
export function importedRequest(item) {
  const { title, body } = item
  if (item.kind === 'commit' && body && title && body.split(/\r?\n/, 1)[0] === title) return body
  return [title, body].filter(Boolean).join('\n\n')
}

// Check the same binding for Activity links and drafts opened directly from a URL.
export function projectActivity(item, scope, sources) {
  if (item.site !== 'github' || item.project !== scope.project || !['issue', 'commit'].includes(item.kind) ||
      !item.sourceEnabled || !validSourceRevision(item.sourceRevision)) return false
  const source = sources.connections.find(c => c.id === item.connection)
  const pin = source?.catalogRevision
  if (!source?.enabled || source.site !== 'github' || source.project !== scope.project || source.ref !== scope.key ||
      pin?.name !== 'github-hybridteam') return false
  return sources.integrations.some(entry => (entry.enabled == null || entry.enabled) && entry.site === source.site &&
    entry.project === source.project && entry.ref === source.ref &&
    ['name', 'version', 'uid', 'generation'].every(key => pin[key] && pin[key] === entry.catalogRevision?.[key]))
}
