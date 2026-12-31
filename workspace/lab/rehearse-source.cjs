/* Exercise the compiled Studio and its real API against a disposable local project. */
const assert = require('node:assert/strict')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const fs = require('node:fs')
const path = require('node:path')
const readline = require('node:readline')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const button = (page, name) => page.getByRole('button', { name, exact: true })
const text = (page, name) => page.getByText(name, { exact: true })
const original = { summary: 'Document pagination', description: 'Show the next page.', updated: '2026-01-01T00:00:00Z' }
const changed = { ...original, summary: 'Document the final page', description: 'Explain an empty cursor.' }
const edited = 'Document cursor pagination for the Python SDK.\nInclude a runnable example and an empty cursor test.'

async function rehearse(origin, ctx, folder, writeIssue, scenario) {
  ctx.setDefaultTimeout(10000)
  const errors = []
  ctx.on('weberror', event => errors.push(event.error().message))
  await ctx.route('**/*', route => {
    if (new URL(route.request().url()).origin === origin) return route.continue()
    errors.push('Unexpected external request')
    return route.abort()
  })
  const page = await ctx.newPage()
  const capture = name => page.screenshot({ path: path.join(folder, name + '.png'), fullPage: true, animations: 'disabled' })
  const get = async endpoint => {
    const response = await ctx.request.get(origin + '/api/' + endpoint)
    assert.equal(response.status(), 200)
    return response.json()
  }
  const postWithButton = async (target, label, endpoint, expected) => {
    const [response] = await Promise.all([
      target.waitForResponse(r => r.url().endsWith(endpoint) && r.request().method() === 'POST'),
      button(target, label).click(),
    ])
    assert.equal(response.status(), expected, label)
    return response
  }
  await page.goto(origin)
  await page.getByLabel('Username').fill('fixture')
  await page.getByLabel('Password').fill('fixture')
  await button(page, 'Sign in').click()
  await page.getByRole('heading', { name: 'Task studio' }).waitFor()
  const manager = await ctx.newPage()
  await manager.goto(origin + '/#/connections')
  await manager.getByRole('group', { name: 'Providers' }).getByRole('button', { name: /^Jira\b/ }).click()
  const tracker = manager.getByRole('region', { name: 'Connect to Jira' })
  await tracker.getByText('ENG', { exact: true }).waitFor()
  assert.equal(await tracker.getByRole('link', { name: 'Inspect revision' }).getAttribute('href'), '#/catalog/tracker-items')
  await tracker.getByLabel('Connection name').fill('Team tracker')
  const connection = await (await postWithButton(manager, 'Save connection', '/connections', 201)).json()
  assert.equal(connection.catalogRevision.name, 'tracker-items')
  assert.equal(connection.project, 'ENG')
  const sync = async fields => {
    writeIssue(fields)
    await postWithButton(manager, 'Sync now', '/sync', 200)
    const items = await get('activity')
    assert.equal(items.length, 1)
    return items[0]
  }
  const first = await sync(original)
  await page.getByRole('link', { name: 'Activity', exact: true }).click()
  await page.getByLabel('Draft from a synced item').fill('ENG-7')
  await button(page, 'Open draft').click()
  const composer = page.locator('#task-request')
  const details = page.locator('.source-details > summary')
  await details.waitFor()
  assert.equal(await text(page, first.sourceRevision).isVisible(), false)
  await details.press('Enter')
  await text(page, first.sourceRevision).waitFor()
  await details.press('Space')
  assert.equal(await composer.inputValue(), original.summary + '\n\n' + original.description)
  await composer.fill(edited)
  await capture('01-draft')

  const tasks = () => get('tasks')
  if (scenario) {
    // Capture the observable behavior even on a regression. The standalone rehearsal
    // below still asserts the entire expected sequence, including recovery and retry.
    let latest = first
    if (scenario === 'source-changed') latest = await sync(changed)
    else if (scenario === 'source-paused') await postWithButton(manager, 'Pause', '/state', 200)
    else throw Error('Unknown source scenario.')
    const [response] = await Promise.all([
      page.waitForResponse(r => r.url() === origin + '/api/tasks' && r.request().method() === 'POST'),
      button(page, 'Start a task').click(),
    ])
    if (response.status() === 409) {
      const warning = scenario === 'source-changed' ? 'Source changed' : 'Source paused'
      await text(page, warning).waitFor({ timeout: 3000 }).catch(() => {})
    } else if (response.status() === 201) {
      await page.waitForURL('**/#/task/*')
    }
    await capture('02-observed')
    const draftPreserved = await composer.count() === 1 && await composer.inputValue() === edited
    assert.deepEqual(errors, [])
    return { sourceBefore: first.sourceRevision, sourceAfter: latest.sourceRevision,
      httpStatus: response.status(), submissions: (await tasks()).length, draftPreserved }
  }
  const start = expected => postWithButton(page, 'Start a task', '/api/tasks', expected)
  const checkBlocked = async message => {
    await text(page, message).waitFor()
    assert.equal(await composer.inputValue(), edited)
    assert.ok(await button(page, 'Start a task').isDisabled())
    assert.deepEqual(await tasks(), [])
  }
  const second = await sync(changed)
  assert.equal(first.id, second.id)
  assert.equal(first.recorded, second.recorded)
  assert.notEqual(first.sourceRevision, second.sourceRevision)
  const stale = (await start(409)).request().postDataJSON()
  assert.equal(stale.sourceRevision, first.sourceRevision)
  await checkBlocked('Source changed')
  await text(page, original.description).waitFor()
  await text(page, changed.description).waitFor()
  await capture('02-changed')
  const [review] = await Promise.all([
    ctx.waitForEvent('page'), page.getByRole('link', { name: 'Review source' }).click(),
  ])
  await review.getByRole('heading', { name: changed.summary }).waitFor()
  await review.close()
  await button(page, 'Use current revision').click()
  assert.equal(await composer.inputValue(), edited)
  assert.deepEqual(await tasks(), [])

  await postWithButton(manager, 'Pause', '/state', 200)
  const paused = (await start(409)).request().postDataJSON()
  assert.deepEqual(paused, { ...stale, sourceRevision: second.sourceRevision })
  await checkBlocked('Source paused')
  await capture('03-paused')
  await postWithButton(manager, 'Resume', '/state', 200)
  await button(page, 'Refresh source').click()
  await button(page, 'Use current revision').click()
  assert.equal(await composer.inputValue(), edited)
  assert.deepEqual(await tasks(), [])
  const response = await start(201)
  assert.deepEqual(response.request().postDataJSON(), paused)
  const created = await response.json()
  assert.equal(created.spec.request, edited)
  const meta = created.metadata
  assert.equal(meta.annotations['hybridteam.local/source'], first.id)
  assert.equal(meta.annotations['hybridteam.local/connection'], connection.id)
  assert.equal(meta.annotations['hybridteam.local/source-revision'], second.sourceRevision)
  await page.waitForURL('**/#/task/' + meta.name)
  await text(page, 'Task origin and revision').click()
  await text(page, 'Source revision used').waitFor()
  await text(page, second.sourceRevision).waitFor()
  await capture('04-created')

  const latest = await sync({ ...changed, summary: 'Describe pagination limits' })
  assert.notEqual(latest.sourceRevision, second.sourceRevision)
  await postWithButton(manager, 'Pause', '/state', 200)
  const retry = await ctx.request.post(origin + '/api/tasks', {
    data: paused, headers: { Origin: origin, 'X-HybridTeam-Workspace': '1' },
  })
  assert.equal(retry.status(), 201)
  assert.deepEqual(await retry.json(), created)
  const { provenance, ...stored } = await get('tasks/' + meta.name)
  assert.deepEqual(stored, created)
  assert.equal(provenance.state, 'changed')
  assert.equal(provenance.enabled, false)
  assert.equal(provenance.source.id, first.id)
  assert.equal(provenance.source.revision, second.sourceRevision)
  assert.equal(provenance.source.title, changed.summary)
  const saved = await tasks()
  assert.equal(saved.length, 1)
  assert.equal(saved[0].originRevision, second.sourceRevision)
  await page.reload()
  await text(page, 'Task origin and revision').click()
  await text(page, second.sourceRevision).waitFor()
  await page.getByRole('link', { name: 'Imported activity', exact: true }).click()
  await page.getByRole('heading', { name: latest.title }).waitFor()
  await capture('05-latest')
  assert.deepEqual(errors, [])
  return {
    fixture: 'Synthetic ENG-7, local Studio + API, no execution', request: edited,
    originalRevision: first.sourceRevision, submitted: meta.annotations, currentRevision: latest.sourceRevision,
    task: meta.name, uid: meta.uid, count: saved.length, identicalReplay: true,
    changed: 409, paused: 409, created: response.status(), replayed: retry.status(),
  }
}

