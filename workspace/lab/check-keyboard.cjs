/* Drive the built Studio with real key events. Only local assets and synthetic reads are allowed. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const owner = 'developer'
const brief = { outcome: 'Validate retry limits', context: 'A Python client', constraints: 'Use integers',
  acceptance: 'Reject negative limits.' }
const suggestion = { id: 'a'.repeat(64), case: { name: 'retry-policy', version: '1.0.0', generation: 2, approvedBy: 'reviewer' },
  question: 'How should zero behave?', reason: 'Zero may disable retries.', acceptance: 'Accept zero.' }
const planned = { category: 'Skill', name: 'retry-checks', displayName: 'Retry checks', version: '1.2.0',
  reference: 'retry-checks@1.2.0', settings: { instructions: 'Check negative limits.' } }
const current = { name: planned.name, namespace: 'example', generation: 4, reviewState: 'Pending review', status: {},
  spec: { category: 'Skill', displayName: planned.displayName, version: '1.3.0', enabled: true,
    reviewRequired: true, settings: { instructions: 'Check negative limits and fractions.' } } }
const tasks = [
  { name: 'peer', owner: 'teammate', phase: 'Planned', planReady: true, request: 'Review timeout rules' },
  { name: 'plan', owner, phase: 'Planned', planReady: true, request: 'Check retry limits' },
  { name: 'brief', owner, phase: 'AwaitingConfirmation', request: 'Define retry behavior' },
]
function detail(task, fields) {
  return { metadata: { name: task.name, generation: 1 }, spec: { requestedBy: task.owner, request: task.request },
    status: { phase: task.phase, observedGeneration: 1, brief, ...fields } }
}
const reads = {
  '/api/session': { owner, display: 'Developer', author: true, readTasks: true, editTasks: true,
    projectName: 'Example project', namespace: 'example', rancher: 'https://rancher.test' },
  '/api/tasks': tasks,
  '/api/tasks/plan': detail(tasks[1], { plan: { ready: true, components: [planned] } }),
  '/api/tasks/brief': detail(tasks[2], { caseSuggestion: suggestion }),
  '/api/catalog': [current],
  '/api/catalog/registration': { types: {}, guard: true },
  '/api/catalog/retry-checks/access': { canEdit: false, canReview: false },
}

async function studio(t, width) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const errors = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', viewport: { width, height: 844 } })
  page.setDefaultTimeout(5000)
  page.on('pageerror', (error) => errors.push(error.message))
  await page.context().route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const key = url.pathname
    if (url.origin === origin && request.method() === 'GET' && !url.search) {
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (Object.hasOwn(reads, key)) return route.fulfill({ json: reads[key] })
    }
    errors.push(request.method() + ' ' + key)
    return route.abort()
  })
  await page.goto(origin + '/#/studio')
  return page
}

// Locators only observe the current focus. Tab must reach each target without a shortcut.
async function tabTo(page, target, limit = 16, key = 'Tab') {
  await target.waitFor()
  for (let step = 0; step < limit; step++) {
    await page.keyboard.press(key)
    if (await target.evaluate((el) => el === document.activeElement)) {
      assert.ok(await target.evaluate((el) => {
        const box = el.getBoundingClientRect()
        return el.matches(':focus-visible') && getComputedStyle(el).outlineStyle !== 'none' &&
          box.bottom > 0 && box.top < innerHeight && box.right > 0 && box.left < innerWidth
      }), 'Expected visible keyboard focus on ' + target)
      return
    }
  }
  assert.fail(key + ' did not reach ' + target)
}

async function openAction(page, label, task) {
  const queue = page.getByRole('button', { name: 'My actions 2', exact: true })
  const peer = page.getByRole('link', { name: /Review timeout rules/ })
  await peer.waitFor()
  await tabTo(page, page.getByRole('button', { name: 'Skip to content' }), 1)
  await page.keyboard.press('Enter')
  await page.locator('main:focus').waitFor()
  await tabTo(page, queue)
  await page.keyboard.press('Space')
  const filter = page.getByRole('combobox', { name: 'Filter by action' })
  await tabTo(page, filter, 1)
  assert.equal(await queue.getAttribute('aria-pressed'), 'true')
  assert.equal(await peer.count(), 0)
  await page.keyboard.press(label[0].toLowerCase())
  const link = page.getByRole('link', { name: new RegExp(task.request + '.*' + label) })
  await tabTo(page, link, 1)
  assert.equal((await filter.locator('option:checked').innerText()).trim(), label + ' (1)')
  assert.equal(await link.getAttribute('href'), '#/task/' + task.name)
  await page.keyboard.press('Enter')
  await page.getByRole('heading', { name: task.request, exact: true }).waitFor()
  await page.locator('main:focus').waitFor()
}

for (const width of [1280, 390]) {
  test('keyboard review compares a planned skill with its current revision at ' + width + 'px', async (t) => {
    const page = await studio(t, width)
    await openAction(page, 'Review plan', tasks[1])
    assert.ok(await page.getByRole('button', { name: 'Run in Substrate' }).isEnabled())
    await tabTo(page, page.getByText('Planned revision', { exact: true }))
    await page.keyboard.press('Space')
    await page.getByText(planned.settings.instructions, { exact: true }).waitFor()
    await page.getByText('Skill · 1.2.0', { exact: true }).waitFor()
    await tabTo(page, page.getByRole('link', { name: 'Retry checks' }), 1, 'Shift+Tab')
    await page.keyboard.press('Enter')
    await page.getByRole('heading', { name: 'Skill instructions' }).waitFor()
    await page.locator('main:focus').waitFor()
    await page.getByText('Skill · 1.3.0', { exact: true }).waitFor()
    await page.getByText(current.spec.settings.instructions, { exact: true }).waitFor()
    await page.getByText('Pending review · generation 4').waitFor()
    await page.getByText(/A project reviewer can record/).waitFor()
    assert.equal(await page.getByRole('button', { name: /Approve generation|Reject revision/ }).count(), 0)
  })

  test('keyboard dismissal preserves the owner’s acceptance check at ' + width + 'px', async (t) => {
    const page = await studio(t, width)
    await openAction(page, 'Confirm brief', tasks[2])
    const offer = page.getByRole('region', { name: 'Optional Case check' })
    const criteria = page.getByRole('textbox', { name: 'Acceptance criteria' })
    await offer.getByText(suggestion.acceptance, { exact: true }).waitFor()
    assert.equal(await criteria.inputValue(), brief.acceptance)
    await tabTo(page, offer.getByRole('button', { name: 'Dismiss' }))
    await page.keyboard.press('Enter')
    await offer.getByText('Dismissed. Your criteria are unchanged.').waitFor()
    await offer.getByRole('button', { name: 'Undo' }).waitFor()
    await tabTo(page, criteria, 6)
    assert.equal(await criteria.inputValue(), brief.acceptance)
    assert.ok(await page.getByRole('button', { name: 'Confirm brief & plan' }).isVisible())
  })
}
