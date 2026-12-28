/* Offline Studio build-history checks. All endpoints are intercepted in Chromium. */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const operation = 'read_obs_build_result'
const target = {
  project: 'openSUSE:Factory', package: 'coreutils', repository: 'standard', architecture: 'x86_64',
  sourceRevision: '97080145501f45fc8ba97c4b9d9a6a5d',
}
const snapshot = { uid: 'fixture-uid', revision: '100', generation: 3 }
const tool = {
  ...snapshot, name: 'result', namespace: 'engineering', status: {}, reviewState: 'Approved',
  spec: { category: 'Tool', displayName: 'Read a package build result', version: '1.0.0',
    settings: { operation }, enabled: true, reviewRequired: true },
}
const preview = { operation, planId: 'do-not-display-plan', target, destination: 'https://api.opensuse.org' }
const receipt = { evidence: 'finished_job', finishedAtUnix: 1796661331, status: 'succeeded', target }
const planPath = '/api/catalog/result/obs-plan'
const readPath = '/api/catalog/result/obs-read'
const responses = {
  [planPath]: { json: preview },
  [readPath]: { json: receipt },
}

async function studio(t, options = {}) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const issues = [], posts = []
  const state = { ...responses, entry: tool, enabled: true, ...options }
  t.after(async () => {
    await browser.close()
    assert.deepEqual(issues, [])
  })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', viewport: { width: 1366, height: 940 } })
  page.setDefaultTimeout(4500)
  const index = fs.readFileSync(path.join(dist, 'index.html'), 'utf8').replace('</head>',
    state.localReview ? '<meta name="hybridteam-codex-review" content="local"></head>' : '</head>')
  page.on('pageerror', e => issues.push(e.message))
  await page.context().route('**/*', async route => {
    const request = route.request()
    const url = new URL(request.url())
    const key = url.pathname + url.search
    if (url.origin === origin && request.method() === 'GET') {
      if (key === '/') return route.fulfill({ contentType: 'text/html', body: index })
      if (key.startsWith('/assets/')) return route.fulfill({ path: path.join(dist, key) })
      const reads = {
        '/api/session': { display: 'Operator', owner: 'user', projectName: 'Example', readTasks: true,
          namespace: 'engineering', rancher: 'https://rancher.invalid', codexPilot: !!state.codexPilot },
        '/api/catalog': [state.entry, { ...tool, uid: 'another-uid', name: 'other', spec: { ...tool.spec, displayName: 'Another tool' } }],
        '/api/catalog/registration': { types: {}, guard: true, obsReadEnabled: state.enabled },
        '/api/catalog/result/access': { canReview: true },
        '/api/catalog/other/access': {},
      }
      if (reads[key]) return route.fulfill({ json: reads[key] })
    }
    if (url.origin === origin && request.method() === 'POST' && Object.hasOwn(state, key)) {
      posts.push({ key, body: request.postDataJSON() })
      return route.fulfill(await state[key])
    }
    issues.push(request.method() + ' ' + key)
    return route.abort()
  })
  await page.goto(origin + '/#/catalog/result')
  await page.getByRole('heading', { name: 'Configuration' }).waitFor()
  const panel = page.getByRole('region', { name: 'Public OBS build history' })
  const button = name => page.getByRole('button', { name, exact: true })
  return { state, page, panel, posts, button, plan: button('Preview OBS read'), read: button('Read build history') }
}

async function layout(page, width, step) {
  await page.setViewportSize({ width, height: 900 })
  await page.evaluate(() => document.fonts.ready)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'Overflow at ' + width)
  if (process.env.HT_OBS_SHOTS) {
    await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: path.join(process.env.HT_OBS_SHOTS, step + '-' + width + '.png'), fullPage: true })
  }
}

test('reads require an explicit preview and confirmation for the same snapshot', async t => {
  const { page, panel, posts, plan, read, button } = await studio(t)
  await plan.waitFor()
  assert.deepEqual(posts, [])
  assert.equal(await read.count(), 0)
  await plan.click()
  await read.waitFor()
  for (const value of [...Object.values(target), operation, preview.destination]) {
    assert.ok((await panel.textContent()).includes(value), value)
  }
  assert.equal((await panel.textContent()).includes(preview.planId), false)
  assert.deepEqual(posts, [{ key: planPath, body: snapshot }])
  for (const width of [1366, 1024, 390, 320]) await layout(page, width, 'preview')
  await button('Cancel preview').click()
  assert.equal(await read.count(), 0)
  assert.equal(posts.length, 1)
  await page.keyboard.press('Enter')
  await read.click()
  await panel.getByText('Finished job · succeeded').waitFor()
  assert.match(await panel.textContent(), /2026-12-07 16:35:31 UTC/)
  assert.match(await panel.textContent(), /current build state or publication/)
  assert.deepEqual(posts.slice(1), [
    { key: planPath, body: snapshot },
    { key: readPath, body: { ...snapshot, planId: preview.planId } },
  ])
  assert.equal(await read.count(), 0)
  for (const width of [320, 390, 1366]) await layout(page, width, 'result')
})