async function exercise(browser, folder, scenario) {
  const issue = path.join(folder, 'issue.json')
  const writeIssue = fields => fs.writeFileSync(issue, JSON.stringify(fields))
  writeIssue(original)
  const python = process.env.STUDIO_PYTHON || path.join(__dirname, '../.venv/bin/python')
  const server = spawn(python, ['-B', path.join(__dirname, 'source_fixture.py'), '--issue', issue],
    { stdio: ['ignore', 'pipe', 'inherit'] })
  const exited = once(server, 'exit')
  let ctx
  try {
    const lines = readline.createInterface({ input: server.stdout })
    const origin = await Promise.race([once(lines, 'line').then(([line]) => line), exited.then(() => '')])
    assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
    ctx = await browser.newContext({ viewport: { width: 1440, height: 980 }, serviceWorkers: 'block' })
    return await rehearse(origin, ctx, folder, writeIssue, scenario)
  } finally {
    server.kill('SIGTERM')
    await Promise.all([exited, ctx?.close()])
  }
}

async function main() {
  if (process.argv.length !== 3) throw Error('Specify a new output directory.')
  const folder = path.resolve(process.argv[2])
  fs.mkdirSync(folder, { mode: 0o700 })
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  try {
    const report = await exercise(browser, folder)
    fs.writeFileSync(path.join(folder, 'evidence.json'), JSON.stringify(report, null, 2) + '\n')
    console.log('Studio source rehearsal passed. Evidence in ' + folder)
  } finally {
    await browser.close()
  }
}

module.exports = { exercise, chromium }
if (require.main === module) main().catch(error => {
  console.error(error)
  process.exitCode = 1
})
