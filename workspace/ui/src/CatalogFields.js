import {
  Bot, Cpu, Terminal, MonitorCheck, BookOpen, Wrench, ShieldCheck, Cable, Database, Layers3,
  FileCode2, FilePenLine, ClipboardList,
} from 'lucide-vue-next'
import { t } from './locale.js'

const types = {
  Agent: ['Agent', 'Agente', Bot],
  Model: ['Model', 'Modelo', Cpu],
  Harness: ['Harness', 'Executor', Terminal],
  Runtime: ['Runtime', 'Ambiente', MonitorCheck],
  Skill: ['Skill', 'Skill', BookOpen],
  Tool: ['Tool', 'Ferramenta', Wrench],
  Integration: ['Integration', 'Integração', Cable],
  KnowledgeSource: ['Knowledge source', 'Fonte de conhecimento', Database],
  Permission: ['Permission', 'Permissão', ShieldCheck],
  Case: ['Case', 'Caso', ClipboardList],
}
export const typeName = key => types[key] ? t(...types[key]) : key
export function entryIcon({ category, capabilities = [] }) {
  if (category === 'Agent' && capabilities.includes('code.revise')) return FileCode2
  if (category === 'Agent' && capabilities.includes('docs.write')) return FilePenLine
  return types[category]?.[2] || Layers3
}

const capabilities = {
  'code.revise': ['Revise code', 'Alterar código'],
  'code.review': ['Review code', 'Revisar código'],
  'docs.write': ['Write documents', 'Redigir documentos'],
  'evidence.prepare': ['Prepare evidence', 'Preparar evidências'],
  'tests.design': ['Design tests', 'Planejar testes'],
  'python.test': ['Run Python tests', 'Executar testes em Python'],
  'text.generate': ['Generate text', 'Gerar texto'],
  'engineering.deliver': ['Prepare engineering work', 'Preparar entregas de engenharia'],
  'design.compare': ['Compare designs', 'Comparar soluções'],
  'ci.summarize': ['Summarize CI reports', 'Resumir relatórios de CI'],
  'ci.read-report': ['Read CI reports', 'Ler relatórios de CI'],
  'ci.cite-marker': ['Cite evidence markers', 'Citar marcadores de evidência'],
  'task.clarify': ['Clarify requests', 'Esclarecer pedidos'],
  'issue.read-title': ['Read linked issue titles', 'Ler títulos de issues relacionadas'],
}
export const capabilityName = key => capabilities[key] ? t(...capabilities[key]) : key

const fields = {
  requestedModel: ['Requested model', 'Modelo solicitado'],
  effort: ['Reasoning effort', 'Esforço de raciocínio'],
  shell: ['Shell', 'Shell'], access: ['Access', 'Acesso'], output: ['Output', 'Saída'],
  test: ['Check', 'Verificação'], mode: ['Run mode', 'Modo de execução'],
  purpose: ['Purpose', 'Finalidade'], role: ['Role', 'Função'], delivery: ['Delivery', 'Entrega'],
  externalTools: ['External tools', 'Ferramentas externas'], tools: ['Tools', 'Ferramentas'],
  limits: ['Limits', 'Limites'], input: ['Input', 'Entrada'], modelEntry: ['Model entry', 'Modelo do catálogo'],
  model: ['Model identifier', 'Identificador do modelo'], provider: ['Provider name', 'Provedor'],
  api: ['Inference API', 'API de inferência'], apiFormat: ['API format', 'Formato de API'],
  endpoint: ['Endpoint', 'Endpoint'], executorBinding: ['Runtime ModelConfig', 'ModelConfig no ambiente'],
  runtimeBinding: ['Runtime RemoteMCPServer', 'RemoteMCPServer no ambiente'],
  projectBinding: ['Project binding', 'Vínculo do projeto'], projectProtocol: ['Project protocol', 'Protocolo do projeto'],
  quantization: ['Quantization', 'Quantização'], credentialSecret: ['Credential Secret name', 'Nome do Secret da credencial'],
  instructions: ['Instructions supplied to the executor', 'Instruções fornecidas ao executor'],
  scopeRequiredTerms: ['Required phrases for this skill', 'Expressões exigidas para a skill'],
  scopeExcludedTerms: ['Exclude this skill when any phrase occurs', 'Excluir a skill se ocorrer uma destas expressões'],
  transport: ['Transport', 'Transporte'], gateway: ['Gateway revision', 'Revisão do gateway'],
  operation: ['Operation name', 'Operação'], destination: ['Destination resource', 'Recurso de destino'],
  requiredGrant: ['Permission revision', 'Revisão da permissão'], site: ['Project provider', 'Provedor do projeto'],
  project: ['Repository or tracker project', 'Repositório ou projeto'], ref: ['Branch or ref', 'Branch ou referência'],
  record: ['Record identifier', 'Identificador do registro'], resource: ['Resource', 'Recurso'],
  key: ['Content key or path', 'Chave ou caminho do conteúdo'], subject: ['Destination identity', 'Identidade no destino'],
  namespace: ['Namespace', 'Namespace'], resourceName: ['Resource name', 'Nome do recurso'], verb: ['Allowed verb', 'Verbo permitido'],
  briefAgent: ['Installed agent name', 'Nome do agente instalado'], briefTemplate: ['Installed template name', 'Nome do modelo instalado'],
  evidenceSkill: ['Evidence skill name', 'Skill de evidência'], protocol: ['Protocol', 'Protocolo'],
  sandboxClass: ['Sandbox class', 'Classe de isolamento'], workerPool: ['Worker pool', 'Grupo de execução'],
  workerImage: ['Worker image', 'Imagem de execução'], harnessRef: ['Harness reference', 'Referência do executor'],
  responseFormat: ['Response format', 'Formato da resposta'], implementation: ['Implementation', 'Implementação'],
  templateType: ['Template type', 'Tipo de modelo'], contentType: ['Content type', 'Tipo de conteúdo'],
  applicability: ['When to use', 'Quando usar'], counterexample: ['When to avoid', 'Quando evitar'],
}
export function fieldName(key, label) {
  const words = key.replace(/([a-z])([A-Z])/g, '$1 $2').replace(/_/g, ' ')
  if (!fields[key]) return label || words.charAt(0).toUpperCase() + words.slice(1)
  return t(label || fields[key][0], fields[key][1])
}

