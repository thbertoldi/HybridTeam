import { ChartNoAxesCombined, FileCheck2, FileText, FileCode2, Images, Workflow, TestTube2,
  ScanSearch, FileOutput, GitPullRequest, PanelsTopLeft, ClipboardCheck } from 'lucide-vue-next'
import { t } from './locale.js'

const kinds = {
  change: [GitPullRequest, 'Code change', 'Alteração de código'],
  engineering: [FileCode2, 'Engineering', 'Engenharia'],
  docs: [FileText, 'Document', 'Documento'],
  review: [ScanSearch, 'Code review', 'Revisão de código'],
  tests: [TestTube2, 'Test design', 'Plano de testes'],
  performance: [ChartNoAxesCombined, 'Performance', 'Desempenho'],
  ui: [PanelsTopLeft, 'Interface', 'Interface'],
  design: [Workflow, 'Design', 'Arquitetura'],
  infrastructure: [Workflow, 'Infrastructure', 'Infraestrutura'],
  ci: [FileCheck2, 'CI report', 'Relatório de CI'],
  general: [ClipboardCheck, 'Task', 'Tarefa'],
}
const proof = {
  patch: [FileCode2, 'File changes', 'Alterações no código'],
  screenshots: [Images, 'Before and after images', 'Capturas antes e depois'],
  lab: [Images, 'Lab comparison', 'Comparação em laboratório'],
  test: [TestTube2, 'Test results', 'Resultado dos testes'],
  measurement: [ChartNoAxesCombined, 'Comparable measurements', 'Medições comparáveis'],
  flow: [Workflow, 'Flow diagram', 'Diagrama do fluxo'],
  report: [FileCheck2, 'Source report', 'Relatório de origem'],
  document: [FileText, 'Delivered text', 'Texto entregue'],
  findings: [ScanSearch, 'Review findings', 'Constatações da revisão'],
  artifact: [FileOutput, 'Delivered work', 'Trabalho entregue'],
}
const view = ([icon, en, br]) => ({ icon, label: t(en, br) })
export function taskKind(task) {
  const status = task.status || {}
  const name = task.deliveryReview?.type || task.reviewPreview?.type || task.workType || status.reviewType || status.classification
  if (status.run?.codeChange || (task.runtimeAgent || task.agent) === 'codex-patch-author') return 'change'
  if (status.run?.document || name === 'document' || task.agent === 'codex-document-author') return 'docs'
  return name === 'ci-report' ? 'ci' : name || 'general'
}
export const workType = (task) => view(kinds[taskKind(task)] || kinds.general)
export const evidenceType = (id) => view(proof[id] || proof.artifact)
