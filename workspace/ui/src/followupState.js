import { t } from './locale.js'

export function verifiedDecision(report, decision) {
  return report.reviewedDigest === report.digest &&
    (decision?.followupDigest || '') === (report.followups?.digest || '')
}

export const inFlight = row => ['planning', 'running'].includes(row.state)

export function runnerLabel(runner) {
  if (runner === 'Kubernetes · Python unittest') return 'Kubernetes'
  if (runner === 'Bubblewrap · Python unittest') return 'Local'
  return t('Environment unknown', 'Ambiente desconhecido')
}

export const comparisons = (report, id) => (report.followups?.items || [])
  .filter(row => row.criterion === id && row.state === 'completed')

export function scores(observation) {
  if (!observation) return []
  return ['original', 'candidate'].filter(key => observation[key]).map(key => {
    const rows = observation[key]
    const passed = rows.filter(row => row.state === 'passed').length
    const failed = rows.filter(row => row.state === 'failed').length
    const unknown = rows.length - passed - failed
    return {
      key, label: key === 'original' ? t('Original', 'Original') : t('Delivery', 'Entrega'),
      count: passed + '/' + rows.length, passed, failed, unknown,
      tone: failed ? 'failure' : unknown ? 'warning' : 'pass',
    }
  })
}

export function byPriority(items) {
  const order = ['failure','warning','neutral','pass']
  return [...items].sort((a,b) => order.indexOf(testState(a).tone) - order.indexOf(testState(b).tone))
}

export function testState(row) {
  const results = row.observation?.candidate || []
  if (row.state === 'completed') {
    if (results.some(r => r.state === 'failed'))
      return { tone: 'failure', text: t('Assertion failed', 'Teste falhou') }
    if (results.length && results.every(r => r.state === 'passed')) {
      if (row.observation.original?.some(r => !['passed','failed'].includes(r.state)))
        return { tone:'warning', text:t('Delivery passed, baseline incomplete', 'Entrega passou, original inconclusivo') }
      const both = row.observation.original?.every(r => r.state === 'passed')
      return { tone: 'pass', text: both ? t('Both versions passed', 'Passou nas duas versões')
        : t('Delivery passed', 'Passou na entrega') }
    }
    return { tone: 'warning', text: t('Inconclusive', 'Inconclusivo') }
  }
  if (row.state === 'failed') return { tone:'warning', text:t('No verified result','Sem resultado verificado') }
  const labels = {
    planning: t('Designing test', 'Preparando teste'),
    running: t('Testing', 'Executando teste'),
    proposed: t('Not run', 'Não executado'),
    abstained: t('No test proposed', 'Sem proposta'),
  }
  return { tone: 'neutral', text: labels[row.state] || t('Unknown', 'Desconhecido') }
}
