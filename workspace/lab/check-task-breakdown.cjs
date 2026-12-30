/* Render real delivery contracts with a simulated managed executor and review. */
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const files = path.join(__dirname, '../../charts/hybridteam-catalog/files')
const origin = 'https://studio.test'
const executor = 'engineering-executor'
const receipt = 'c'.repeat(64)

function preview(task, brief) {
  return JSON.parse(execFileSync('python3', ['-B', '-c',
    'import json, sys; from hybridteam_workspace.delivery_profiles import contract_preview; print(json.dumps(contract_preview(*json.load(sys.stdin))))',
  ], { cwd: path.join(__dirname, '..'), encoding: 'utf8', input: JSON.stringify([task, brief]) }))
}

async function capture(page, element, name) {
  await page.evaluate(() => document.fonts.ready)
  assert.ok(await element.evaluate(el => el.scrollWidth <= el.clientWidth))
  if (process.env.HT_BREAKDOWN_SHOTS)
    await element.screenshot({ path: path.join(process.env.HT_BREAKDOWN_SHOTS, name + '.png') })
}

function planned(pt, mode) {
  const requests = pt ? {
    mixed: 'Revise o contrato da API e escreva um guia de migração.',
    ambiguous: 'Revise a API e, se necessário, escreva um guia de migração.',
    grouped: 'Proponha uma correção e escreva testes de regressão.',
    single: 'Revise o contrato da API.',
  } : {
    mixed: 'Review the API contract and write a migration guide.',
    ambiguous: 'Review the API and, if needed, write a migration guide.',
    grouped: 'Propose a patch and write regression tests.',
    single: 'Review the API contract.',
  }
  const brief = { outcome: requests[mode], context: 'API v2', constraints: 'Use supplied information.',
    acceptance: 'Identify the change.\nExplain the impact.\nCite the contract.' }
  const requirements = { source: 'brief' }
  const capabilities = mode === 'grouped' ? ['code.revise', 'tests.design'] : ['code.review', 'evidence.prepare']
  if (mode === 'mixed' || mode === 'ambiguous') capabilities.push('docs.write')
  const deliveryContract = JSON.parse(execFileSync('python3', ['-B', '-c',
    'import json, sys; from task_contract import delivery_contract; print(json.dumps(delivery_contract(*json.load(sys.stdin))))',
  ], { cwd: files, encoding: 'utf8', input: JSON.stringify([brief, requirements, capabilities]) }))
  for (const part of deliveryContract.workItems || [])
    assert.deepEqual(Object.keys(part).sort(), ['capability', 'deliverable', 'id', 'state'])
  return {
    metadata: { name: 'demo', uid: 'task-uid', generation: 1, resourceVersion: '1' },
    spec: { request: brief.outcome, requestedBy: 'developer', brief, requirements },
    status: { phase: 'Planned', observedGeneration: 1, classification: 'engineering',
      plan: { agent: executor, ready: true, source: 'brief', components: [], deliveryContract } },
  }
}

function complete(task) {
  const contract = task.status.plan.deliveryContract
  const criteria = Object.entries(contract.criterionIds).map(([id, text]) => ({ id, text, expected: [] }))
  task.metadata.resourceVersion = '2'
  task.deliveryReview = { digest: receipt, profiles: ['review'], criteria, items: [], inputs: [], proposals: [] }
  Object.assign(task.status, { phase: 'Succeeded', executionId: 'run-demo',
    run: { agent: executor, executionId: 'run-demo', result: 'Review findings', checks: [], toolCalls: [] } })
}

async function verifyParts(page, pt, mode) {
  const names = await page.locator('.config .agent-title').allTextContents()
  assert.deepEqual(names.map(name => name.trim()), [executor])
  const panel = page.locator('.breakdown')
  if (mode === 'single' || mode === 'grouped') return assert.equal(await panel.count(), 0)
  const ambiguous = mode === 'ambiguous'
  const guide = pt ? 'Guia de migração' : 'Migration guide'
  const api = pt ? 'Revisão da API' : 'API review'
  assert.deepEqual(await panel.locator('li strong').allTextContents(), ambiguous ? [] : [api, guide])
  assert.deepEqual(await panel.locator('li code').allTextContents(), ambiguous ? [] : ['code.review', 'docs.write'])
  if (!ambiguous) {
    assert.match(await panel.innerText(), pt ? /impacto nos clientes/ : /impact on clients/)
    assert.match(await panel.innerText(), pt ? /exemplos de antes e depois/ : /old and new examples/)
  }
  assert.equal(await panel.getByText(pt ? 'Escopo a confirmar' : 'Scope to confirm', { exact: true }).count(),
    ambiguous ? 1 : 0)
  assert.equal(await panel.locator('button, input, select, textarea, a').count(), 0)
  assert.doesNotMatch(await panel.innerText(), /depend|requires|prerequisite|pré-requisito|→|\bC\d+\b|run-demo/i)
  assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth))
}

