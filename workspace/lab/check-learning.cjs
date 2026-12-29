/* Exercise the compiled Studio with an offline, synthetic learning API. */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const url = '/api/memory/learning/delivery'
const execution = 'ht-' + 'b'.repeat(32)
const receipt = 'd'.repeat(64)
const proposalDigest = 'e'.repeat(64)
const document = {
  name: 'review-release', version: '1.0.0', capability: 'docs.write',
  title: 'Review release assumptions', body: 'Check the scope and record unresolved assumptions.',
  applies: 'When preparing a release checklist.', exception: 'No deployment has been verified.',
  kind: 'Skill', source: 'Document · delivery · ' + execution + ' · Codex requested test-model',
}
const task = {
  metadata: { uid: 'fixture', name: 'delivery', generation: 1, resourceVersion: '5' },
  spec: { requestedBy: 'operator', request: 'Plan a release' },
  status: {
    phase: 'Succeeded', classification: 'document', observedGeneration: 1, executionId: execution,
    plan: { agent: 'codex-document-author', components: [], adaptation: { memory: 'enabled' } },
    run: { executionId: execution, result: 'A release checklist', toolCalls: [],
      document: { summary: 'A release checklist', artifact: 'Review <input> assumptions.',
        reviewCriteria: ['Check the scope.'], limits: ['Verify details with an owner.'] } },
  },
  deliveryReview: { digest: receipt, profiles: ['docs'], proposals: [], items: [], inputs: [], criteria: [] },
}

async function openStudio(t, outcome) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block' })
  page.setDefaultTimeout(5000)
  const errors = [], posts = [], memory = [], learningReads = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  page.on('pageerror', err => errors.push(err.message))
  const session = {
    codexPilot: true, codexLearning: true, localMemory: true, proposeCases: true, editTasks: true,
    owner: 'operator', display: 'operator', readTasks: true, projectName: 'Local pilot',
  }
  let current = {
    state: 'ready', execution, receipt, model: 'test-model', modelSource: 'requested', effort: 'high',
    input: { summary: 'A release checklist', artifactExcerpt: 'Review <input> assumptions.',
      reviewCriteria: ['Check the scope.'], limits: ['Verify details with an owner.'] },
  }
  await page.route('**/*', route => {
    const request = route.request()
    const target = new URL(request.url())
    const key = target.pathname
    if (target.origin === origin && request.method() === 'GET') {
      if (key === '/') return route.fulfill({ contentType: 'text/html', body: fs.readFileSync(path.join(dist, 'index.html'), 'utf8') })
      if (key.startsWith('/assets/')) return route.fulfill({ path: path.join(dist, key) })
      if (key === url) learningReads.push(key)
      const data = { '/api/session': session, '/api/catalog': [], '/api/tasks/delivery': task, '/api/memory': memory, [url]: current }
      if (data[key]) return route.fulfill({ json: data[key] })
    }
    if (target.origin === origin && request.method() === 'POST' && [url, url + '/draft'].includes(key)) {
      posts.push([key, request.postDataJSON()])
      if (key === url) {
        if (outcome === 'stale') return route.fulfill({ json: { ...current, receipt: 'a'.repeat(64) } })
        current = outcome === 'abstained'
          ? { ...current, state: 'abstained', reason: 'Insufficient evidence.', usage: { inputTokens: 9, outputTokens: 0 } }
          : { ...current, state: 'proposed', document, proposalDigest, reason: 'The draft leaves operational checks open.',
            usage: { inputTokens: 1234, cachedInputTokens: 0, outputTokens: 92 } }
      } else {
        current = { ...current, state: 'saved', draftDigest: 'f'.repeat(64) }
        memory.push({
          item: 'learning-draft', digest: current.draftDigest, revision: 1, state: 'draft',
          document, history: [], reviews: [], origin: { task: 'delivery', kind: 'document' },
          author: 'operator', created: '2026-12-23T12:00:00Z', blocked: 'Awaiting owner evaluation',
        })
      }
      return route.fulfill({ json: current })
    }
    errors.push(request.method() + ' ' + key)
    return route.abort()
  })
  const panel = page.getByRole('region', { name: 'Learning proposal' })
  await page.goto(origin + '/#/task/delivery')
  await page.getByRole('heading', { name: task.spec.request, exact: true }).waitFor()
  assert.equal(await panel.count(), 0)
  assert.equal(await page.locator('a[href="#/curation?task=delivery"]').count(), 0)
  assert.deepEqual(learningReads, [])
  await page.goto(origin + '/#/curation?task=delivery')
  const ask = panel.getByRole('button', { name: 'Ask Codex for a proposal' })
  await ask.waitFor()
  assert.deepEqual(learningReads, [url])
  assert.equal(await ask.isDisabled(), true)
  assert.match(await panel.innerText(), /Review <input> assumptions/)
  assert.equal(await panel.locator('input').count(), 1)
  await panel.getByRole('checkbox').check()
  assert.deepEqual(posts, [])
  await ask.click()
  return { page, panel, session, posts }
}

test('the operator confirms the exact run, then chooses whether to save a draft', async t => {
  const { page, panel, posts, session } = await openStudio(t, 'proposed')
  const save = panel.getByRole('button', { name: 'Save skill draft' })
  await save.waitFor()
  assert.deepEqual(posts, [[url, { execution, receipt, confirm: true }]])
  assert.match(await panel.innerText(), /Input tokens 1,234.*includes 0 cached.*Output tokens 92/s)
  for (const width of [1280, 320]) {
    await page.setViewportSize({ width, height: 900 })
    await page.evaluate(() => document.fonts.ready)
    assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth))
    if (process.env.HT_LEARNING_SHOTS)
      await panel.screenshot({ path: path.join(process.env.HT_LEARNING_SHOTS, 'learning-' + width + '.png') })
  }
  await save.click()
  const link = panel.getByRole('button', { name: 'Open saved item' })
  await link.waitFor()
  assert.equal(new URL(page.url()).hash, '#/curation?task=delivery')
  assert.equal(await panel.getByRole('button').count(), 1)
  assert.deepEqual(posts[1], [url + '/draft', { execution, receipt, proposalDigest }])
  await page.reload()
  await link.waitFor()
  assert.equal(await panel.getByRole('button', { name: /Ask Codex|Save skill/ }).count(), 0)
  await link.click()
  await page.getByRole('heading', { name: document.title }).waitFor()
  assert.ok(await page.getByRole('button', { name: 'Approve for local use' }).isDisabled())
  session.codexLearning = false
  await page.reload()
  await page.getByRole('heading', { name: document.title }).waitFor()
  assert.equal(await panel.count(), 0)
  await page.goto(origin + '/#/task/delivery')
  await page.getByRole('heading', { name: task.spec.request }).waitFor()
  assert.equal(await panel.count(), 0)
  assert.equal(posts.length, 2)
})

test('an abstention retains the reason and token usage without a draft action', async t => {
  const { panel, posts } = await openStudio(t, 'abstained')
  await panel.getByText('Insufficient evidence.').waitFor()
  assert.match(await panel.innerText(), /Input tokens 9.*Output tokens 0/s)
  assert.equal(await panel.locator('button').count(), 0)
  assert.equal(posts.length, 1)
})

test('a mismatched response cannot be saved or retried blindly', async t => {
  const { panel, posts } = await openStudio(t, 'stale')
  await panel.getByRole('alert').waitFor()
  await panel.getByRole('button', { name: 'Check status' }).click()
  const checkbox = panel.getByRole('checkbox')
  await checkbox.waitFor()
  assert.equal(await checkbox.isChecked(), false)
  assert.equal(posts.length, 1)
})
