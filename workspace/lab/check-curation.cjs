/* Exercise the compiled curator workspace with an offline project fixture. */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const shots = process.env.HT_CURATION_SHOTS
const digest = 'a'.repeat(64)
const created = '2026-12-23T12:00:00Z'
const profile = { name: 'review-code', spec: {
  category: 'Skill', displayName: 'Revisar alterações de código', version: '2.1.0',
  capabilities: ['code.review'], settings: { instructions: 'Preserve a interface pública.' },
} }
function item(title, kind, revision, state, tag) {
  return {
    item: 'internal-' + tag, digest: tag.repeat(64), revision, state, history: [], reviews: [], created, author: 'operador',
    publishedDigest: state === 'approve' ? tag.repeat(64) : null,
    document: { title, kind, version: '1.' + revision + '.0', name: 'internal-' + tag, capability: kind === 'Skill' ? 'tests.design' : '',
      body: 'Confira a revisão usada no teste.', applies: 'Ao revisar uma mudança.', exception: 'Fora de produção.', source: 'Manual do projeto' },
  }
}
function delivery(name, request, memory = 'enabled') {
  return {
    metadata: { name, uid: name, generation: 1, resourceVersion: '2', creationTimestamp: created },
    spec: { requestedBy: 'operator', request },
    status: { classification: 'document', phase: 'Succeeded', observedGeneration: 1, executionId: 'run-' + name,
      plan: { adaptation: { memory }, agent: 'writer', components: [] },
      run: { result: 'Guia de migração', executionId: 'run-' + name, toolCalls: [] } },
    deliveryReview: { digest, profiles: ['docs'], proposals: [], items: [], inputs: [], criteria: [] },
  }
}
async function open(t, { learning = true, empty = false, older = 0 } = {}) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale: 'pt-BR',
    viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' })
  page.setDefaultTimeout(4500)
  const errors = [], posts = [], reads = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  page.on('pageerror', error => errors.push(error.message))
  const session = { codexPilot: true, display: 'Operador', owner: 'operator', projectName: 'HybridTeam', namespace: 'engenharia',
    readTasks: true, proposeCases: true, localMemory: true, codexLearning: learning }
  const memory = empty ? [] : [
    item('Verificar mudanças na API', 'Skill', 3, 'approve', 'b'),
    item('Critérios para uma entrega de código', 'Knowledge', 2, 'approve', 'c'),
    item('Conferir a versão usada no teste', 'Skill', 1, 'approve', 'd'),
    item('Comparar resultados de busca', 'Skill', 2, 'draft', 'e'),
  ]
  const tasks = [
    delivery('one', 'Preparar o guia de migração'),
    delivery('two', 'Revisar exemplos da documentação'),
    delivery('off', 'Memória desativada', 'disabled'),
    delivery('stale', 'Sem comprovante válido'),
    delivery('other', 'De outra pessoa'),
    delivery('failed', 'Execução interrompida'),
  ]
  tasks[3].deliveryReview.unavailable = true
  tasks[4].spec.requestedBy = 'different-owner'
  tasks[5].status.phase = 'Failed'
  for (let i = 0; i < older; i++) tasks.push(delivery('older-' + i, 'Entrega anterior ' + i))
  const list = tasks.map(task => ({
    name: task.metadata.name, request: task.spec.request, owner: task.spec.requestedBy,
    phase: task.status.phase, hasRun: true, created, executionId: task.status.executionId,
  }))
  await page.route('**/*', route => {
    const req = route.request(), url = new URL(req.url()), key = url.pathname
    if (url.origin === origin && req.method() === 'GET') {
      if (key === '/') return route.fulfill({ path: path.join(dist, 'index.html'), contentType: 'text/html' })
      if (key.startsWith('/assets/')) return route.fulfill({ path: path.join(dist, key) })
      reads.push(key)
      const data = { '/api/session': session, '/api/catalog': [profile], '/api/memory': memory, '/api/tasks': list }
      if (data[key]) return route.fulfill({ json: data[key] })
      const task = tasks.find(entry => key === '/api/tasks/' + entry.metadata.name)
      if (task) return route.fulfill({ json: task })
      const name = key.match(/^\/api\/memory\/learning\/(one|two)$/)?.[1]
      if (name) return route.fulfill({ json: { state: 'ready', model: 'local', effort: 'medium',
        receipt: digest, execution: 'run-' + name, input: { summary: name === 'one' ? 'Guia de migração' : 'Como usar a API',
          reviewCriteria: ['Preservar os exemplos atuais.'], limits: ['Sem alterações no repositório.'] } } })
    }
    if (url.origin === origin && req.method() === 'POST' && key === '/api/memory/save') {
      const body = req.postDataJSON()
      posts.push(body)
      const row = { ...item('', 'Skill', 1, 'draft', 'f'), document: body.document }
      memory.unshift(row)
      return route.fulfill({ json: row })
    }
    errors.push(req.method() + ' ' + key)
    return route.abort()
  })
  await page.goto(origin + '/#/curation')
  const button = name => page.getByRole('button', { name, exact: true })
  await button('Novo rascunho').waitFor()
  await button('Biblioteca').waitFor()
  return { page, button, posts, reads, session }
}
async function checkContrast(page) {
  const ratios = await page.locator('.cur-tabs [aria-current], .cur-status, .cur-header .primary').evaluateAll(nodes => {
    const luminance = color => {
      const [r,g,b] = color.match(/[\d.]+/g).map(v => Number(v) / 255)
        .map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
      return .2126 * r + .7152 * g + .0722 * b
    }
    return nodes.map(el => {
      const style = getComputedStyle(el)
      const fg = luminance(style.color), bg = luminance(style.backgroundColor)
      return (Math.max(fg,bg) + .05) / (Math.min(fg,bg) + .05)
    })
  })
  assert.ok(ratios.length >= 3 && ratios.every(value => value >= 4.5), 'Text contrast ' + ratios)
}
async function capture(page, filename, width = 1440, colorScheme = 'light') {
  await page.setViewportSize({ width, height: 900 })
  await page.emulateMedia({ colorScheme, reducedMotion: 'reduce' })
  await page.evaluate(() => document.fonts.ready)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), filename)
  assert.deepEqual(await page.locator('.cur-row, .cur-sheet, .cur-tabs, .cur-fields, .model, .learning')
    .evaluateAll(nodes => nodes.filter(e => e.scrollWidth > e.clientWidth + 1).map(e => e.className)), [])
  if (shots) await page.screenshot({ path: path.join(shots, filename + '.png'), fullPage: true })
}

