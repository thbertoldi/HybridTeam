/* Real Studio UI and routes. The isolated project and OBS history are synthetic. */
const assert = require('node:assert/strict')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const fs = require('node:fs')
const path = require('node:path')
const readline = require('node:readline')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

test('Studio previews a single build and drops the receipt when a new read loses its grant', { timeout: 30000 }, async t => {
  const server = spawn(process.env.STUDIO_PYTHON || path.join(__dirname, '../.venv/bin/python'),
    ['-B', path.join(__dirname, 'obs_fixture.py')], { stdio: ['ignore', 'pipe', 'inherit'] })
  const exited = once(server, 'exit')
  let file
  t.after(async () => {
    server.kill('SIGTERM')
    await exited
    if (file) assert.ok(!fs.existsSync(file), 'Fixture login must be removed')
  })
  const lines = readline.createInterface({ input: server.stdout })
  const output = lines[Symbol.asyncIterator]()
  const { value: origin } = await output.next()
  assert.match(origin, /^http:\/\/127\.0\.0\.7:\d+$/)
  file = (await output.next()).value
  const login = JSON.parse(fs.readFileSync(file, 'utf8'))

  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  t.after(() => browser.close())
  const page = await browser.newPage({ serviceWorkers: 'block', viewport: { width: 1440, height: 1000 } })
  page.setDefaultTimeout(6000)
  const errors = [], calls = []
  page.on('pageerror', err => errors.push(err.message))
  await page.route('**/*', route => {
    const url = new URL(route.request().url())
    if (url.origin !== origin) {
      errors.push('External browser request')
      return route.abort()
    }
    if (url.pathname.includes('/obs-')) calls.push(url.pathname)
    return route.continue()
  })

  const button = name => page.getByRole('button', { name, exact: true })
  const panel = page.getByRole('region', { name: 'Public OBS build history' })
  const plan = '/api/catalog/result/obs-plan'
  const read = '/api/catalog/result/obs-read'
  async function click(name, route, status) {
    const [response] = await Promise.all([page.waitForResponse(origin + route), button(name).click()])
    assert.equal(response.status(), status)
    assert.equal(response.request().method(), 'POST')
    return response
  }

  await page.goto(origin)
  await page.getByLabel('Username').fill(login.username)
  await page.getByLabel('Password').fill(login.password)
  await button('Sign in').click()
  await page.getByRole('heading', { name: 'Task studio' }).waitFor()
  await page.goto(origin + '/#/catalog/result')
  await panel.waitFor()
  assert.deepEqual(calls, [])
  const preview = await (await click('Preview OBS read', plan, 200)).json()
  await panel.getByText('openSUSE:Factory / coreutils').waitFor()
  await panel.getByText('97080145501f45fc8ba97c4b9d9a6a5d').waitFor()
  assert.deepEqual(calls, [plan])
  const receipt = await (await click('Read build history', read, 200)).json()
  assert.deepEqual(receipt, { target: preview.target, evidence: 'finished_job', status: 'succeeded', finishedAtUnix: 1767225600 })
  const finished = panel.getByText('Finished job · succeeded')
  await finished.waitFor()

  await click('Preview OBS read', plan, 200)
  await button('Read build history').waitFor()
  assert.equal(await finished.count(), 0)
  fs.writeFileSync(path.join(path.dirname(file), 'revoked'), '', { flag: 'wx' })
  await click('Read build history', read, 403)
  await panel.getByText(/Access denied/).waitFor()
  assert.equal(await finished.count(), 0)
  assert.equal(await button('Read build history').count(), 0)
  assert.deepEqual(calls, [plan, read, plan, read])
  assert.deepEqual(errors, [])
})