const values = {
  role: { Elicitation: 'Elicitação', Executor: 'Execução' },
  shell: { disabled: 'Desativado', enabled: 'Ativado' },
  access: { 'read-only': 'Somente leitura', 'read-write': 'Leitura e escrita' },
  output: { 'exact replacements': 'Substituições exatas', 'structured text': 'Texto estruturado',
    'Assertions per criterion and suite': 'Verificações por critério e para a suíte de testes' },
  effort: { max: 'Máximo', high: 'Alto', xhigh: 'Muito alto' },
  mode: { operator: 'Operador' },
  test: { 'Format and integrity': 'Formato e integridade', 'Bubblewrap · isolated Python': 'Bubblewrap · Python isolado',
    'Document integrity': 'Integridade do documento' },
  purpose: { activity: 'Atividade', mcp: 'MCP' },
  externalTools: { None: 'Nenhuma' },
}
export function fieldValue(key, value) {
  if (typeof value === 'boolean') return value ? t('Yes', 'Sim') : t('No', 'Não')
  if (typeof value === 'object') return JSON.stringify(value, null, 2)
  if (values[key] && Object.hasOwn(values[key], value)) return t(value, values[key][value])
  return value
}

export function stateName(value) {
  const states = {
    'Pending review': 'Em revisão', 'Approval unverified': 'Aprovação não verificada',
    'Review unverified': 'Revisão não verificada', Approved: 'Aprovada', Rejected: 'Rejeitada',
  }
  return t(value, states[value] || value)
}

// Use only exact pins. Older snapshots store execution settings on the component alone.
export function configuration(entry, byName) {
  const { category, settings = {}, componentVersions = {} } = entry.spec
  if (category !== 'Agent') return settings
  const parts = Object.entries(componentVersions).flatMap(([name, version]) => {
    const part = byName.get(name)?.spec
    return part && part.version === version && !entry.spec.componentConditions?.[name] ? [part] : []
  })
  const result = {}
  for (const [type, keys] of [
    ['Model', ['requestedModel', 'model', 'effort', 'provider']],
    ['Harness', ['shell', 'access', 'output', 'externalTools', 'responseFormat']],
    ['Runtime', ['test', 'mode', 'sandboxClass']],
  ]) {
    const matches = parts.filter(part => part.category === type)
    if (matches.length !== 1) continue
    for (const key of keys) {
      const value = matches[0].settings?.[key]
      if (value != null) result[key] = value
    }
  }
  return { ...result, ...settings }
}

export function compactFacts(spec) {
  const s = spec.settings || {}
  switch (spec.category) {
    case 'Model': return [s.provider, s.model, s.effort && t('Effort', 'Esforço') + ' · ' + fieldValue('effort', s.effort)]
    case 'Harness': return [fieldValue('output', s.output), fieldValue('access', s.access), s.responseFormat]
    case 'Runtime': return [fieldValue('test', s.test), s.sandboxClass, s.workerPool]
    case 'Integration': return [s.project, s.ref, s.transport]
    case 'Tool': return [s.operation || fieldValue('output', s.output), s.destination]
    case 'Permission': return [s.verb, s.resource, s.resourceName]
    case 'KnowledgeSource': return [s.resource, s.key]
    default: return (spec.capabilities || []).map(capabilityName)
  }
}

// Keep names and authored content as recorded. Translate only fixed pilot copy.
const localDescriptions = new Map([
  ["Read a synchronized issue title from the task's pinned connection.",
    'Lê o título sincronizado de uma issue na conexão vinculada à tarefa.'],
  ['Only explicitly referenced issues on the same connection. No writes.',
    'Só permite ler issues citadas explicitamente na mesma conexão.'],
  ['Ask a question or propose an editable task brief.', 'Faz perguntas ou propõe uma definição da tarefa que a pessoa pode editar.'],
  ['Clarify the task and propose an editable acceptance check for the developer to confirm.',
    'Esclarece a tarefa e propõe um critério de aceite para revisão.'],
  ['Propose edits to one supplied Python file. The operator checks the patch in isolation.',
    'Propõe alterações em um arquivo Python fornecido. O operador testa a mudança em ambiente isolado.'],
  ['Propose a change within the supplied Python modules. The operator checks it in isolation.',
    'Propõe alterações nos módulos Python fornecidos. O operador testa a mudança em ambiente isolado.'],
  ['Propose a scoped change and verify both versions in separate Kubernetes Jobs.',
    'Propõe uma alteração dentro do escopo e testa as duas versões em Jobs separados no Kubernetes.'],
  ['Draft text in Studio from the confirmed inputs. No tools or external writes.',
    'Redige um texto a partir dos insumos confirmados, sem usar ferramentas nem gravar fora da tarefa.'],
  ['Public GitHub reads for the local pilot. No project approval is recorded.',
    'Consulta dados públicos do GitHub no piloto local. Não há aprovação registrada pelo projeto.'],
  ['Local Codex profile recorded in this batch.', 'Perfil local do Codex registrado neste lote.'],
])
export function descriptionText(spec) {
  const text = spec.description
  return t(text, localDescriptions.get(text) || text)
}
