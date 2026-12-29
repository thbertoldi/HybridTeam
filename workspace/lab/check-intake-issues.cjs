/* Local fixtures only. Studio reads the retained source metadata and never follows its external URL. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const project = 'example/project'
const issue = { id: '4'.repeat(32), key: '42', project, title: 'Keep the original label',
  url: 'https://untrusted.invalid/issues/42', revision: 'd'.repeat(64) }
const other = { ...issue, id: '5'.repeat(32), key: '45', title: 'Display <b>unknown</b> literally', url: 'javascript:alert(1)' }
const profile = { agent: 'task-elicitor', version: '1.1.0', profile: 'c'.repeat(64), model: 'test-model',
  effort: 'high', relatedIssueTool: 'read-linked-issue', relatedIssuePermission: 'allow-linked-issue-title',
  externalTools: 'None', componentVersions: { 'read-linked-issue': '1', 'allow-linked-issue-title': '1' } }
const task = {
  metadata: { name: 'demo', uid: 'task-id', generation: 2, resourceVersion: '2', annotations: {
    'hybridteam.local/source': 'a'.repeat(32), 'hybridteam.local/connection': 'github-example',
    'hybridteam.local/source-revision': 'b'.repeat(64),
  } },
  spec: { requestedBy: 'owner', request: 'Improve the label' },
  status: { phase: 'Clarifying', observedGeneration: 2, classification: 'engineering',
    dialogue: [{ role: 'user', text: 'Improve the label' }, { role: 'assistant', text: 'What needs to change?' },
      { role: 'assistant', text: 'Which issue has the requirement?' }],
    elicitor: profile, elicitationTurns: [{ ...profile, revision: '1', result: 'question' }] },
}

function draft() {
  const next = structuredClone(task)
  const turn = { ...profile, revision: '2', result: 'draft', sources: [issue, other] }
  next.metadata.resourceVersion = '3'
  next.status.elicitationTurns.push(turn)
  Object.assign(next.status, { elicitor: turn, phase: 'AwaitingConfirmation',
    brief: { outcome: 'Update the label', context: 'List', constraints: 'One file', acceptance: 'Preserve the original' } })
  return next
}

async function studio(t) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale: 'en-US' })
  const errors = [], posts = [], lookups = []
  page.setDefaultTimeout(4000)
  page.on('pageerror', error => errors.push(error.message))
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  const session = { codexPilot: true, codexScope: { project, kind: 'issue', key: '40' }, owner: 'owner',
    display: 'Owner', readTasks: true, editTasks: true, author: true, projectName: 'Example', elicitor: { ...profile } }
  let current
  await page.route('**/*', route => {
    const request = route.request(), url = new URL(request.url()), key = url.pathname + url.search
    if (url.origin === origin && request.method() === 'GET') {
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json: session })
      if (key === '/api/catalog') return route.fulfill({ json: [] })
      if (key === '/api/tasks/demo') return route.fulfill({ json: current })
      if (key === '/api/connections') return route.fulfill({ json: { connections: [] } })
      if (key === '/api/activity?item=' + issue.id) {
        lookups.push(key)
        return route.fulfill({ json: [{ id: issue.id, source_key: issue.key, project, title: 'Updated title', kind: 'issue', refs: [] }] })
      }
    }
    if (url.origin === origin && request.method() === 'POST' && key === '/api/tasks/demo/elicitation') {
      posts.push(request.postDataJSON())
      current = draft()
      return route.fulfill({ json: current })
    }
    errors.push(request.method() + ' ' + key)
    return route.abort()
  })
  async function open(next) {
    current = next
    if (page.url().startsWith(origin)) await page.reload()
    else await page.goto(origin + '/#/task/demo')
    await page.locator('.intake-agent, .review-desk').first().waitFor()
  }
  async function capture(name, element) {
    await page.evaluate(() => document.fonts.ready)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
    if (process.env.HT_ISSUE_SHOTS)
      await element.screenshot({ path: path.join(process.env.HT_ISSUE_SHOTS, name + '.png') })
  }
  return { page, session, posts, lookups, open, capture }
}

