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

function planned(pt, mode) {
  const requests = pt ? {
    mixed: 'Revise o contrato da API e escreva um guia de migração.',
    ambiguous: 'Revise a API e, se necessário, escreva um guia de migração.',
    single: 'Revise o contrato da API.',
  } : {
    mixed: 'Review the API contract and write a migration guide.',
    ambiguous: 'Review the API and, if needed, write a migration guide.',
    single: 'Review the API contract.',
  }
  const brief = { outcome: requests[mode], context: 'API v2', constraints: 'Use supplied information.',
    acceptance: 'Identify the change.\nExplain the impact.\nCite the contract.' }
  const requirements = { source: 'brief' }
  const capabilities = ['code.review', 'evidence.prepare']
  if (mode !== 'single') capabilities.push('docs.write')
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
  if (mode === 'single') return assert.equal(await panel.count(), 0)
  const ambiguous = mode === 'ambiguous'
  const guide = pt ? 'Guia de migração' : 'Migration guide'
  const docs = pt ? 'Documentação técnica' : 'Technical documentation'
  const review = pt ? 'Revisão de código' : 'Code review'
  const api = pt ? 'Revisão da API' : 'API review'
  assert.deepEqual(await panel.locator('li strong').allTextContents(), [
    ambiguous ? review : api, ambiguous ? docs : guide,
  ])
  assert.deepEqual(await panel.locator('li code').allTextContents(), ['code.review', 'docs.write'])
  assert.equal(await panel.getByText(pt ? 'Escopo a confirmar' : 'Scope to confirm', { exact: true }).count(),
    ambiguous ? 2 : 0)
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
    for (const mode of ['mixed', 'ambiguous', 'single']) {
      actions.length = 0
      task = planned(pt, mode)
      if (page.url().startsWith(origin)) await page.reload()
      else await page.goto(origin + '/#/task/demo')
      const dispatch = page.locator('.config button.primary')
      await dispatch.waitFor()
      await verifyParts(page, pt, mode)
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
}
