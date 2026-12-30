/* Synthetic scoped import, full brief and recovery after an oversized preview. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'

test('scoped code keeps the full import and all criteria, including after a rejected preview', async t => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  t.after(() => browser.close())
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale: 'en-US',
    viewport: { width: 390, height: 900 } })
  page.setDefaultTimeout(5000)
  const scope = { kind: 'issue', key: '37', project: 'example/project' }
  const item = { id: 'a'.repeat(32), kind: scope.kind, source_key: scope.key, project: scope.project,
    title: 'Keep counts', body: 'Count each category. '.repeat(500) + 'Include zero.', refs: [],
    connection_name: 'Engineering', sourceEnabled: true, sourceRevision: 'b'.repeat(64) }
  const session = { owner: 'developer', display: 'Developer', author: true, editTasks: true,
    readTasks: true, reviewPreview: true, codexPilot: true, codexScope: scope, codexDelivery: true,
    documentTasks: true, projectName: 'Example' }
  const task = {
    metadata: { name: 'counts', uid: 'example', generation: 1, resourceVersion: '1' },
    spec: { requestedBy: session.owner, request: item.title },
    status: { phase: 'AwaitingConfirmation', observedGeneration: 1, classification: 'engineering',
      brief: { outcome: item.title, context: 'Python', constraints: 'Use integers.', acceptance: 'Check zero.' },
      suggestedRequirements: { source: 'brief', requiredSkills: [] } },
  }
  const responses = { session, catalog: [], tasks: [], activity: [item], 'tasks/counts': task }
  const starts = [], previews = [], errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', route => {
    const request = route.request()
    const { origin: host, pathname } = new URL(request.url())
    if (host !== origin) return route.abort()
    if (pathname === '/' || pathname.startsWith('/assets/'))
      return route.fulfill({ path: path.join(dist, pathname === '/' ? 'index.html' : pathname) })
    const key = pathname.slice(5)
    if (request.method() === 'GET' && Object.hasOwn(responses, key)) return route.fulfill({ json: responses[key] })
    if (key === 'tasks') {
      starts.push(request.postDataJSON())
      return route.fulfill({ json: task })
    }
    if (key === 'tasks/counts/review-preview') {
      const body = request.postDataJSON()
      previews.push(body)
      if (body.acceptance === 'Too large') return route.fulfill({ status: 413, json: {} })
      const expected = ['patch', 'test']
      const criteria = body.acceptance.split('\n').map((text, i) => ({ id: 'C' + (i + 1), text, expected }))
      return route.fulfill({ json: { type: 'change', expected, criteria } })
    }
    errors.push(key)
    return route.abort()
  })
  await page.goto(origin + '/#/studio?source=' + item.id)
  const request = page.locator('#task-request')
  await page.waitForFunction(() => document.querySelector('#task-request')?.value)
  const original = item.title + '\n\n' + item.body
  assert.equal(await request.getAttribute('maxlength'), null)
  assert.equal(await request.inputValue(), original)
  await page.locator('form.composer').getByRole('button', { name: 'Start a task' }).click()
  const acceptance = page.getByLabel('Acceptance criteria', { exact: true })
  assert.equal(await acceptance.getAttribute('maxlength'), null)
  assert.equal(starts[0].request, original)
  const panel = page.locator('.expectations')
  await acceptance.fill('Too large')
  await panel.getByRole('alert').getByText(/3 MiB/).waitFor()
  assert.equal(await acceptance.inputValue(), 'Too large')
  const lines = Array.from({ length: 120 }, (_, i) => 'Report the count for each category ' + i)
  lines[0] = 'x'.repeat(3500)
  await acceptance.fill(lines.join('\n'))
  await panel.getByText('C120', { exact: true }).waitFor()
  assert.equal(previews.at(-1).acceptance, lines.join('\n'))
  assert.equal(await panel.locator('ol > li').count(), lines.length)
  assert.ok(await panel.locator('ol').evaluate(el => el.scrollWidth <= el.clientWidth))
  assert.deepEqual(errors, [])
})