for (const locale of ['pt-BR', 'en-US']) {
  test(locale + ' proposals keep one managed executor, dispatch and owner assessment', async t => {
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
    t.after(() => browser.close())
    const pt = locale === 'pt-BR'
    const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale,
      viewport: { width: pt ? 390 : 1440, height: 960 } })
    page.setDefaultTimeout(4000)
    const session = { owner: 'developer', display: 'Developer', readTasks: true, editTasks: true,
      projectName: 'Engineering', namespace: 'engineering', rancher: 'https://rancher.test' }
    const errors = []
    const actions = []
    let task
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => {
      const request = route.request()
      const { origin: host, pathname } = new URL(request.url())
      if (host === origin && request.method() === 'GET') {
        if (pathname === '/' || pathname.startsWith('/assets/'))
          return route.fulfill({ path: path.join(dist, pathname === '/' ? 'index.html' : pathname) })
        const responses = { '/api/session': session, '/api/catalog': [], '/api/tasks/demo': task }
        if (responses[pathname]) return route.fulfill({ json: responses[pathname] })
      }
      if (host === origin && pathname === '/api/tasks/demo/actions' && request.method() === 'POST') {
        const action = request.postDataJSON()
        actions.push(action)
        if (action.action === 'run') complete(task)
        if (action.action === 'evaluate') task.status.evaluation = { ...action, by: session.owner }
        return route.fulfill({ json: task })
      }
      errors.push(request.method() + ' ' + pathname)
      return route.abort()
    })
    for (const mode of ['mixed', 'ambiguous', 'single', 'grouped']) {
      actions.length = 0
      task = planned(pt, mode)
      if (page.url().startsWith(origin)) await page.reload()
      else await page.goto(origin + '/#/task/demo')
      const dispatch = page.locator('.config button.primary')
      await dispatch.waitFor()
      await verifyParts(page, pt, mode)
      if (mode === 'mixed' || mode === 'ambiguous')
        await capture(page, page.locator('.breakdown'), locale + '-' + mode)
      assert.equal(await dispatch.count(), 1)
      await dispatch.click()
      const review = page.locator('#owner-evaluation form')
      await review.waitFor()
      assert.equal(await review.count(), 1)
      assert.equal(await dispatch.count(), 0)
      await verifyParts(page, pt, mode)
      const comment = 'Check the missing example.'
      await review.locator('select').selectOption('needs-work')
      await review.locator('textarea').fill(comment)
      await review.locator('button').click()
      await page.locator('#owner-evaluation strong').waitFor()
      assert.equal(await review.count(), 0)
      assert.deepEqual(actions, [
        { action: 'run', uid: 'task-uid', revision: '1' },
        { action: 'evaluate', uid: 'task-uid', revision: '2', verdict: 'needs-work', comment, evidenceDigest: receipt },
      ])
      assert.deepEqual(errors, [])
    }
  })

  test(locale + ' live scope follows the draft without granting work or creating tasks', async t => {
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
    t.after(() => browser.close())
    const pt = locale === 'pt-BR'
    const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale,
      viewport: { width: pt ? 390 : 1440, height: 960 } })
    page.setDefaultTimeout(5000)
    const session = { owner: 'developer', display: 'Developer', readTasks: true, editTasks: true,
      projectName: 'Engineering', codexPilot: true, documentTasks: true, reviewPreview: true }
    const brief = { outcome: pt ? 'Atualize as instruções.' : 'Update the instructions.',
      context: 'API v2', constraints: 'Use supplied information.',
      acceptance: pt ? 'Inclua o novo nome.\nMantenha o exemplo.' : 'Include the new name.\nKeep the example.' }
    const task = { metadata: { name: 'demo', uid: 'task-uid', generation: 1, resourceVersion: '1' },
      spec: { request: brief.outcome, requestedBy: 'developer' },
      status: { phase: 'AwaitingConfirmation', observedGeneration: 1, classification: 'document', brief,
        suggestedRequirements: { source: 'brief' } } }
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => {
      const request = route.request()
      const { origin: host, pathname } = new URL(request.url())
      if (host === origin && request.method() === 'GET') {
        if (pathname === '/' || pathname.startsWith('/assets/'))
          return route.fulfill({ path: path.join(dist, pathname === '/' ? 'index.html' : pathname) })
        const responses = { '/api/session': session, '/api/catalog': [], '/api/tasks/demo': task }
        if (responses[pathname]) return route.fulfill({ json: responses[pathname] })
      }
      if (host === origin && pathname === '/api/tasks/demo/review-preview' && request.method() === 'POST')
        return route.fulfill({ json: preview(task, request.postDataJSON()) })
      errors.push(request.method() + ' ' + pathname)
      return route.abort()
    })
    await page.goto(origin + '/#/task/demo')
    const input = page.locator('.pilot-brief textarea').first()
    const panel = page.locator('.expectations .breakdown')
    await panel.getByText(pt ? /na mesma tarefa/ : /in one task/).waitFor()
    assert.equal(await panel.locator('li').count(), 0)
    await capture(page, page.locator('.expectations'), locale + '-together')
    await input.fill(pt ? 'Escreva um README e escreva um guia de migração.' : 'Write a README and write a migration guide.')
    await panel.getByText('README', { exact: true }).waitFor()
    assert.equal(await panel.locator('li').count(), 2)
    assert.equal(await panel.locator('code, button, input, a').count(), 0)
    await capture(page, page.locator('.expectations'), locale + '-draft')
    await input.fill(pt ? 'Repasse para outra equipe após a aprovação do contrato.'
      : 'Hand off to another team after the contract is approved.')
    await panel.getByText(pt ? /Confirme quem/ : /Confirm who/).waitFor()
    assert.equal(await panel.locator('.question').count(), 2)
    assert.equal(await panel.locator('li').count(), 0)
    await capture(page, page.locator('.expectations'), locale + '-handoff')
    assert.deepEqual(errors, [])
  })
}
