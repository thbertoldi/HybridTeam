/* Exercise the built Studio against synthetic responses without a cluster, sign-in or provider. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require('../../tests/rancher-ui/node_modules/playwright')

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const item = {
  id: '9'.repeat(32), title: 'Validate a Python retry count', body: 'Return a function.',
  connection_name: 'Engineering', kind: 'issue', source_key: 'ENG-17', refs: [],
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
