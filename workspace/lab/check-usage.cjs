/* Synthetic receipts only. The first fixture matches the lab aggregates, not individual runs. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const session = { display: 'Developer', readTasks: true, namespace: 'platform-dev',
  projectName: 'Platform engineering', rancher: 'https://rancher.test' }
const receipts = [
  [1296, 184], [944, 156], [716, 91], [1480, 312], [980, 150], [1000, 155],
  [1110, 176], [512, 109], [1510, 182], [1070, 203], [1000, 155],
  [972, 120], [1140, 121], [1330, 134], [968, 99], [1332, 139],
].map(([inputTokens, outputTokens], i) => ({
  task: 'studio-example-' + (116 - i), phase: 'Succeeded',
  agent: i === 2 ? 'ci-summarizer' : 'engineering-executor',
  provider: [1, 5, 10].includes(i) ? 'OpenAI' : 'Ollama', model: 'qwen2.5-coder:7b',
  inputTokens, outputTokens, tools: i === 2 ? [{ name: 'read_ci_report', count: 1 }] : [],
  finishedAt: new Date(Date.UTC(2026, 11, 14, 18, -i * 37)).toISOString(),
}))

async function studio(t, responses, reader = true) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({ viewport: { width: 1440, height: 960 }, timezoneId: 'UTC' })
  page.setDefaultTimeout(5000)
  const errors = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  page.on('pageerror', (e) => errors.push(e.message))
  await page.route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin === origin && request.method() === 'GET') {
      const key = url.pathname
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json: { ...session, readTasks: reader } })
      if (key === '/api/catalog/registration') return route.fulfill({ json: { types: {} } })
      if (key === '/api/catalog' || key === '/api/tasks') return route.fulfill({ json: [] })
      if (key === '/api/usage' && responses.length) return route.fulfill(responses.shift())
      if (key === '/api/tasks/studio-example-114') return route.fulfill({ json: {
        metadata: { name: 'studio-example-114', generation: 1 }, spec: { request: 'Fixture task' },
        status: { phase: 'Succeeded', observedGeneration: 1 },
      } })
    }
    errors.push(request.method() + ' ' + url.pathname)
    return route.abort()
  })
  return page
}

async function checkTargets(page) {
  const targets = page.locator('.usage :is(a, button, input, select), a[href="#/usage"]:visible')
  const small = await targets.evaluateAll((controls) => {
    const minimum = innerWidth <= 960 ? 44 : 24
    return controls.filter((node) => {
      const { width, height } = node.getBoundingClientRect()
      return width < minimum || height < minimum
    }).map((node) => [node.tagName, node.textContent.trim(), node.getBoundingClientRect().height])
  })
  assert.deepEqual(small, [])
}

async function capture(page, name) {
  await page.evaluate(() => document.fonts.ready)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
  await checkTargets(page)
  if (process.env.HT_USAGE_SCREENSHOTS) {
    await page.screenshot({ path: path.join(process.env.HT_USAGE_SCREENSHOTS, name + '.png'),
      fullPage: page.viewportSize().width < 1100 })
  }
}

test('retained lab totals, provider keys, tool events, filters and keyboard navigation', async (t) => {
  const p = await studio(t, [{ json: { receipts } }])
  await p.goto(origin + '/#/studio')
  await p.setViewportSize({ width: 390, height: 844 })
  await p.getByRole('button', { name: 'Open navigation' }).press('Enter')
  await p.locator('nav a[href="#/usage"]').waitFor()
  await checkTargets(p)
  await p.keyboard.press('Escape')
  await p.setViewportSize({ width: 1440, height: 960 })
  await p.locator('header.studio-title').getByRole('link', { name: 'Usage metrics' }).press('Enter')
  await p.locator('.usage tbody').waitFor()
  assert.equal(await p.locator('nav [aria-current]').innerText(), 'Usage metrics')
  assert.equal(await p.getByRole('link', { name: 'Raw Prometheus' }).getAttribute('href'), '/api/metrics')
  assert.equal(await p.locator('.total').innerText(), '19,846')
  assert.deepEqual(await p.locator('.legend b').allTextContents(), ['17,360', '2,486'])
  assert.deepEqual(await p.locator('.coverage dd').allTextContents(), ['16', '0', '0'])
  assert.equal(await p.locator('tbody tr').count(), 16)
  assert.match(await p.locator('.events').innerText(), /1 call in 1 run/)
  const models = p.locator('.model-row')
  assert.match(await models.first().innerText(), /Ollama.*14,416.*2,020/s)
  assert.match(await models.last().innerText(), /OpenAI-compatible API.*2,944.*466/s)
  await capture(p, 'usage-light')
  await p.setViewportSize({ width: 1280, height: 800 })
  await capture(p, 'usage-laptop')
  await p.setViewportSize({ width: 390, height: 844 })
  await capture(p, 'usage-mobile')
  await p.setViewportSize({ width: 1440, height: 960 })
  await p.emulateMedia({ colorScheme: 'dark' })
  await capture(p, 'usage-dark')
  await models.last().press('Enter')
  await p.locator('#run-details:focus').waitFor()
  await checkTargets(p)
  assert.deepEqual(JSON.parse(await p.getByLabel('Provider and model').inputValue()), ['OpenAI', receipts[1].model])
  assert.equal(await p.locator('tbody tr').count(), 3)
  await p.getByRole('button', { name: 'Clear filters' }).click()
  await p.getByLabel('Search runs').fill('example-114')
  assert.equal(await p.locator('tbody tr').count(), 1)
  await p.getByLabel('Token coverage', { exact: true }).selectOption('Unreported')
  await p.getByText('No runs match these filters.').waitFor()
  await p.locator('.events button').press('Enter')
  assert.equal(await p.locator('tbody tr').count(), 1)
  await p.getByRole('link', { name: 'studio-example-114' }).press('Enter')
  await p.getByRole('heading', { name: 'Fixture task' }).waitFor()
})

test('partial, unreported and zero, including failed runs, on narrow screens', async (t) => {
  const partial = [
    { ...receipts[0], inputTokens: 0, outputTokens: null, finishedAt: null, phase: 'Failed',
      tools: [{ name: 'fetch_file', count: 2 }, { name: 'read_ci_report', count: 1 }] },
    { ...receipts[1], inputTokens: null, outputTokens: null, provider: 'unknown', model: 'unknown' },
    { ...receipts[2], inputTokens: 0, outputTokens: 0 },
    { ...receipts[3], inputTokens: null, outputTokens: 8, task: 'task/' + 'x'.repeat(60),
      provider: 'OpenAI', model: 'example-model' },
  ]
  const p = await studio(t, [{ json: { receipts: partial } }, { status: 503, json: {} },
    { json: { receipts: [partial[1]] } }])
  await p.goto(origin + '/#/usage')
  await p.locator('tbody').waitFor()
  assert.deepEqual(await p.locator('.coverage dd').allTextContents(), ['1', '2', '1'])
  assert.deepEqual(await p.locator('.legend b').allTextContents(), ['0', '8'])
  assert.deepEqual(await p.locator('.events button b').allTextContents(), ['2', '2'])
  assert.match(await p.locator('tbody tr').last().innerText(), /OpenAI-compatible API.*example-model/s)
  assert.match(await p.locator('tbody tr').first().innerText(), /0.*Missing.*Not recorded.*Failed/s)
  assert.match(await p.locator('tbody a').last().getAttribute('href'), /^#\/task\/task%2F/)
  for (const width of [320, 390, 720, 768, 1024, 1280]) {
    await p.setViewportSize({ width, height: 844 })
    await capture(p, 'usage-mixed-' + width)
  }
  await p.setViewportSize({ width: 390, height: 844 })
  await p.emulateMedia({ colorScheme: 'dark' })
  await capture(p, 'usage-mixed-dark')
  await p.getByRole('button', { name: 'Review 3 incomplete runs' }).press('Enter')
  assert.equal(await p.locator('tbody tr').count(), 3)
  await checkTargets(p)
  await p.getByLabel('Tool', { exact: true }).selectOption('fetch_file')
  assert.equal(await p.locator('tbody tr').count(), 1)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await p.getByRole('alert').waitFor()
  assert.match(await p.getByRole('alert').innerText(), /last successful snapshot/)
  assert.equal(await p.locator('tbody tr').count(), 1)
  await checkTargets(p)
  await p.getByRole('button', { name: 'Try again' }).click()
  await p.getByText('Not reported', { exact: true }).waitFor()
  assert.deepEqual(await p.locator('.legend b').allTextContents(), ['Missing', 'Missing'])
  await p.getByText('No tool calls were recorded.').waitFor()
})

test('failed requests, retry, empty project and catalog-only access', async (t) => {
  const p = await studio(t, [{ status: 503, json: { detail: 'No snapshot available.' } }, { json: { receipts: [] } }])
  await p.goto(origin + '/#/usage')
  await p.getByRole('alert').waitFor()
  await capture(p, 'usage-error')
  await p.getByRole('button', { name: 'Try again' }).click()
  await p.getByText('No executor receipts yet').waitFor()
  await capture(p, 'usage-empty')
  assert.equal(await p.locator('.total').count(), 0)
  const denied = await studio(t, [], false)
  await denied.goto(origin + '/#/usage')
  await denied.waitForURL('**/#/catalog')
  assert.equal(await denied.getByRole('link', { name: 'Usage metrics' }).count(), 0)
})