test('one named draft survives navigation, duplicate attempts and cancellation in Portuguese', async t => {
  const { page, button, posts } = await open(t)
  const name = page.getByLabel('Nome', { exact: true })
  const version = page.getByLabel('Versão', { exact: true })
  const create = button('Criar rascunho')
  const row = title => page.locator('button.cur-row').filter({ hasText: title })
  assert.equal(await row('Verificar mudanças na API').count(), 1)
  assert.equal(await row('Comparar resultados de busca').count(), 0)
  assert.doesNotMatch(await page.locator('.curation').innerText(), /internal-|Untitled|Draft ID/)
  await capture(page, 'biblioteca')
  await checkContrast(page)
  await capture(page, 'biblioteca-escura', 1280, 'dark')
  await checkContrast(page)
  await capture(page, 'biblioteca-celular', 390)
  await capture(page, 'biblioteca-compacta', 320)
  await page.setViewportSize({ width: 1366, height: 900 })
  await button('Novo rascunho').dblclick()
  assert.ok(await create.isDisabled())
  await name.fill('   ')
  assert.ok(await create.isDisabled())
  await name.fill('---')
  assert.ok(await create.isDisabled())
  await button('Cancelar').click()
  await button('Rascunhos').click()
  assert.equal(await page.locator('.cur-row').count(), 1)
  await button('Novo rascunho').click()
  await name.fill('Revisar uma entrega')
  await version.fill('2.1')
  assert.ok(await create.isDisabled())
  await version.fill('2.1.0')
  await capture(page, 'criar-rascunho')
  await capture(page, 'criar-rascunho-celular', 320)
  await create.dblclick()
  const instructions = page.getByLabel('Instruções para o agente')
  await instructions.fill('Preservar esta edição local.')
  await button('Voltar').click()
  assert.equal(await row('Revisar uma entrega').count(), 1)
  assert.match(await row('Revisar uma entrega').innerText(), /2\.1\.0.*Criação manual.*Alterações não salvas/s)
  await capture(page, 'rascunhos')
  await checkContrast(page)
  await button('Novo rascunho').click()
  await name.fill('   REVISAR   uma entrega  ')
  await version.fill('2.1.0')
  assert.ok(await create.isDisabled())
  await capture(page, 'duplicidade')
  await button('Abrir item existente').click()
  assert.equal(await instructions.inputValue(), 'Preservar esta edição local.')
  await version.fill('1.2.0')
  await name.fill('Comparar resultados de busca')
  assert.ok(await button('Conferir rascunho').isDisabled())
  await button('Voltar').click()
  assert.equal(await row('Comparar resultados de busca').count(), 1)
  await row('Revisar uma entrega').click()
  assert.equal(await name.inputValue(), 'Comparar resultados de busca')
  assert.equal(await instructions.inputValue(), 'Preservar esta edição local.')
  await name.fill('Revisar uma entrega')
  await version.fill('2.1.0')
  await button('Voltar').click()
  await button('Modelos').click()
  await page.getByRole('heading', { name: 'Projetar um painel do SUSE Observability' }).waitFor()
  await capture(page, 'modelos')
  await capture(page, 'modelos-celular', 390)
  await button('Skills de perfil').click()
  await capture(page, 'perfil')
  await button('Copiar Revisar alterações de código').click()
  assert.match(await page.locator('.create').innerText(), /Perfil · Revisar alterações de código · v2\.1\.0/)
  await create.click()
  assert.equal(await instructions.inputValue(), 'Preserve a interface pública.')
  await button('Descartar rascunho').click()
  await button('Cancelar').click()
  assert.equal(await instructions.inputValue(), 'Preserve a interface pública.')
  await button('Descartar rascunho').click()
  await button('Confirmar descarte').click()
  await row('Revisar uma entrega').click()
  assert.equal(await instructions.inputValue(), 'Preservar esta edição local.')
  assert.deepEqual(posts, [])
})

