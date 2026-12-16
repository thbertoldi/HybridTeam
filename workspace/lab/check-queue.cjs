/* Exercise the built Studio against synthetic, read-only project responses. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const session = { owner: 'developer', display: 'Developer', readTasks: true, editTasks: true, author: true,
  namespace: 'engineering', projectName: 'Example project', rancher: 'https://rancher.test' }
const task = (name, phase, request, fields) => ({
  name, phase, request, created: '2026-12-15T11:30:00Z', owner: session.owner, accepted: null, ...fields,
})
const tasks = [
  task('delivery', 'Succeeded', 'Summarize the latest CI report', { hasRun: true }),
  task('peer', 'Clarifying', 'Classify unresolved issues', { owner: 'teammate' }),
  task('config', 'Planned', 'Validate the retry configuration', { planReady: true }),
  task('reply', 'Clarifying', 'Identify flaky tests in the release suite', { origin: 'sample' }),
  task('grant', 'Blocked', 'Inspect the deployment logs', { scheduled: 'sample' }),
  task('brief', 'AwaitingConfirmation', 'Draft release notes for the patch'),
  task('failure', 'Failed', 'Collect the CI failure evidence', { hasRun: true }),
  task('evaluated', 'Succeeded', 'Record an accepted result', { hasRun: true, accepted: 'accepted' }),
  task('rework', 'Failed', 'Record a reviewed failure', { hasRun: true, accepted: 'needs-work' }),
  task('stale', 'Processing', 'Recheck the latest revision', { hasRun: true, planReady: true }),
  task('no-plan', 'Planned', 'Wait for a plan'),
  task('not-ready', 'Planned', 'Wait for a grant', { planReady: false }),
  task('no-receipt', 'Succeeded', 'Check for missing evidence'),
  task('no-run', 'Failed', 'Check an early failure', { hasRun: false }),
  task('running', 'Running', 'Check the package metadata', { planReady: true }),
  task('other', 'Succeeded', 'Review another delivery', { hasRun: true, owner: 'teammate' }),
]

async function studio(t) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({ viewport: { width: 1366, height: 900 }, timezoneId: 'UTC' })
  page.setDefaultTimeout(5000)
  const data = { session, tasks }
  const catalog = ['Engineering executor', 'CI report reader'].map((displayName, i) => ({
    name: 'agent-' + i, spec: { enabled: true, category: 'Agent', displayName,
      capabilities: [i === 0 ? 'engineering.deliver' : 'ci.read-report'] },
  }))
  const errors = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  page.on('pageerror', (error) => errors.push(error.message))
  await page.route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin === origin && request.method() === 'GET') {
      const key = url.pathname
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json: data.session })
      if (key === '/api/catalog') return route.fulfill({ json: catalog })
      if (key === '/api/tasks') return route.fulfill({ json: data.tasks })
      const item = tasks.find((row) => key === '/api/tasks/' + row.name)
      if (item) return route.fulfill({ json: {
        metadata: { name: item.name, generation: 1 }, spec: { request: item.request, requestedBy: item.owner },
        status: { phase: item.phase, observedGeneration: 1, plan: item.planReady ? { ready: true } : null,
          run: item.hasRun ? { result: 'Example result' } : null },
      } })
    }
    errors.push(request.method() + ' ' + url.pathname)
    return route.abort()
  })
  await page.goto(origin + '/#/studio')
  await page.locator('.task-row').first().waitFor()
  return { page, data }
}

async function checkLayout(page, width) {
  await page.setViewportSize({ width, height: 844 })
  await page.evaluate(() => document.fonts.ready)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  assert.ok(await page.locator('.task-row').evaluateAll((rows) =>
    rows.every((row) => row.querySelector('.row-body').offsetWidth >= row.offsetWidth / 2)))
  assert.ok(await page.locator('.filters button, .filters select, .task-row').evaluateAll((nodes) =>
    nodes.every((el) => el.offsetHeight >= (innerWidth <= 720 ? 44 : 24))))
  if (process.env.HT_QUEUE_SCREENSHOTS) {
    const file = path.join(process.env.HT_QUEUE_SCREENSHOTS, 'queue-' + width + '.png')
    await page.screenshot({ path: file, fullPage: true })
  }
}

test('owner queue groups next actions, preserves search and links to the task without writes', async (t) => {
  const { page, data } = await studio(t)
  const rows = page.locator('.task-row')
  const queue = page.getByRole('button', { name: 'My actions 6' })
  const filter = page.getByRole('combobox', { name: 'Filter by action' })
  assert.equal(await rows.count(), tasks.length)
  assert.equal(await page.locator('.next-action').count(), 6)
  await page.getByRole('button', { name: 'Mine 14' }).click()
  assert.equal(await rows.count(), 14)
  await queue.press('Enter')
  assert.deepEqual(await page.locator('.next-action').allTextContents(),
    ['Answer question', 'Confirm brief', 'Inspect block', 'Review plan', 'Evaluate result', 'Evaluate result'])
  for (const width of [1366, 1024, 768, 320, 390]) await checkLayout(page, width)
  await page.emulateMedia({ colorScheme: 'dark' })
  await checkLayout(page, 414)
  await queue.focus()
  await page.keyboard.press('Tab')
  assert.ok(await filter.evaluate((el) => el === document.activeElement))
  for (const [key, names] of Object.entries({ answer: ['reply'], confirm: ['brief'], block: ['grant'],
    plan: ['config'], evaluate: ['delivery', 'failure'] })) {
    await filter.selectOption(key)
    assert.deepEqual(await rows.evaluateAll((links) => links.map((a) => a.hash)), names.map((n) => '#/task/' + n))
  }
  await page.getByLabel('Search tasks').fill('failure')
  assert.equal(await rows.count(), 1)
  data.tasks = tasks.filter((item) => item.name !== 'failure')
  await page.getByRole('button', { name: 'Refresh tasks' }).click()
  await page.getByText('No matching tasks in this view.').waitFor()
  await page.getByRole('button', { name: 'Clear filters' }).click()
  assert.equal(await rows.count(), tasks.length - 1)
  await page.getByRole('button', { name: 'My actions 5' }).click()
  await filter.selectOption('evaluate')
  await rows.press('Enter')
  await page.getByRole('heading', { name: 'Owner evaluation' }).waitFor()
  await page.getByRole('link', { name: 'Task studio', exact: true }).click()
  await page.setViewportSize({ width: 1280, height: 800 })
  await page.getByRole('link', { name: /Review plan/ }).click()
  await page.getByRole('button', { name: 'Run in Substrate' }).waitFor()
})

test('creation alone, missing identity and missing permission never expose actions', async (t) => {
  const { page, data } = await studio(t)
  for (const overrides of [{ editTasks: false }, { editTasks: undefined }, { editTasks: 'true' },
    { owner: undefined }, { owner: '' }]) {
    data.session = { ...session, ...overrides }
    await page.reload()
    await page.locator('.task-row').first().waitFor()
    assert.equal(await page.locator('.task-row').count(), tasks.length)
    assert.equal(await page.locator('.next-action').count(), 0)
    assert.equal(await page.getByRole('button', { name: /My actions/ }).count(), 0)
    assert.equal(await page.locator('.task-row[href="#/task/peer"]').count(), 1)
  }
  data.session = { ...session, author: false }
  await page.reload()
  await page.getByRole('button', { name: 'My actions 6' }).waitFor()
})