test('elapsed time and owner decisions remain distinct from successful execution', async (t) => {
  const runs = receipts.slice(0, 6).map((run, i) => ({
    ...run,
    evaluation: ['accepted', 'needs-work', 'accepted', null, null, null][i],
    durationMs: [2000, 0, 7400, 350, null, -50][i],
  }))
  const p = await studio(t, [{ json: { receipts: runs } }, { json: { receipts: [
    { ...receipts[0], durationMs: 50 }, receipts[1], receipts[2],
  ] } }, { json: { receipts: [receipts[0]] } }])
  await p.goto(origin + '/#/usage')
  await p.locator('tbody').waitFor()
  const times = p.locator('.timing dd')
  assert.deepEqual(await times.allTextContents(), ['1.175 s', '7.4 s'])
  assert.match(await p.locator('.timing small').innerText(), /4 of 6 timed/)
  assert.deepEqual(await p.locator('.verdict b').allTextContents(), ['2', '1', '3'])
  await p.getByRole('button', { name: 'Needs work 1' }).press('Enter')
  await p.locator('#run-details:focus').waitFor()
  assert.equal(await p.locator('tbody tr').count(), 1)
  assert.match(await p.locator('tbody tr').innerText(), /0 ms.*Needs work.*Completed/s)
  await p.getByRole('button', { name: 'Clear filters' }).press('Enter')
  await p.getByRole('button', { name: 'No verdict 3' }).click()
  assert.equal(await p.locator('tbody tr').count(), 3)
  assert.match(await p.locator('tbody tr').last().innerText(), /Unknown.*No verdict/s)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await p.getByText('1 of 3 timed', {exact: false}).waitFor()
  assert.deepEqual(await times.allTextContents(), ['50 ms', '50 ms'])
  await p.getByRole('button', { name: 'Refresh' }).click()
  await p.getByText('0 of 1 timed', {exact: false}).waitFor()
  assert.deepEqual(await times.allTextContents(), ['Unknown', 'Unknown'])
})