test('the owner sees the local issue scope before consulting, then only titles recorded on the matching turn', async t => {
  const { page, posts, lookups, open, capture } = await studio(t)
  await open(task)
  const button = page.getByRole('button', { name: 'Consult the elicitor' })
  const scope = page.locator('#linked-issue-scope')
  assert.equal(await button.getAttribute('aria-describedby'), 'linked-issue-scope')
  assert.match(await scope.innerText(), /#42.*request or a reply.*title.*already synced.*this connection.*local lookup.*never contacts or changes GitHub/)
  assert.equal(await page.locator('.intake-issues').count(), 0)
  await page.getByRole('button', { name: 'Português' }).click()
  await page.setViewportSize({ width: 390, height: 844 })
  const answer = 'Confira #42 e #45.'
  await page.getByLabel('Sua resposta').fill(answer)
  assert.match(await scope.innerText(), /#42.*pedido ou em uma resposta.*sincronizado nesta conexão.*leitura é local.*sem consultar nem alterar o GitHub/)
  await capture('aviso-pt', page.locator('form.reply'))
  assert.deepEqual(posts, [])
  await page.getByRole('button', { name: 'Consultar agente' }).press('Enter')
  await page.locator('#task-brief').waitFor()
  assert.deepEqual(posts, [{ uid: 'task-id', revision: '2', profile: profile.profile, confirm: true, answer }])
  const agent = page.locator('.intake-agent')
  const sources = agent.locator('.intake-issues')
  assert.equal(await sources.count(), 1)
  assert.match(await sources.innerText(), /Turno 2.*#42.*Keep the original label.*#45.*<b>unknown<\/b>/s)
  assert.equal(await sources.locator('a').count(), 2)
  assert.equal(await sources.locator('a').first().getAttribute('href'), '#/activity?item=' + issue.id)
  assert.equal(await sources.locator('a').last().getAttribute('href'), '#/activity?item=' + other.id)
  assert.equal(await agent.locator('details[open]').count(), 0)
  assert.doesNotMatch(await agent.innerText(), /[a-f0-9]{64}|untrusted|javascript/)
  await capture('fontes-pt', agent)
  await agent.locator('summary').press('Enter')
  assert.equal(await agent.locator('a[href="#/catalog/read-linked-issue"]').count(), 1)
  assert.equal(await agent.locator('a[href="#/catalog/allow-linked-issue-title"]').count(), 1)
  assert.equal(await agent.locator('.intake-turn').first().locator('code').count(), 0)
  assert.equal(await agent.locator('.intake-turn').last().locator('code').first().innerText(), issue.revision)
  await capture('revisoes-pt', agent)
  assert.deepEqual(lookups, [])
  await sources.locator('a').first().press('Enter')
  await page.getByRole('heading', { name: 'Updated title' }).waitFor()
  assert.deepEqual(lookups, ['/api/activity?item=' + issue.id])
})

test('retained sources stay visible after delivery independently of the current profile', async t => {
  const { page, session, open, capture, posts, lookups } = await studio(t)
  delete session.elicitor
  const delivered = draft()
  Object.assign(delivered.status, { phase: 'Succeeded', executionId: 'run-1', plan: { components: [] },
    run: { executionId: 'run-1', result: 'Updated label', checks: [], codeChange: { changedFiles: ['label.py'] } } })
  delivered.deliveryReview = { criteria: [{ id: 'C1', text: 'Review the change', topics: [] }], digest: 'f'.repeat(64),
    inputs: [], profiles: ['change'], proposals: [], items: [] }
  await open(delivered)
  await page.getByRole('button', { name: 'Request', exact: true }).click()
  const sources = page.locator('.request-sheet .intake-issues')
  assert.match(await sources.innerText(), /Turn 2.*shared with the elicitor.*#42/s)
  assert.equal(await sources.locator('a').first().getAttribute('href'), '#/activity?item=' + issue.id)
  await capture('review-en', page.locator('.request-sheet'))
  assert.deepEqual([posts, lookups], [[], []])
})

test('a mention does not imply a read or enable an unavailable lookup', async t => {
  const { page, session, open, posts, lookups } = await studio(t)
  const mention = structuredClone(task)
  mention.spec.request = 'Check #42'
  for (const change of [
    copy => { copy.status.classification = 'document'; copy.metadata.annotations = {} },
    copy => { delete copy.metadata.annotations['hybridteam.local/connection'] },
    copy => { delete copy.metadata.annotations['hybridteam.local/source'] },
    copy => { copy.metadata.annotations['hybridteam.local/source-revision'] = 'stale' },
    () => { delete session.elicitor.relatedIssueTool },
  ]) {
    const copy = structuredClone(mention)
    change(copy)
    await open(copy)
    await page.getByRole('button', { name: 'Consult the elicitor' }).waitFor()
    assert.equal(await page.locator('#linked-issue-scope, .intake-issues').count(), 0)
  }
  assert.deepEqual([posts, lookups], [[], []])
})
