import dashboard from './skills/suse-dashboard-design/SKILL.md?raw'
import collector from './skills/otel-collector-review/SKILL.md?raw'
import obs from './skills/obs-build-plan/SKILL.md?raw'
import ibs from './skills/ibs-build-plan/SKILL.md?raw'

// Only the four bundled files use this exact Curation export format.
function starter(label, capability, raw) {
  const instructions = raw.replaceAll('\r\n', '\n')
  const match = instructions.match(/^---\nname: (.+)\ndescription: (.+)\nmetadata:\n  version: (.+)\n---\n\n# (.+)\n\n([\s\S]+?)\n\n## Limits\n\n([\s\S]+?)\n\n## Source\n\n(.+)\n$/)
  if (!match) throw new Error('Invalid bundled skill format for ' + label)
  const [, name, applies, version, title, body, exception, source] = match
  return { label, instructions, document: {
    kind: 'Skill', name: JSON.parse(name), applies: JSON.parse(applies), version: JSON.parse(version),
    title, body, exception, source, capability,
  } }
}

export const starters = [
  starter('SUSE Observability', 'observability.dashboard.design', dashboard),
  starter('OpenTelemetry', 'otel.pipeline.review', collector),
  starter('Public OBS', 'obs.build.prepare', obs),
  starter('Internal IBS', 'ibs.build.prepare', ibs),
]

// Descriptions for browsing only. Never translate a source document or its exported instructions.
const portuguese = {
  'suse-dashboard-design': ['Projetar um painel do SUSE Observability', 'Planeje consultas, valores esperados e testes com métricas observadas.'],
  'otel-collector-review': ['Revisar o OpenTelemetry Collector', 'Identifique sinais ausentes, exportações em duplicidade e problemas de compatibilidade.'],
  'obs-build-plan': ['Preparar um build no openSUSE OBS', 'Planeje a geração de um RPM ou analise o registro de uma compilação.'],
  'ibs-build-plan': ['Preparar um build no SUSE IBS', 'Defina o produto, a versão, o repositório e a arquitetura para uma compilação interna.'],
  'reconcile-usage-reports': ['Comparar relatórios de consumo', 'Confira se os comprovantes da API e as métricas do Prometheus registram os mesmos totais.'],
  'delivery-token-accounting': ['Como contar tokens por entrega', 'Entenda o que muda entre uma contagem zerada, uma leitura ausente e um valor em cache.'],
}

export const templateTitle = (doc, pt) => pt ? portuguese[doc.name]?.[0] || doc.title : doc.title
export const templatePurpose = (doc, pt) => pt ? portuguese[doc.name]?.[1] || doc.applies : doc.applies
