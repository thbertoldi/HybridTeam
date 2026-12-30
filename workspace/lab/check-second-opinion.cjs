/* A synthetic local delivery and an offline browser. All requests stay inside the fixture. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const endpoint = '/api/tasks/demo/opinion'
const execution = 'ht-' + 'f'.repeat(32)
const receipt = 'b'.repeat(64)
const preview = 'c'.repeat(64)
const file = 'workspace/hybridteam_workspace/metrics.py'
const model = { agent: 'codex-delivery-reviewer', model: 'sample-model', effort: 'high', scope: 'grant' }

async function fixture(t, options = {}) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale: options.locale || 'en-US' })
  page.setDefaultTimeout(5000)
  const errors = [], posts = [], reads = [], history = { C1: [], C2: [] }
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  page.on('pageerror', error => errors.push(error.message))
  const session = {
    codexPilot: true, codexOpinion: model, owner: 'operator', display: 'Operator',
    readTasks: true, editTasks: true, projectName: 'Local fixture',
  }
  const criteria = [{ id: 'C1', text: 'Count zero.' }, { id: 'C2', text: 'Exclude missing samples.' }]
  const task = {
    metadata: { uid: 'test', name: 'demo', generation: 1, resourceVersion: '1', annotations: {} },
    spec: { requestedBy: 'operator', request: 'Keep zero counts' },
    status: { phase: 'Succeeded', observedGeneration: 1, executionId: execution,
      plan: { components: [], scopeSha256: 'grant' },
      run: { executionId: execution, result: 'Count samples.', checks: [], codeChange: { changedFiles: [file] } } },
    deliveryReview: { digest: receipt, inputs: [], items: [], profiles: [], proposals: [], criteria },
  }
  await page.route('**/*', route => {
    const req = route.request(), url = new URL(req.url()), key = url.pathname
    if (url.origin === origin && req.method() === 'GET') {
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json: session })
      if (key === '/api/catalog') return route.fulfill({ json: [] })
      if (key === '/api/tasks/demo') return route.fulfill({ json: task })
    }
    if (url.origin === origin && key === endpoint) {
      const body = req.method() === 'POST' ? req.postDataJSON() : null
      const criterion = body?.criterion || url.searchParams.get('criterion')
      const opinions = history[criterion]
      const input = { criterion, text: criteria.find(c => c.id === criterion).text,
        language: 'en', files: { [file]: 'count = 1\n' }, patch: '-count = 1\n+count = 0\n',
        check: criterion === 'C1' ? { module: 'test_metrics', originalPassed: false, candidatePassed: true } : null }
      if (body) {
        posts.push(body)
        if (options.stale) return route.fulfill({ json: { ...model, execution, receipt: 'd'.repeat(64), preview, input } })
        const answer = { criterion, path: file, line: '+count = 0', observation: 'Initializes <count>.',
          limitation: 'Missing values remain untested.', suggestedTest: 'Pass a missing sample.' }
        opinions.unshift({ created: '2026-12-29T20:00:00Z', question: body.question,
          ...(options.failed ? { state: 'failed' } : { state: 'completed', answer }),
          usage: { inputTokens: 1200, cachedInputTokens: 0, outputTokens: 70 } })
      } else reads.push(criterion)
      return route.fulfill({ json: { ...model, execution, receipt, input, opinions, preview } })
    }
    errors.push(req.method() + ' ' + req.url())
    return route.abort()
  })
  await page.goto(origin + '/#/task/demo')
  const open = page.locator('.opinion-open')
  await open.waitFor()
  assert.deepEqual([reads, posts], [[], []])
  await open.press('Enter')
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('checkbox').waitFor()
  return { page, session, open, dialog, reads, posts }
}

test('a preview requires separate consent, persists across reloads and follows the selected criterion', async t => {
  const { page, session, open, dialog, reads, posts } = await fixture(t)
  const consent = dialog.getByRole('checkbox')
  const ask = dialog.getByRole('button', { name: 'Ask for a second opinion' })
  assert.ok(await ask.isDisabled())
  assert.match(await dialog.innerText(), /sample-model/)
  await dialog.locator('summary').click()
  assert.match(await dialog.innerText(), /test_metrics.*Original failed.*Candidate passed/s)
  assert.match(await dialog.innerText(), /metrics.py.*count = 1.*\+count = 0/s)
  const question = 'Can missing values appear?'
  await consent.check()
  await dialog.getByRole('textbox').fill(question)
  assert.ok(await ask.isDisabled())
  await consent.check()
  assert.deepEqual(posts, [])
  // TaskDetail polls after 1.6 s and then every 8 s. A fresh object can represent the same receipt.
  await page.waitForTimeout(9100)
  assert.ok(await dialog.isVisible())
  assert.ok(await consent.isChecked())
  assert.equal(await dialog.getByRole('textbox').inputValue(), question)
  await ask.click()
  await dialog.getByText('Pass a missing sample.').waitFor()
  assert.equal(await dialog.locator('count').count(), 0)
  assert.match(await dialog.innerText(), /Initializes <count>.*not run.*1,200.*0 cached.*70/s)
  assert.deepEqual(posts, [{ execution, receipt, criterion: 'C1', preview, confirm: true, question }])
  assert.equal(await ask.count(), 0)
  await page.keyboard.press('Escape')
  assert.ok(await open.evaluate(el => document.activeElement === el))
  await page.reload()
  await open.click()
  await dialog.getByText('Pass a missing sample.').waitFor()
  await dialog.getByRole('textbox').fill(question)
  assert.equal(await ask.count(), 0)
  await dialog.getByRole('button', { name: 'Close' }).click()
  await dialog.waitFor({ state: 'hidden' })
  assert.ok(await open.evaluate(el => document.activeElement === el))
  await page.getByRole('button', { name: 'Next criterion' }).click()
  await open.click()
  await dialog.locator('summary').click()
  await dialog.getByText('No linked test result.').waitFor()
  assert.equal(await dialog.locator('article').count(), 0)
  assert.deepEqual(reads, ['C1', 'C1', 'C2'])
  await page.keyboard.press('Escape')
  session.codexOpinion = null
  await page.reload()
  await page.locator('.criterion-box').waitFor()
  assert.equal(await open.count(), 0)
  assert.equal(posts.length, 1)
})

test('Portuguese mobile view explains cost and failed calls without retrying', async t => {
  const { page, dialog, posts } = await fixture(t, { locale: 'pt-BR', failed: true })
  await page.setViewportSize({ width: 320, height: 750 })
  await dialog.locator('summary').click()
  assert.match(await dialog.innerText(), /Pode haver cobrança/)
  await dialog.getByRole('checkbox').check()
  await dialog.getByRole('button', { name: 'Pedir segunda opinião' }).click()
  await dialog.getByText(/Nenhum parecer verificado/).waitFor()
  assert.equal(await dialog.getByRole('checkbox').count(), 0)
  assert.match(await dialog.innerText(), /1\.200.*0 em cache.*70/s)
  assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth))
  assert.equal(posts.length, 1)
})

test('a stale response permits a status check only, with fresh consent for any new call', async t => {
  const { dialog, posts } = await fixture(t, { stale: true })
  await dialog.getByRole('checkbox').check()
  await dialog.getByRole('button', { name: 'Ask for a second opinion' }).click()
  await dialog.getByRole('alert').waitFor()
  await dialog.getByRole('button', { name: 'Check status' }).click()
  await dialog.getByRole('checkbox').waitFor()
  assert.equal(await dialog.getByRole('checkbox').isChecked(), false)
  assert.equal(posts.length, 1)
})
