/* Exercise the built Studio against synthetic responses without a cluster, sign-in or provider. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const item = {
  id: '9'.repeat(32), title: 'Validate a Python retry count', body: 'Return a function.',
  connection_name: 'Engineering', kind: 'issue', source_key: 'ENG-17', refs: [],
  sourceRevision: 'a'.repeat(64), sourceEnabled: true,
}
const offer = {
  id: 'a'.repeat(64), case: { name: 'count-reader', version: '1.0', generation: 3, approvedBy: 'reviewer' },
  question: 'Should zero be valid?', acceptance: 'Allow zero and reject True.',
  reason: 'Booleans can be mistaken for counts.',
}
const task = {
  metadata: { name: 'retry', uid: 'fixture', resourceVersion: '6', generation: 1 },
  spec: { requestedBy: 'developer', request: item.title },
  status: {
    phase: 'AwaitingConfirmation', observedGeneration: 1, caseSuggestion: offer,
    brief: { outcome: item.title, context: 'Python', constraints: item.body, acceptance: 'Reject negatives.' },
    suggestedRequirements: { source: 'brief' },
  },
}

test('open synced activity as an editable draft, then modify a suggested check before confirming', async (t) => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  t.after(() => browser.close())
  const page = await browser.newPage()
  page.setDefaultTimeout(5000)
  const actions = [], errors = []
  page.on('pageerror', (error) => errors.push(error.message))
  const responses = {
    session: { owner: 'developer', display: 'Developer', author: true, readTasks: true,
      namespace: 'engineering', projectName: 'Example project', rancher: 'https://rancher.test' },
    connections: { sites: [], integrations: [], connections: [] },
    catalog: [], tasks: [], activity: [], ['activity?item=' + item.id]: [item], 'tasks/retry': task,
  }
  await page.route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin !== origin) return route.abort()
    if (url.pathname === '/') return route.fulfill({ path: path.join(dist, 'index.html') })
    if (!url.pathname.startsWith('/api/')) return route.fulfill({ path: path.join(dist, url.pathname) })
    const key = url.pathname.slice(5) + url.search
    if (request.method() === 'POST') {
      const body = request.postDataJSON()
      actions.push({ key, body })
      if (key === 'activity/resolve') return route.fulfill({ json: [item] })
      if (key === 'tasks' || key === 'tasks/retry/actions') return route.fulfill({ json: task })
    } else if (Object.hasOwn(responses, key)) return route.fulfill({ json: responses[key] })
    errors.push(key)
    return route.abort()
  })
  await page.goto(origin + '/#/activity')
  await page.getByLabel('Draft from a synced item').fill(item.source_key)
  await page.getByRole('button', { name: 'Open draft' }).click()
  const composer = page.locator('#task-request')
  await page.waitForFunction(() => document.querySelector('#task-request')?.value)
  assert.equal(await composer.inputValue(), item.title + '\n\n' + item.body)
  assert.deepEqual(actions, [{ key: 'activity/resolve', body: { reference: 'ENG-17' } }])
  await composer.fill(item.title)
  await page.locator('form.composer').getByRole('button', { name: 'Start a task' }).click()
  const button = (name) => page.getByRole('button', { name, exact: true })
  await button('Add check').click()
  assert.equal(actions[1].body.source, item.id)
  assert.equal(actions[1].body.sourceRevision, item.sourceRevision)
  assert.equal(actions[1].body.request, item.title)
  await button('Dismiss').click()
  await button('Undo').click()
  await button('Add check').click()
  const check = page.getByLabel('Additional acceptance check')
  assert.equal(await check.inputValue(), offer.acceptance)
  await check.fill('Allow zero. Reject both Boolean values.')
  assert.equal(actions.length, 2)
  const sent = page.waitForRequest(origin + '/api/tasks/retry/actions')
  await button('Confirm brief & plan').click()
  const payload = (await sent).postDataJSON()
  assert.equal(payload.action, 'plan')
  assert.equal(payload.brief.acceptance, 'Reject negatives.\nAllow zero. Reject both Boolean values.')
  assert.deepEqual(payload.caseDecision, {
    suggestionId: offer.id, decision: 'edited', editedCheck: 'Allow zero. Reject both Boolean values.'
  })
  assert.deepEqual(errors, [])
})

test('a curator explicitly previews and downloads an unsigned Case from an accepted task', async (t) => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  t.after(() => browser.close())
  const page = await browser.newPage({ viewport: { width: 390, height: 844 } })
  page.setDefaultTimeout(5000)
  const session = { owner: 'curator', display: 'Curator', namespace: 'engineering',
    readTasks: true, proposeCases: false, projectName: 'Example', rancher: 'https://rancher.test' }
  const source = { ...task, status: {
    phase: 'Succeeded', observedGeneration: 1, classification: 'engineering',
    evaluation: { by: 'developer', verdict: 'accepted', comment: 'Private feedback' },
    run: { result: 'Private output', toolCalls: [] },
    plan: { source: 'brief', requiredCapabilities: ['code.review'],
      components: [{ name: 'count-review', category: 'Skill', version: '2', settings: {} }],
      composition: { costReason: 'Price unavailable.', removals: [{ name: 'count-review', reasons: ['No review coverage.'] }] },
      adaptation: { memory: 'enabled', case: { name: 'review-guide', generation: 1, version: '2', approvedBy: 'fixture' },
        retained: ['count-review'], omitted: [], added: [],
        catalogComparison: { effect: 'changed', agent: 'general', added: ['count-review'], removed: ['plain-review'], promptChanged: true } } },
  } }
  const requests = [], errors = []
  const unsigned = { kind: 'CatalogEntry', metadata: { name: 'retry-counts' }, spec: { category: 'Case' } }
  page.on('pageerror', (error) => errors.push(error.message))
  await page.route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const key = url.pathname
    if (url.origin === origin && request.method() === 'GET') {
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json: session })
      if (key === '/api/catalog') return route.fulfill({ json: [] })
      if (key === '/api/tasks/retry') return route.fulfill({ json: source })
    }
    if (url.origin === origin && request.method() === 'POST' && key === '/api/tasks/retry/case-draft') {
      requests.push(request.postDataJSON())
      return route.fulfill({ json: unsigned })
    }
    errors.push(key)
    return route.abort()
  })
  const heading = page.getByRole('heading', { name: 'Owner evaluation' })
  const summary = page.getByText('Prepare a Case draft')
  await page.goto(origin + '/#/task/retry')
  await heading.waitFor()
  assert.equal(await summary.count(), 0)
  session.proposeCases = true
  source.status.evaluation.verdict = 'needs-work'
  await page.reload()
  await heading.waitFor()
  assert.equal(await summary.count(), 0)
  source.status.evaluation.verdict = 'accepted'
  await page.reload()
  await summary.click()
  await page.getByText(/The executor prompt changed/).waitFor()
  await page.getByText('What if we remove this component?').click()
  await page.getByText('No review coverage.').waitFor()
  await page.getByText('When may this Case influence agent selection?').click()
  await page.getByLabel('Required phrases').fill('retry count, Python')
  await page.getByLabel('Exclude if any phrase occurs').fill('timeout, fraction')
  await page.getByLabel('Case name').fill('retry-counts')
  await page.getByLabel('Lesson', { exact: true }).fill('Accept zero.')
  await page.getByLabel('When does it apply?').fill('Integer counts.')
  await page.getByLabel('When would this be wrong?').fill('Fractional durations.')
  const preview = page.getByRole('button', { name: 'Preview Case' })
  assert.ok(await preview.isDisabled())
  assert.equal(requests.length, 0)
  await page.getByRole('checkbox', { name: /one draft/ }).check()
  await preview.click()
  const link = page.getByRole('link', { name: 'Download draft' })
  await link.waitFor()
  assert.deepEqual(requests, [{ name: 'retry-counts', version: '1.0.0', lesson: 'Accept zero.',
    applicability: 'Integer counts.', counterexample: 'Fractional durations.', optIn: true,
    scopeRequiredTerms: 'retry count, Python', scopeExcludedTerms: 'timeout, fraction',
    uid: 'fixture', revision: '6' }])
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  const event = page.waitForEvent('download')
  await link.click()
  const download = await event
  assert.equal(download.suggestedFilename(), 'retry-counts.json')
  assert.deepEqual(JSON.parse(require('node:fs').readFileSync(await download.path(), 'utf8')), unsigned)
  await page.getByLabel('Lesson', { exact: true }).fill('Edited.')
  assert.equal(await link.count(), 0)
  assert.equal(requests.length, 1)
  assert.deepEqual(errors, [])
})

const changed = { ...item, title: 'Validate retry counts and timeouts', body: 'Include an example.',
  sourceRevision: 'b'.repeat(64) }
const sourceLink = '#/activity?item=' + item.id

async function draft(t, imports, conflicts = 0, width = 1280) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', viewport: { width, height: 844 } })
  page.setDefaultTimeout(5000)
  const posts = [], errors = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
    assert.equal(imports.length, 0, 'Expected an exact item read for each source check')
  })
  page.on('pageerror', (error) => errors.push(error.message))
  const linked = imports.length > 0
  const annotations = linked ? { 'hybridteam.local/source': item.id } : {}
  const reads = {
    session: { owner: 'developer', display: 'Developer', author: true, readTasks: true,
      namespace: 'engineering', projectName: 'Example project', rancher: 'https://rancher.test' },
    connections: { sites: [], integrations: [], connections: [] }, catalog: [], tasks: [],
    'tasks/retry': { ...task, metadata: { ...task.metadata, annotations } },
  }
  await page.context().route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const key = url.pathname.slice(5) + url.search
    if (url.origin === origin && request.method() === 'GET') {
      if (url.pathname === '/' || url.pathname.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, url.pathname === '/' ? 'index.html' : url.pathname) })
      if (Object.hasOwn(reads, key)) return route.fulfill({ json: reads[key] })
      if (key === 'activity?item=' + item.id && imports.length) {
        const next = imports.shift()
        const unrelated = { ...item, id: '8'.repeat(32), title: 'Another issue' }
        return route.fulfill({ json: next ? [unrelated, next] : [unrelated] })
      }
    }
    if (url.origin === origin && request.method() === 'POST' && url.pathname === '/api/tasks') {
      const body = request.postDataJSON()
      posts.push(body)
      if (posts.length <= conflicts) return route.fulfill({ status: 409, json: { detail: 'Check the source.' } })
      if (body.sourceRevision) annotations['hybridteam.local/source-revision'] = body.sourceRevision
      return route.fulfill({ json: task })
    }
    errors.push(request.method() + ' ' + url.pathname)
    return route.abort()
  })
  await page.goto(origin + '/#/studio' + (linked ? '?source=' + item.id : ''))
  const editor = page.getByLabel('What needs doing?', { exact: true })
  await editor.waitFor()
  if (linked) await page.getByText('Draft source', { exact: true }).waitFor()
  const button = (name) => page.getByRole('button', { name, exact: true })
  return { page, editor, posts, start: button('Start a task'), refresh: button('Refresh source'),
    use: button('Use current revision') }
}

test('a changed source requires explicit adoption and a separate retry with the same key', async (t) => {
  const newer = { ...changed, title: 'Latest imported title', sourceRevision: 'c'.repeat(64) }
  const { page, editor, posts, start, use } = await draft(t, [item, changed, newer], 1)
  const edits = '  Keep my title\n\nReturn a function.\nPreserve this check.  '
  await editor.fill(edits)
  await start.click()
  await page.getByText('Source changed', { exact: true }).waitFor()
  for (const entry of [item, changed]) {
    for (const value of [entry.title, entry.body]) await page.getByText(value, { exact: true }).waitFor()
    assert.equal(await page.getByText(entry.sourceRevision, { exact: true }).isVisible(), false)
  }
  await page.locator('.source-details > summary', { hasText: 'Compare identifiers' }).press('Enter')
  for (const entry of [item, changed]) await page.getByText(entry.sourceRevision, { exact: true }).waitFor()
  assert.ok(await start.isDisabled())
  assert.equal(await editor.inputValue(), edits)
  await editor.press('Control+Enter')
  const finalText = edits + '\nOne more edit.'
  await editor.fill(finalText)
  await use.press('Enter')
  assert.ok(await editor.evaluate((el) => el === document.activeElement))
  assert.equal(await editor.inputValue(), finalText)
  assert.equal(posts.length, 1)
  assert.deepEqual(posts[0], { key: posts[0].key, request: edits, source: item.id, sourceRevision: item.sourceRevision })
  assert.match(posts[0].key, /^[0-9a-f-]{36}$/)
  await editor.press('Control+Enter')
  const revision = page.getByText('Source revision used', { exact: true })
  await revision.waitFor({ state: 'attached' })
  assert.equal(await revision.isVisible(), false)
  await page.getByText('Task origin and revision').click()
  await revision.waitFor()
  assert.deepEqual(posts[1], { ...posts[0], request: finalText, sourceRevision: changed.sourceRevision })
  assert.equal(posts.length, 2)
  await page.getByText(changed.sourceRevision, { exact: true }).waitFor()
  const link = page.getByRole('link', { name: 'Imported activity', exact: true })
  assert.match(await link.innerText(), /Current import/)
  assert.equal(await link.getAttribute('href'), sourceLink)
  await link.click()
  await page.getByRole('heading', { name: newer.title }).waitFor()
})

test('a paused import stays blocked through a missing item and requires adoption after resuming', async (t) => {
  const { page, editor, posts, start, refresh, use } = await draft(t,
    [item, { ...item, sourceEnabled: false }, null, item], 1, 390)
  const text = 'Only the edited request.'
  await editor.fill(text)
  await start.click()
  await page.getByText('Source paused', { exact: true }).waitFor()
  const review = page.getByRole('link', { name: 'Review source', exact: true })
  assert.equal(await review.getAttribute('href'), sourceLink)
  assert.equal(await review.getAttribute('target'), '_blank')
  assert.ok(await start.isDisabled())
  assert.equal(await use.count(), 0)
  await refresh.press('Enter')
  await page.getByRole('alert').waitFor()
  assert.ok(await start.isDisabled())
  assert.equal(await editor.inputValue(), text)
  await refresh.press('Enter')
  await use.waitFor()
  assert.ok(await start.isDisabled())
  await use.press('Space')
  assert.equal(await editor.inputValue(), text)
  assert.equal(posts.length, 1)
  await start.click()
  const revision = page.getByText('Source revision used', { exact: true })
  await revision.waitFor({ state: 'attached' })
  assert.equal(await revision.isVisible(), false)
  await page.getByText('Task origin and revision').click()
  await revision.waitFor()
  assert.deepEqual(posts, [posts[0], posts[0]])
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
})

test('a paused draft can be reviewed separately and a later conflict requires a fresh choice', async (t) => {
  const paused = { ...item, sourceEnabled: false }
  const { page, editor, posts, start, refresh, use } = await draft(t, [paused, paused, changed, item], 1)
  const text = 'Draft\n' + 'x'.repeat(7994)
  await editor.fill(text)
  assert.ok(await start.isDisabled())
  const [review] = await Promise.all([
    page.waitForEvent('popup'),
    page.getByRole('link', { name: 'Review source' }).click(),
  ])
  await review.getByRole('heading', { name: item.title }).waitFor()
  await review.close()
  await refresh.click()
  await use.click()
  assert.equal(await editor.inputValue(), text)
  assert.deepEqual(posts, [])
  await start.click()
  await page.getByText('Source changed', { exact: true }).waitFor()
  assert.ok(await start.isDisabled())
  await page.getByRole('region', { name: 'Original import text' }).getByText(changed.title).waitFor()
  await page.getByRole('region', { name: 'Current import text' }).getByText(item.title).waitFor()
  assert.equal(await editor.inputValue(), text)
  assert.equal(posts.length, 1)
  assert.equal(posts[0].sourceRevision, changed.sourceRevision)
})

test('a conflict on an unchanged active import keeps the server message and draft', async (t) => {
  const { page, editor, posts, start, use } = await draft(t, [item, item], 1)
  await editor.fill('Keep this check.')
  await start.click()
  await page.getByText('Check the source.', { exact: true }).waitFor()
  assert.equal(await editor.inputValue(), 'Keep this check.')
  assert.equal(await use.count(), 0)
  assert.equal(posts.length, 1)
})

test('invalid revisions and missing source authority cannot silently create a task', async (t) => {
  const { page, editor, posts, start, refresh, use } = await draft(t, [
    { ...item, sourceRevision: undefined }, { ...item, sourceRevision: 'A'.repeat(64) },
    { ...item, sourceEnabled: undefined }, changed,
  ], 0, 320)
  await editor.fill('Edited before verification')
  for (let i = 0; i < 3; i++) {
    assert.ok(await start.isDisabled())
    await editor.press('Meta+Enter')
    await refresh.click()
  }
  await use.waitFor()
  assert.ok(await start.isDisabled())
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  assert.equal(await editor.inputValue(), 'Edited before verification')
  assert.deepEqual(posts, [])
})

test('unlinked tasks send no revision and legacy links have no invented revision', async (t) => {
  const { page, editor, posts, start } = await draft(t, [])
  await editor.fill(item.title)
  await start.click()
  await page.getByRole('heading', { name: item.title }).waitFor()
  assert.deepEqual(posts, [{ request: item.title, source: null, key: posts[0].key }])
  assert.equal(await page.getByText('Source revision used').count(), 0)
  const legacy = await draft(t, [item])
  await legacy.page.goto(origin + '/#/task/retry')
  await legacy.page.getByText('Task origin and revision').click()
  await legacy.page.getByText('Not recorded', { exact: true }).waitFor()
  assert.equal(await legacy.page.getByText(item.sourceRevision).count(), 0)
  assert.equal(await legacy.page.getByRole('link', { name: 'Imported activity', exact: true }).getAttribute('href'), sourceLink)
})
