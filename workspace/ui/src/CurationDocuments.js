import { pt, t } from './locale.js'
import { starters, templateTitle } from './CurationStarters.js'

// Examples from versioned project code. No conversation, task or provider memory enters a draft.
const revision = '09dcec7ca96e662cbe3f15434fa6ce0764d7b243'
export const examples = [
  {
    kind: 'Skill', name: 'reconcile-usage-reports', version: '1.0.0',
    title: 'Reconcile usage reports', capability: 'tests.design',
    applies: 'Design a regression check when a change to HybridTeam usage reporting affects the receipt API or Prometheus export.',
    body: 'Use the same retained executions for both views. Include a reported zero, a missing direction, cached input and a stale assessment.\n\nCompute expected input and output from the receipt rows independently. Compare the sums per direction with both the model and verdict groupings. A missing reading must produce no sample. Count cached input only once.\n\nCheck the original and candidate with the same test. Report which assertions ran, any disagreement and any untested assumption.',
    exception: 'For an invoice or provider pricing question, these views lack prices and do not establish the billed amount.',
    source: 'workspace/tests/test_usage.py and workspace/tests/test_verdict_tokens.py at ' + revision,
  },
  {
    kind: 'Knowledge', name: 'delivery-token-accounting', version: '1.0.0',
    title: 'How delivery tokens are counted',
    applies: 'HybridTeam project usage and Prometheus reports for retained executor receipts.',
    body: 'The model and verdict breakdowns describe the same tokens. Adding them together would double the reported consumption. Cached input is part of the input total.\n\nA zero is an observed count. A missing count remains unknown. A missing or stale owner evaluation puts tokens in the unreported group, even after a successful run.',
    exception: 'A needs-work verdict cannot tell us the cost of a later correction. Recheck this note if the receipt schema or verdict rules change.',
    source: 'docs/usage.md and workspace/hybridteam_workspace/metrics.py at ' + revision,
  },
]

export const fields = ['kind', 'title', 'name', 'version', 'capability', 'applies', 'body', 'exception', 'source']
export function blank(kind) {
  return { kind, title: '', name: '', version: '1.0.0', capability: '', applies: '', body: '', exception: '', source: '' }
}
export function fromProfile(entry, title) {
  const { spec } = entry
  let body = spec.settings.instructions
  // Only split the simple header used by the packaged evidence skill.
  const header = body.match(/^---\nname: ([a-z0-9-]+)\ndescription: ([^\n]+)\n---\n+/)
  let applies = spec.description || ''
  if (header?.[1] === entry.name) {
    applies = header[2]
    body = body.slice(header[0].length).replace(/^# [^\n]+\n+/, '')
  }
  return {
    ...blank('Skill'), title, applies, body,
    capability: spec.capabilities?.length === 1 ? spec.capabilities[0] : '',
    source: 'Local profile skill ' + entry.name + ' at version ' + spec.version,
  }
}

// A title is for people. Only exports and the existing API need the machine-readable key.
export function keyFor(title) {
  return title.normalize('NFKD').replace(/\p{M}/gu, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').slice(0, 63).replace(/^-|-$/g, '')
}

export const changed = row => !row.saved || !!row.pendingName ||
  fields.some(k => (row.doc[k] ?? '') !== (row.saved.document[k] ?? ''))
export const findRevision = (saved, digest) => digest && (digest === saved.digest ? saved : saved.history?.find(r => r.digest === digest))
export const publication = row => findRevision(row.saved, row.saved?.publishedDigest)
export const inProgress = row => changed(row) || row.saved.state === 'draft'
const identity = doc => doc.title.trim().replace(/\s+/g, ' ').normalize('NFC').toLowerCase()

export function duplicate(rows, doc, exclude) {
  const title = identity(doc)
  return rows.find(row => row !== exclude && [row.doc, row.saved?.document, publication(row)?.document].some(other =>
    other && doc.version === other.version && (doc.name === other.name || title === identity(other))))
}

export function markdownFor(doc) {
  const { name, title, version, applies, body, exception, source } = doc
  const skill = doc.kind === 'Skill'
  const head = skill
    ? ['---', 'name: ' + JSON.stringify(name), 'description: ' + JSON.stringify(applies.trim()),
      'metadata:', '  version: ' + JSON.stringify(version), '---', '']
    : []
  return [...head, '# ' + title.trim(), '',
    ...(skill ? [] : ['Project knowledge draft · ' + version, '', applies.trim(), '']),
    skill ? body : body.trim(), '', '## Limits', '', exception.trim(), '', '## Source', '', source.trim(), ''].join('\n')
}

export function catalogFor(doc, instructions) {
  return JSON.stringify({
    apiVersion: 'hybridteam.local/v1alpha1', kind: 'CatalogEntry', metadata: { name: doc.name },
    spec: { category: 'Skill', displayName: doc.title.trim(), version: doc.version, description: doc.applies.trim(),
      enabled: false, reviewRequired: true, reference: 'hybridteam://catalog/' + doc.name + '/' + doc.version,
      capabilities: [doc.capability], settings: { instructions }, components: [], componentVersions: {} },
  }, null, 2)
}

export const kindName = kind => kind === 'Skill' ? 'Skill' : t('Knowledge note', 'Nota de conhecimento')
export const stateName = state => ({
  approve: t('Approved locally', 'Aprovada para uso local'),
  draft: t('Pending review', 'Aguardando revisão'),
  dismiss: t('Dismissed', 'Arquivada'),
  withdraw: t('Withdrawn', 'Retirada'),
})[state]
export const dateLabel = value => value ? new Intl.DateTimeFormat(pt.value ? 'pt-BR' : 'en', {
  day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit',
}).format(new Date(value)) : ''
const templates = [...starters.map(s => s.document), ...examples]
export function originLabel(row, skills, doc = row.doc) {
  if (row.saved?.origin) return row.saved.origin.kind === 'document'
    ? t('Document delivery', 'Entrega de documento') : t('Code delivery', 'Entrega de código')
  const profile = doc.source.match(/^Local profile skill (.+) at version (.+)$/)
  if (profile) {
    const name = skills.find(entry => entry.name === profile[1])?.spec.displayName
    return [t('Profile copy', 'Cópia de perfil'), name, 'v' + profile[2]].filter(Boolean).join(' · ')
  }
  const model = templates.find(item => item.source === doc.source)
  if (model) return [t('Template', 'Modelo'), model.title !== doc.title && templateTitle(model, pt.value),
    model.version !== doc.version && 'v' + model.version].filter(Boolean).join(' · ')
  return t('Written here', 'Criação manual')
}