test('delivery details are checked in bounded groups, with older items available on request', async t => {
  const { page, button, reads, posts } = await open(t, { older: 10 })
  await button('Entregas').click()
  await page.getByRole('link', { name: /Entrega anterior 7/ }).waitFor()
  assert.equal(reads.filter(key => key.startsWith('/api/tasks/')).length, 12)
  await button('Conferir entregas anteriores').click()
  await page.getByRole('link', { name: /Entrega anterior 9/ }).waitFor()
  assert.equal(await page.locator('a.cur-row').count(), 12)
  assert.equal(reads.filter(key => key.startsWith('/api/tasks/')).length, 14)
  assert.equal(await button('Conferir entregas anteriores').count(), 0)
  assert.deepEqual(posts, [])
})

test('a note is private until a separate explicit review and keeps its title and version', async t => {
  const { page, button, posts } = await open(t, { learning: false, empty: true })
  assert.equal(await button('Entregas').count(), 0)
  await capture(page, 'biblioteca-vazia')
  await button('Novo rascunho').click()
  await page.getByRole('radio', { name: /Nota de conhecimento/ }).check()
  await page.getByLabel('Nome', { exact: true }).fill('Medições de latência')
  await button('Criar rascunho').press('Enter')
  await page.getByLabel('Onde isso se aplica?').fill('Ao comparar execuções.')
  await page.getByLabel('O que a equipe precisa saber?').fill('Confira as condições de teste.')
  await page.getByLabel('Quando isso não vale?').fill('Quando a carga muda.')
  await page.getByLabel('Fonte e revisão').fill('Manual de desempenho')
  await button('Conferir rascunho').click()
  assert.deepEqual(posts, [])
  await button('Salvar revisão privada').click()
  await button('Aprovar para uso local').waitFor()
  assert.deepEqual(posts, [{ document: {
    kind: 'Knowledge', name: 'medicoes-de-latencia', title: 'Medições de latência', version: '1.0.0', capability: '',
    body: 'Confira as condições de teste.', applies: 'Ao comparar execuções.', exception: 'Quando a carga muda.', source: 'Manual de desempenho',
  } }])
  await button('Voltar para Rascunhos').click()
  await button('Biblioteca').click()
  assert.ok(await page.getByText('Nenhuma revisão aprovada').isVisible())
  await button('Rascunhos').click()
  assert.equal(await page.locator('button.cur-row').count(), 1)
  assert.equal(posts.length, 1)
})

test('only eligible deliveries appear and navigation never carries consent into another request', async t => {
  const { page, button, reads, posts } = await open(t)
  const panel = page.getByRole('region', { name: 'Proposta de aprendizado' })
  assert.equal(await panel.count(), 0)
  assert.ok(!reads.includes('/api/tasks'))
  await button('Entregas').click()
  await page.getByRole('link', { name: /Preparar o guia/ }).waitFor()
  assert.equal(await page.locator('a.cur-row').count(), 2)
  assert.ok(!reads.some(key => /tasks\/(failed|other)|memory\/learning/.test(key)))
  await capture(page, 'entregas')
  await page.getByRole('link', { name: /Preparar o guia/ }).click()
  await panel.getByRole('checkbox').waitFor()
  assert.equal(new URL(page.url()).hash, '#/curation?task=one')
  assert.ok(await button('Pedir proposta ao Codex').isDisabled())
  await capture(page, 'proposta')
  await capture(page, 'proposta-celular', 320)
  await panel.getByRole('checkbox').check()
  await page.goto(origin + '/#/curation?task=two')
  await panel.getByText('Como usar a API').waitFor()
  assert.equal(await panel.getByRole('checkbox').isChecked(), false)
  assert.ok(await button('Pedir proposta ao Codex').isDisabled())
  await page.goto(origin + '/#/curation?task=off')
  await page.getByText('Não há comprovante elegível para esta entrega.').waitFor()
  await page.goto(origin + '/#/curation?task=other')
  await page.getByText('Não há comprovante elegível para esta entrega.').waitFor()
  assert.equal(await panel.count(), 0)
  assert.deepEqual(reads.filter(x => x.includes('memory/learning')), ['/api/memory/learning/one', '/api/memory/learning/two'])
  assert.deepEqual(posts, [])
})
