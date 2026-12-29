/* Offline pilot review with synthetic document receipts and no executor. */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const flow = body => '```flow\n' + body + '\n```'

async function pilot(t, artifact, criteria = []) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const errors = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale: 'en-US',
    viewport: { width: 1440, height: 960 } })
  page.setDefaultTimeout(5000)
  page.on('pageerror', error => errors.push(error.message))
  const session = { codexPilot: true, owner: 'operator', display: 'operator', readTasks: true,
    editTasks: true, projectName: 'Local pilot' }
  const task = {
    metadata: { uid: 'fixture', name: 'design', generation: 1, resourceVersion: '3' },
    spec: { requestedBy: 'operator', request: 'Review the proposed publishing process' },
    status: {
      phase: 'Succeeded', classification: 'document', observedGeneration: 1, executionId: 'run-1',
      plan: { agent: 'codex-document-author', components: [] },
      run: { executionId: 'run-1', result: artifact, toolCalls: [],
        document: { summary: 'Publication requires a second review.', artifact, reviewCriteria: [], limits: [] },
        checks: ['Confirmed inputs', 'Document format', 'Saved proposal'].map(label => ({ label, passed: true })) },
    },
    deliveryReview: { digest: 'a'.repeat(64), profiles: ['docs'], proposals: [], items: [], inputs: [], criteria },
  }
  const index = fs.readFileSync(path.join(dist, 'index.html'), 'utf8')
    .replace('</head>', '<meta name="hybridteam-codex-pilot" content="local"></head>')
  await page.route('**/*', route => {
    const request = route.request(), url = new URL(request.url())
    if (url.origin === origin && request.method() === 'GET') {
      if (url.pathname === '/') return route.fulfill({ contentType: 'text/html', body: index })
      if (url.pathname.startsWith('/assets/')) return route.fulfill({ path: path.join(dist, url.pathname) })
      const data = { '/api/session': session, '/api/tasks/design': task, '/api/catalog': [] }
      if (data[url.pathname]) return route.fulfill({ json: data[url.pathname] })
    }
    errors.push(request.method() + ' ' + request.url())
    return route.abort()
  })
  const view = page.locator('.desk-view')
  const button = name => page.getByRole('button', { name, exact: true })
  const capture = async (name, width) => {
    await page.setViewportSize({ width, height: 960 })
    await page.evaluate(() => document.fonts.ready)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    assert.ok(await view.evaluate(el => el.scrollWidth <= el.clientWidth))
    if (process.env.HT_REVIEW_SHOTS) await page.screenshot({ fullPage: true, animations: 'disabled',
      path: path.join(process.env.HT_REVIEW_SHOTS, name + '-' + width + '.png') })
  }
  await page.goto(origin + '/#/task/design')
  await view.waitFor()
  return { page, view, task, button, capture }
}

test('show only the selected passage, distinguish proposals from evidence and preserve the full text', async t => {
  const steps = ['Write draft', 'Request review', 'Publish']
  const valid = flow(steps.join(' -> '))
  const invalid = flow('Revise -> -> Retry')
  const criteria = [
    { id: 'C1', text: 'Describe publication.', expected: ['flow'], passage: { source: 'agent', text: valid } },
    { id: 'C2', text: 'Describe a revision.', expected: ['flow'], passage: { source: 'agent', text: invalid } },
    { id: 'C3', text: 'Include a capture.', expected: ['screenshots'] },
  ]
  const artifact = ['# Publishing', valid, 'The reviewer can request changes.', invalid, 'End of proposal.'].join('\n')
  const { page, view, button, capture, task } = await pilot(t, artifact, criteria)
  await capture('passage', 1440)
  assert.deepEqual(await view.getByRole('list', { name: 'Flow diagram' }).locator('bdi').allTextContents(), steps)
  await view.getByText('Proposed flow · Not verified').waitFor()
  await page.getByText('Flow diagram · Not verified').waitFor()
  assert.doesNotMatch(await view.innerText(), /Revise/)
  await view.getByText('Original text').press('Enter')
  assert.equal(await view.locator('pre:visible').textContent(), valid)
  await button('C2').press('Enter')
  assert.equal(await view.getByRole('figure').count(), 0)
  assert.equal(await view.locator('pre').textContent(), invalid)
  await page.getByText('Flow diagram · Not verified').waitFor()
  await button('C3').click()
  await view.getByText(/No unique passage for C3/).waitFor()
  await page.getByText('Before and after images · Not verified').waitFor()
  await button('C1').click()
  await button('Português').click()
  await view.getByText('Fluxo proposto · Sem comprovação').waitFor()
  await page.getByText('Diagrama do fluxo · Sem comprovação').waitFor()
  await capture('trecho', 320)
  assert.ok(await view.evaluate(el => el.querySelector('ol').getBoundingClientRect().bottom <= el.getBoundingClientRect().bottom))
  await button('Ler documento completo').click()
  await view.getByRole('heading', { name: 'Publishing' }).waitFor()
  assert.equal(await view.getByRole('list', { name: 'Diagrama do fluxo' }).count(), 1)
  assert.equal(await view.locator('pre:visible').textContent(), invalid)
  assert.match(await view.innerText(), /The reviewer can request changes.*End of proposal/s)
  await capture('documento', 1440)

  task.status.run.executionId = 'unrelated'
  await page.reload()
  await page.getByText(/Não foi possível verificar a entrega/).waitFor()
  assert.equal(await button('Trecho · C1').count(), 0)
  assert.equal(await button('Avaliar entrega').count(), 0)
})

test('keep labels inert and preserve malformed, unclosed and excess flow blocks literally', async t => {
  const label = '<img src="/external" onerror="alert(1)">'
  const longest = '🔍'.repeat(120)
  const invalid = [flow('Only'), flow('One\nTwo -> Three'), flow(longest + 'x -> Done'),
    flow(Array(11).fill('Step').join(' -> '))]
  const valid = [flow(label + ' -> ' + longest), flow(Array(10).fill('Step').join(' -> ')),
    '``` flow \r\nA -> B\r\n```', flow('Open -> Review')]
  const excess = [flow('Fifth -> Diagram'), '```flow\nUnclosed -> End']
  const artifact = ['No fence -> No diagram', ...invalid, ...valid, ...excess].join('\n')
  const { view, capture } = await pilot(t, artifact)
  assert.equal(await view.getByRole('figure').count(), 4)
  assert.deepEqual(await view.locator('ol').first().locator('bdi').allTextContents(), [label, longest])
  assert.equal(await view.locator('ol').nth(1).getByRole('listitem').count(), 10)
  assert.equal(await view.locator('img, script, iframe, a').count(), 0)
  assert.deepEqual(await view.locator('pre:visible').allTextContents(), [...invalid, ...excess])
  await capture('limits', 320)
})

test('only render flows completely inside the 48,000 character window', async t => {
  const first = flow('One -> Two'), second = flow('Three -> Four')
  const prefix = '📄' + 'x'.repeat(48000 - first.length - 2) + '\n'
  const { view } = await pilot(t, prefix + first + second)
  assert.equal(await view.getByRole('figure').count(), 1)
  assert.equal(await view.locator('pre:visible').textContent(), second)
})

test('share the four proposal slots with valid test cases', async t => {
  const cases = '```test-cases\nTitle | Input | Expected\n```'
  const extra = flow('Fifth -> Diagram')
  const { view } = await pilot(t, [cases, cases, cases, flow('A -> B'), extra].join('\n'))
  assert.equal(await view.getByRole('figure').count(), 1)
  assert.equal(await view.locator('pre:visible').last().textContent(), extra)
})