test('an observed failed or unchanged job is distinct from a failed read', async t => {
  const { state, panel, plan, read } = await studio(t)
  for (const status of ['failed', 'unchanged']) {
    state[readPath] = { json: { ...receipt, status } }
    await plan.click()
    await read.click()
    await panel.getByRole('status').getByText('Finished job · ' + status).waitFor()
    assert.equal(await panel.getByRole('alert').count(), 0)
  }
})

test('the feature requires a normal project, an exact Tool and the explicit registration flag', async t => {
  const { state, page, posts, panel, plan } = await studio(t)
  await plan.waitFor()
  for (const [enabled, category, op] of [[false, 'Tool', operation], ['true', 'Tool', operation],
    [true, 'Skill', operation], [true, 'Tool', 'read_other_result']]) {
    state.entry = { ...tool, spec: { ...tool.spec, category, settings: { operation: op } } }
    state.enabled = enabled
    await page.reload()
    await page.getByRole('button', { name: 'Reject revision' }).waitFor()
    assert.equal(await panel.count(), 0)
  }
  assert.deepEqual(posts, [])
})

for (const mode of ['codexPilot', 'localReview']) {
  test(mode + ' never offers a build read', async t => {
    const { panel, posts, page } = await studio(t, { [mode]: true })
    await page.getByText(mode === 'codexPilot' ? 'Local snapshot' : 'Batch snapshot').waitFor()
    assert.equal(await panel.count(), 0)
    assert.deepEqual(posts, [])
  })
}

test('denial, unknown status and stale preview invalidate the read without showing arbitrary service detail', async t => {
  const marker = 'do-not-display-service-text'
  const { page, panel, plan, read, state, button } = await studio(t)
  for (const [path, response, pattern] of [
    [planPath, { status: 403, json: { detail: marker } }, /Access denied/],
    [planPath, { json: { ...preview, destination: 'https://other.invalid/' + marker } }, /Unable to verify/],
    [readPath, { json: { status: 'unknown', reason: 'denied', detail: marker } }, /Access denied/],
    [readPath, { status: 403, json: { detail: marker } }, /Access denied/],
    [readPath, { json: { status: 'unknown', reason: 'revision_mismatch' } }, /revision differs/],
    [readPath, { json: { ...receipt, target: { ...target, sourceRevision: 'a'.repeat(32) } } }, /Unable to verify/],
    [readPath, { json: { ...receipt, evidence: marker } }, /Unable to verify/],
    [readPath, { status: 409, json: { detail: marker } }, /out of date/],
  ]) {
    state[path] = response
    await plan.click()
    if (path === readPath) await read.click()
    await panel.getByRole('alert').filter({ hasText: pattern }).waitFor()
    assert.equal(await read.count(), 0)
    assert.doesNotMatch(await page.locator('body').textContent(), /do-not-display|Finished job/)
    state[path] = responses[path]
  }
  await button('Reload catalog').click()
  await plan.click()
  await read.waitFor()
  assert.equal(await panel.getByRole('alert').count(), 0)
})

test('a read completing after navigation cannot populate a different tool', async t => {
  const { plan, read, page, panel, state, posts } = await studio(t)
  const waiting = Promise.withResolvers()
  state[readPath] = waiting.promise
  await plan.click()
  await read.click()
  await panel.getByText('Reading history…').waitFor()
  const finished = page.waitForResponse(origin + readPath)
  await page.goto(origin + '/#/catalog/other')
  await page.getByRole('heading', { name: 'Another tool' }).waitFor()
  waiting.resolve({ json: receipt })
  await (await finished).finished()
  await plan.waitFor()
  assert.doesNotMatch(await panel.textContent(), /Finished job|srcmd5/)
  assert.equal(posts.length, 2)
})

test('a new Tool revision invalidates an in-flight preview', async t => {
  const { plan, read, state, button, page } = await studio(t)
  const waiting = Promise.withResolvers()
  state[planPath] = waiting.promise
  state['/api/catalog/result/review'] = { json: { ...tool, generation: 4, revision: '101', reviewState: 'Rejected' } }
  const finished = page.waitForResponse(origin + planPath)
  await plan.click()
  await button('Reject revision').click()
  await page.getByText('Rejected generation 3.').waitFor()
  waiting.resolve({ json: preview })
  await (await finished).finished()
  await plan.waitFor()
  assert.equal(await read.count(), 0)
})
