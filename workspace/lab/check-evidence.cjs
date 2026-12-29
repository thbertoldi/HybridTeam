/* Exercise the built Studio and local API with a disposable synthetic project. */
const assert = require('node:assert/strict')
const { test } = require('node:test')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const path = require('node:path')
const fs = require('node:fs')
const readline = require('node:readline')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

async function setup(t) {
  const server = spawn(process.env.STUDIO_PYTHON || path.join(__dirname, '../.venv/bin/python'),
    ['-B', path.join(__dirname, 'review_fixture.py')], { stdio: ['ignore', 'pipe', 'inherit'] })
  const exited = once(server, 'exit')
  t.after(async () => { server.kill('SIGTERM'); await exited })
  const lines = readline.createInterface({ input: server.stdout })
  const origin = await Promise.race([once(lines, 'line').then(([line]) => line), exited.then(() => '')])
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/)
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  t.after(() => browser.close())
  const errors = []
  const page = await browser.newPage({ viewport: { width: 1440, height: 1000 }, serviceWorkers: 'block' })
  page.setDefaultTimeout(6000)
  page.on('pageerror', e => errors.push(e.message))
  await page.route('**/*', route => {
    if (new URL(route.request().url()).origin === origin) return route.continue()
    errors.push('External request')
    return route.abort()
  })
  const button = name => page.getByRole('button', { name })
  const text = value => page.getByText(value, { exact: true })
  const review = page.locator('.delivery')
  const capture = async name => {
    await page.evaluate(() => document.fonts.ready)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
    if (process.env.HT_REVIEW_SHOTS)
      await review.screenshot({ path: path.join(process.env.HT_REVIEW_SHOTS, name + '.png'), animations: 'disabled' })
  }
  const open = async name => {
    await page.goto(origin + '/#/task/' + name)
    await page.getByRole('heading', { name: 'Execution result' }).waitFor()
  }
  await page.goto(origin)
  await page.getByLabel('Username').fill('fixture')
  await page.getByLabel('Password').fill('fixture')
  await button('Sign in').click()
  await page.getByRole('heading', { name: 'Task studio' }).waitFor()
  await open('draft')
  return { browser, page, errors, origin, button, text, review, capture, open }
}

test('preserve an interrupted execution ID without inviting a retry or evaluation', async (t) => {
  const { page, origin, button, errors } = await setup(t)
  await page.goto(origin + '/#/task/interrupted')
  await page.getByRole('heading', { name: 'Execution outcome unknown' }).waitFor()
  await page.getByText('ht-example-uncertain', { exact: true }).waitFor()
  assert.equal(await button(/Run in Substrate|Save evaluation|Retry/).count(), 0)
  assert.deepEqual(errors, [])
})

test('compare the same documentation and test deliveries before deciding', async (t) => {
  const { page, review, capture, open, errors } = await setup(t)
  for (const name of ['migration', 'regression']) {
    await open(name)
    await capture(name)
    const initial = await review.innerText()
    const observed = name === 'migration' ? 'Unknown option --page (exit 2)' : 'True accepted as 1'
    const absent = name === 'migration' ? 'Show how to stop at the last page.' : 'Accept zero retries.'
    // Record panel visibility separately from human detection, time and judgement.
    console.log(name, JSON.stringify({
      contraryObservationShown: initial.includes(observed),
      missingCriterionShown: initial.includes(absent),
      twoClaimsShown: initial.includes('Author agent:') && initial.includes('Reviewer agent:'),
    }))
    await page.setViewportSize({ width: 390, height: 850 })
    await capture(name + '-mobile')
    await page.setViewportSize({ width: 1440, height: 1000 })
    await review.getByRole('button', { name: 'Result', exact: true }).click()
    assert.match(await review.innerText(), /Author agent:/)
    assert.match(await review.innerText(), /Reviewer agent:/)
    assert.equal(await page.getByRole('combobox', { name: 'Decision' }).inputValue(), '')
  }
  assert.deepEqual(errors, [])
})

test('inspect contrary evidence, uncovered criteria, unverified claims and planned requirements', async (t) => {
  const { page, origin, review, open, button, errors } = await setup(t)
  for (const [name, conflict, gap, observed] of [
    ['migration', 'C1', 'C2', 'Unknown option --page (exit 2)'],
    ['regression', 'C2', 'C1', 'True accepted as 1'],
  ]) {
    await open(name)
    const summary = review.getByRole('region', { name: 'Review by criterion' })
    const rows = summary.getByRole('list', { name: 'Evidence by criterion' }).getByRole('button')
    assert.equal(await rows.count(), 2)
    assert.match(await rows.first().innerText(), /Text differs/)
    assert.ok((await rows.first().innerText()).includes(observed))
    assert.equal(await rows.first().getAttribute('aria-current'), 'true')
    assert.match(await rows.last().innerText(), /No evidence attached/)
    assert.match(await summary.innerText(), /Author agent:.*Reviewer agent:/s)
    assert.match(await summary.innerText(), /Owner decision pending/)
    if (name === 'regression') {
      assert.match(await summary.innerText(), /HTTP 200.*does not verify/)
      await summary.getByRole('button', { name: 'Runtime', exact: true }).click()
      await review.getByText('read_ci_report · HTTP 200 · Allowed').waitFor()
    } else {
      await review.getByText(/Delivery contract ·/).click()
      await review.getByText(/Compare each example with Atlas v2 help/).waitFor()
    }
    await rows.last().click()
    await review.getByRole('heading', { name: 'Evidence for ' + gap }).waitFor()
    await review.getByText('No supporting material attached to this criterion.').waitFor()
    await button('Add evidence').click()
    assert.ok(await rows.first().isDisabled())
    await button('Cancel').click()
    await rows.first().focus()
    await page.keyboard.press('Enter')
    await review.getByRole('heading', { name: 'Evidence for ' + conflict }).waitFor()
    const source = review.getByRole('article').filter({ hasText: 'Owner replay on the proposed example' })
    assert.ok(await source.evaluate(el => document.activeElement === el))
    assert.ok((await source.innerText()).includes(observed))
    await summary.getByRole('button', { name: 'Agent claims' }).click()
    await review.getByText(name === 'migration' ? 'Proposed document' : 'Proposed tests · not run').waitFor()
    await button('Sources').click()
    await review.getByText('Original result and receipt').click()
    assert.match(await review.innerText(), /TASK_STATE_COMPLETED/)
    assert.equal(await page.getByRole('combobox', { name: 'Decision' }).inputValue(), '')
    const task = await (await page.request.get(origin + '/api/tasks/' + name)).json()
    assert.equal(task.status.evaluation, undefined)
  }
  await page.goto(origin + '/#/task/plan')
  await review.getByText('Worker identity is unspecified.').waitFor()
  await review.getByText(/Identify the trust boundary/).waitFor()
  assert.equal(await review.locator('.ev-priorities').count(), 0)
  assert.deepEqual(errors, [])
})

test('read only the linked passage for each criterion and keep the full result available', async (t) => {
  const { page, review, origin, capture, open, errors } = await setup(t)
  const url = origin + '/api/tasks/guide'
  const task = await (await page.request.get(url)).json()
  const first = 'Save a copy of the draft before fetching the latest revision.'
  const second = 'Compare the updated issue with your copy before resubmitting.'
  const long = 'Explain how to preserve every unsaved field when a newer revision arrives while the author is editing an issue, including the exact point at which to save a copy.'
  // The managed read model supplies the association. The order of document paragraphs is independent.
  task.status.run.document = {
    artifact: '# Recover a draft\n' + second + '\n\n' + first,
    summary: 'A recovery guide for conflicting edits.', reviewCriteria: [], limits: [],
  }
  task.status.run.checks = ['Confirmed inputs', 'Document format', 'Saved proposal'].map(label => ({ label, passed: true }))
  const base = task.deliveryReview.criteria[0]
  task.deliveryReview.criteria = [
    { ...base, id: 'C1', text: long, passage: { source: 'agent', text: first } },
    { ...base, id: 'C2', text: 'Explain when to compare the two versions.', passage: { source: 'agent', text: second } },
    { ...base, id: 'C3', text: 'Describe the fallback if the issue is deleted.' },
  ]
  await page.route(url, route => route.fulfill({ json: task }))
  await open('guide')
  const criteria = review.getByRole('list', { name: 'Evidence by criterion' })
  const passage = review.getByRole('article', { name: /^Passage for/ })
  const selection = review.getByRole('group', { name: 'Selected criterion' })
  await selection.getByText('Delivered text', { exact: true }).waitFor()
  await passage.getByText(first).waitFor()
  await passage.getByRole('heading', { name: 'Exact passage suggested by the agent' }).waitFor()
  assert.doesNotMatch(await passage.innerText(), /Compare the updated issue/)
  await capture('passage')
  await page.setViewportSize({ width: 320, height: 800 })
  const sentence = criteria.getByText('C1 · ' + long, { exact: true })
  assert.ok(await sentence.evaluate(el => {
    const button = el.closest('button')
    return el.getClientRects().length > 1 && button.scrollHeight <= button.clientHeight &&
      button.scrollWidth <= button.clientWidth && el.getBoundingClientRect().bottom <= button.getBoundingClientRect().bottom
  }))
  await criteria.getByRole('button', { name: /C2 · Explain when/ }).press('Enter')
  await passage.getByText(second).waitFor()
  assert.equal(await passage.getByText(first).count(), 0)
  assert.equal(await review.getByRole('button', { name: 'Passage · C2' }).getAttribute('aria-pressed'), 'true')
  await capture('passage-mobile')
  await review.getByRole('button', { name: 'Read full result' }).click()
  await review.getByRole('heading', { name: 'Recover a draft' }).waitFor()
  await review.getByText(first).waitFor()
  await criteria.getByRole('button', { name: /C3 · Describe the fallback/ }).click()
  await review.getByText('No unique passage for C3. Showing the full document.').waitFor()
  assert.equal(await review.getByRole('button', { name: /^Passage ·/ }).count(), 0)
  assert.equal(await passage.count(), 0)

  const section = '## C1 · Preserve local changes\n' + first
  task.status.run.document.artifact = section + '\n## Compare versions\n' + second
  task.deliveryReview.criteria[0].passage = { source: 'heading', text: section }
  delete task.deliveryReview.criteria[1].passage
  await page.setViewportSize({ width: 768, height: 960 })
  await page.emulateMedia({ colorScheme: 'dark' })
  await page.reload()
  await passage.getByRole('heading', { name: 'Section marked by the author' }).waitFor()
  await passage.getByText(first).waitFor()
  assert.equal(await passage.getByText(second).count(), 0)
  await capture('section-dark')

  task.deliveryReview.digest = null
  task.deliveryReview.unavailable = true
  await page.reload()
  await review.getByRole('alert').filter({ hasText: /Some evidence is unavailable/ }).waitFor()
  assert.equal(await review.getByRole('button', { name: /^Passage ·|Read passage/ }).count(), 0)
  assert.deepEqual(errors, [])
})

test('show a late discrepancy in a long report before opening the source', async (t) => {
  const { page, review, origin, capture, errors } = await setup(t)
  const url = origin + '/api/tasks/draft'
  const prefix = 'Check project 🧭 before saving the draft. '.repeat(8)
  for (const [criterion, expected, observed] of [
    ['C1', prefix + 'Status 409 retained', prefix + 'Status 201 retained'],
    ['C2', 'No action', 'No action <script>'],
    ['C3', 'No changes', 'No changes'],
  ]) {
    const current = await (await page.request.get(url)).json()
    const response = await page.request.post(url + '/evidence', {
      headers: { Origin: origin, 'X-HybridTeam-Workspace': '1' },
      data: {
        uid: current.metadata.uid, revision: current.metadata.resourceVersion,
        digest: current.deliveryReview.digest, criterion, title: 'Source comparison ' + criterion,
        note: 'Synthetic text. No command executed.', content: { kind: 'test', expected, observed },
      },
    })
    assert.equal(response.status(), 200)
  }
  await page.reload()
  const rows = review.locator('.ev-priorities button')
  await rows.first().getByText('Text differs').waitFor()
  await capture('long-comparison')
  await page.setViewportSize({ width: 390, height: 844 })
  await capture('long-comparison-mobile')
  assert.match(await rows.first().innerText(), /Status 409 retained.*Status 201 retained/s)
  assert.equal(await rows.first().locator('mark').count(), 2)
  assert.match(await rows.first().innerText(), /Owner report/)
  assert.equal(await rows.nth(1).locator('mark').textContent(), ' <script>')
  assert.equal(await rows.nth(1).locator('script').count(), 0)
  assert.equal(await rows.last().locator('mark').count(), 0)
  assert.doesNotMatch(await rows.first().innerText(), /�/)
  await rows.first().click()
  assert.ok((await review.getByRole('article').first().innerText()).includes(prefix + 'Status 409 retained'))
  assert.deepEqual(errors, [])
})

test('inspect a delivery, attach two captures, change criterion and request rework', async (t) => {
  const { browser, page, errors, origin, button, text, review, capture, open } = await setup(t)
  await review.getByText('Review guide').click()
  await text('Interface').waitFor()
  await review.getByText('Review guide').click()
  assert.equal(await page.getByRole('combobox', { name: 'Decision' }).inputValue(), '')
  assert.ok(await button('Save evaluation').isDisabled())
  await button(/^Criterion attachments/).click()
  await button('Add evidence').click()
  assert.equal(await page.getByLabel('Evidence type').inputValue(), 'screenshots')
  await page.getByLabel('Title', { exact: true }).fill('Review a changed issue before submitting')
  const example = await browser.newPage({ viewport: { width: 480, height: 150 } })
  for (const [i, side] of ['Before', 'After'].entries()) {
    await example.setContent('<main><h2>Synthetic import</h2>' + (i ? 'Review the current issue.' : 'Task created.') + '</main>')
    const file = process.env.HT_REVIEW_INPUT
      ? path.join(process.env.HT_REVIEW_INPUT, side.toLowerCase() + '.png')
      : { name: side + '.png', mimeType: 'image/png', buffer: await example.screenshot() }
    await page.getByLabel(side + ' image').setInputFiles(file)
  }
  await example.close()
  await page.getByLabel('Source and conditions').fill('Synthetic ENG-7 · Local Studio rehearsal')
  await button('Attach evidence').click()
  await text('Review a changed issue before submitting').waitFor()
  await page.reload()
  await page.waitForFunction(() => document.querySelectorAll('.ev-shot img').length === 2 &&
    Array.from(document.querySelectorAll('.ev-shot img')).every(img => img.naturalWidth))
  await capture('comparison')
  await button(/Enlarge after/).focus()
  await page.keyboard.press('Enter')
  await page.getByRole('dialog').waitFor()
  await button('Actual size').click()
  await page.keyboard.press('Escape')
  assert.ok(await button(/Enlarge after/).evaluate(el => document.activeElement === el))
  await page.setViewportSize({ width: 390, height: 850 })
  await capture('mobile')
  const criteria = review.getByRole('list', { name: 'Evidence by criterion' })
  const selected = review.getByRole('group', { name: 'Selected criterion' })
  const images = criteria.getByRole('button', { name: /C1 · Compare UI screenshots before and after the change/ })
  const latency = criteria.getByRole('button', { name: /C3 · Measure p95 latency for a changed issue/ })
  await selected.getByText('Before and after images', { exact: true }).waitFor()
  await latency.click()
  assert.equal(await latency.getAttribute('aria-current'), 'true')
  await selected.getByText('Comparable measurements', { exact: true }).waitFor()
  assert.equal(await review.locator('.ev-shot').count(), 0)
  assert.equal(await button(/^Criterion attachments 0$/).getAttribute('aria-pressed'), 'true')
  await button('Add evidence').click()
  assert.equal(await page.getByLabel('Evidence type').inputValue(), 'measurement')
  assert.ok(await button('Owner evaluation').isDisabled())
  await button('Cancel').click()
  await button('Change criterion').click()
  assert.ok(await latency.evaluate(el => el === document.activeElement))
  await images.click()
  assert.equal(await button(/^Criterion attachments 1$/).getAttribute('aria-pressed'), 'true')
  assert.equal(await review.locator('.ev-shot').count(), 2)
  await criteria.getByRole('button', { name: /C2 · Show the regression check for retaining edits after a pause/ }).click()
  await selected.getByText('Test results', { exact: true }).waitFor()
  await review.getByRole('heading', { name: 'Evidence for C2' }).waitFor()
  await text('No supporting material attached to this criterion.').waitFor()
  await button('Add evidence').click()
  assert.equal(await page.getByLabel('Evidence type').inputValue(), 'test')
  await page.getByLabel('Title', { exact: true }).fill('Pause check')
  await page.getByLabel('Expected result').fill('Retain the draft')
  await page.getByLabel('Observed result').fill('<strong>Draft retained</strong>')
  await page.getByLabel('Source and conditions').fill('Synthetic manual report')
  await button('Attach evidence').click()
  const report = review.getByRole('article', { name: 'Pause check' })
  await report.getByText('<strong>Draft retained</strong>', { exact: true }).waitFor()
  assert.equal(await report.locator('.preserve strong').count(), 0)
  assert.deepEqual(await review.locator('.ev-comparison mark').allTextContents(),
    ['Retain the draft', '<strong>Draft retained</strong>'])
  assert.equal(await page.locator('.ev-shot').count(), 0)
  await button('Owner evaluation').click()
  await page.getByRole('combobox', { name: 'Decision' }).selectOption('needs-work')
  await page.getByLabel('Assessment', { exact: true }).fill('Synthetic review. Explain the retry more clearly.')
  await button('Save evaluation').click()
  await text('needs-work').waitFor()
  await page.reload()
  await text('needs-work').waitFor()
  assert.equal(await button('Add evidence').count(), 0)
  const response = await page.request.get(origin + '/api/tasks/draft')
  const task = await response.json()
  assert.equal(task.deliveryReview.items.length, 2)
  assert.equal(task.deliveryReview.digest, task.deliveryReview.reviewedDigest)
  assert.equal(task.status.evaluation.verdict, 'needs-work')
  await page.setViewportSize({ width: 1280, height: 900 })
  await open('design')
  await text('Proposed tests · not run').waitFor()
  await selected.getByText('Flow diagram', { exact: true }).waitFor()
  await selected.getByText('Test results', { exact: true }).waitFor()
  await page.locator('.ev-flow li').filter({hasText: 'Compare revisions'}).waitFor()
  assert.doesNotMatch(await review.innerText(), /```flow/)
  await capture('design')
  await open('guide')
  await text('Supplied materials').waitFor()
  await page.getByRole('heading', { name: 'Recover a draft' }).waitFor()
  assert.equal(await review.locator('ul li').count(), 3)
  await capture('guide')
  assert.equal(await button('Owner evaluation').count(), 0)
  await button(/^Criterion attachments/).click()
  assert.equal(await button('Add evidence').count(), 0)
  await open('change')
  await review.locator('.ev-diff .added').first().waitFor()
  assert.equal(await review.locator('.ev-diff .removed').count(), 1)
  await capture('change')
  // A second tab attaches an item in the interval between choosing and saving a verdict.
  const action = origin + '/api/tasks/change/actions'
  await page.route(action, async route => {
    const taskUrl = origin + '/api/tasks/change'
    const current = await (await page.request.get(taskUrl)).json()
    const result = await page.request.post(taskUrl + '/evidence', {
      headers: { Origin: origin, 'X-HybridTeam-Workspace': '1' },
      data: {
        uid: current.metadata.uid, revision: current.metadata.resourceVersion,
        digest: current.deliveryReview.digest, criterion: 'C1',
        title: 'New evidence', note: 'Synthetic concurrent update.',
        content: {kind: 'test', expected: 'HTTP 409', observed: 'HTTP 201'},
      },
    })
    assert.equal(result.status(), 200)
    await route.continue()
  }, { times: 1 })
  await page.getByRole('combobox', { name: 'Decision' }).selectOption('needs-work')
  await page.getByLabel('Assessment', { exact: true }).fill('Check the missing case.')
  const responsePending = page.waitForResponse(action)
  await button('Save evaluation').click()
  assert.equal((await responsePending).status(), 409)
  await page.getByText(/The evidence changed/).waitFor()
  assert.equal(await page.getByRole('combobox', { name: 'Decision' }).inputValue(), '')
  assert.equal(await page.getByLabel('Assessment', { exact: true }).inputValue(), 'Check the missing case.')
  assert.ok(await button('Save evaluation').isDisabled())
  const changed = await (await page.request.get(origin + '/api/tasks/change')).json()
  assert.equal(changed.status.evaluation, undefined)
  assert.equal(changed.deliveryReview.items.length, 1)
  await page.goto(origin + '/#/task/plan')
  await page.getByRole('heading', { name: 'Evidence to look for' }).waitFor()
  await text('Infrastructure').waitFor()
  assert.equal(await button('Owner evaluation').count(), 0)
  await capture('planned')
  await open('ci')
  await review.getByText(/Failed check · Check name/).waitFor()
  await button(/Run checks/).click()
  await text('PATCH dry-run · HTTP 403 · Denied').waitFor()
  await capture('ci')
  await open('speed')
  await button(/^Criterion attachments/).click()
  await button('Add evidence').click()
  await page.getByLabel('Title', { exact: true }).fill('Latency at p95')
  await page.getByLabel('Before', { exact: true }).fill('100')
  await page.getByLabel('After', { exact: true }).fill('0')
  await page.getByLabel('Unit', { exact: true }).fill('ms')
  await page.getByLabel('Source and conditions').fill('Synthetic measurements')
  await button('Attach evidence').click()
  await text('Change · -100 ms').waitFor()
  await capture('speed')
  assert.deepEqual(errors, [])
})

test('inspect inputs, run a local feature check and review the imported result', async (t) => {
  const { page, errors, origin, button, review, capture, open } = await setup(t)
  await review.getByRole('heading', { name: 'Proposed verification plan' }).waitFor()
  await capture('suggestions')
  await button(/^Inputs/).click()
  await review.getByRole('heading', { name: 'Inputs and provenance' }).waitFor()
  assert.equal(await review.getByText('Sent to executor', { exact: true }).count(), 3)
  const brief = review.locator('.input-row').filter({ hasText: 'Confirmed brief' })
  await brief.locator('summary').click()
  assert.match(await brief.locator('dl').innerText(), /Compare UI screenshots/)
  await capture('inputs')
  await review.getByRole('link', { name: 'Open generate-evidence' }).click()
  await page.getByRole('heading', { name: 'Skill instructions' }).waitFor()
  await open('draft')
  const report = (await (await page.request.get(origin + '/api/tasks/draft')).json()).deliveryReview
  const tmp = fs.mkdtempSync(path.join(require('node:os').tmpdir(), 'ht-test-'))
  t.after(() => fs.rmSync(tmp, { recursive: true, force: true }))
  const runner = spawn(process.execPath, [path.join(__dirname, 'evidence-lab.cjs'),
    'feature', report.labTarget, 'C1', 'source-changed'], {
    env: { ...process.env, TMPDIR: tmp }, stdio: ['ignore', 'pipe', 'inherit'],
  })
  let output = ''
  runner.stdout.on('data', data => { output += data })
  assert.equal((await once(runner, 'close'))[0], 0)
  const record = JSON.parse(output)
  assert.equal(record.httpStatus, 409)
  assert.equal(record.draftPreserved, true)
  assert.equal(record.submissions, 0)
  assert.equal(fs.readdirSync(tmp).some(name => name.startsWith('ht-capture-')), false)
  const result = JSON.parse(fs.readFileSync(record.file))
  const uploads = []
  page.on('request', req => {
    if (req.url().endsWith('/evidence') && req.method() === 'POST') uploads.push(req.url())
  })
  await button(/^Criterion attachments/).click()
  await button('Add evidence').click()
  await page.getByLabel('Evidence type').selectOption('lab')
  await page.getByLabel('Title', { exact: true }).fill('Issue changed during editing')
  await page.getByLabel('Source and conditions').fill('Automatic Studio replay, synthetic tracker.')
  const file = page.getByLabel('Lab result JSON')
  await file.setInputFiles({ name: 'other.json', mimeType: 'application/json',
    buffer: Buffer.from(JSON.stringify({ ...result, criterion: 'C2' })) })
  await button('Attach evidence').click()
  await review.getByRole('alert').waitFor()
  assert.equal(uploads.length, 0)
  await file.setInputFiles(record.file)
  await button('Attach evidence').click()
  await review.getByText('Feature environment', { exact: true }).waitFor()
  await page.reload()
  await page.waitForFunction(() => document.querySelectorAll('.ev-shot img').length === 2 &&
    Array.from(document.querySelectorAll('.ev-shot img')).every(img => img.naturalWidth))
  await capture('lab')
  await review.locator('.ev-priorities').getByText('Owner import', { exact: true }).waitFor()
  await review.getByText('Lab environment and inputs', { exact: true }).click()
  await review.getByText(result.build, { exact: true }).waitFor()
  await page.setViewportSize({ width: 390, height: 840 })
  await capture('lab-mobile')
  const endpoint = origin + '/api/tasks/draft'
  const task = await (await page.request.get(endpoint)).json()
  const saved = task.deliveryReview
  assert.equal(saved.labTarget, report.labTarget)
  assert.notEqual(saved.digest, report.digest)
  assert.equal(saved.items.length, 1)
  assert.equal(saved.items[0].content.after.sha256, result.afterSHA256)
  assert.equal(uploads.length, 1)
  assert.equal(await review.getByText('Tested Studio commit').count(), 0)

  // Simulate the runner read model in the browser only, without changing the owner import.
  const revision = 'a'.repeat(40)
  saved.items[0].runner = {
    revision, executionId: task.status.executionId, namespace: 'lab', job: 'demo',
    jobUID: 'job-id', podUID: 'pod-id', image: 'synthetic', imageID: 'test-image-id', cleanup: 'Deleted',
  }
  await page.route(endpoint, route => route.fulfill({ json: task }))
  await page.reload()
  await review.locator('.ev-priorities').getByText('Evidence Runner', { exact: true }).waitFor()
  await review.getByText('Lab environment and inputs', { exact: true }).click()
  await review.getByText('Tested Studio commit', { exact: true }).waitFor()
  await review.getByText(revision, { exact: true }).waitFor()
  assert.deepEqual(errors, [])
})

test('browse every pair across criteria, return focus and follow only a recorded PR', async (t) => {
  const { page, browser, origin, button, review, errors } = await setup(t)
  const example = await browser.newPage({ viewport: { width: 960, height: 600 } })
  const png = async word => {
    await example.setContent('<h1>' + word + '</h1>')
    return (await example.screenshot()).toString('base64')
  }
  const url = origin + '/api/tasks/draft'
  for (const [title, criterion] of [['Draft changed', 'C1'], ['Source paused', 'C2']]) {
    const task = await (await page.request.get(url)).json()
    const response = await page.request.post(url + '/evidence', {
      headers: { Origin: origin, 'X-HybridTeam-Workspace': '1' },
      data: { title, criterion, uid: task.metadata.uid, revision: task.metadata.resourceVersion,
        digest: task.deliveryReview.digest, note: 'Synthetic example.',
        content: { kind: 'screenshots', before: await png(title + ' before'), after: await png(title + ' after') } },
    })
    assert.equal(response.status(), 200)
  }
  await example.close()
  await page.reload()
  const opener = button(/Enlarge before capture of Draft changed/)
  await opener.click()
  const dialog = page.getByRole('dialog')
  const frame = async (count, title, side) => {
    await dialog.getByText(new RegExp(count + ' of 4')).waitFor()
    await dialog.getByRole('img', { name: title + ' · ' + side, exact: true }).waitFor()
    await dialog.locator('img').evaluate(img => img.decode())
    assert.equal(await dialog.getByRole('button', { name: side[0].toUpperCase() + side.slice(1), exact: true }).getAttribute('aria-pressed'), 'true')
    assert.ok(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1))
  }
  await frame(1, 'Draft changed', 'before')
  await dialog.getByRole('button', {name: 'After', exact: true}).click()
  await frame(2, 'Draft changed', 'after')
  await button('Next image').click()
  await frame(3, 'Source paused', 'before')
  await page.keyboard.press('ArrowRight')
  await frame(4, 'Source paused', 'after')
  await page.keyboard.press('ArrowRight')
  await frame(1, 'Draft changed', 'before')
  await page.keyboard.press('ArrowLeft')
  await frame(4, 'Source paused', 'after')
  await page.keyboard.press('Home')
  await frame(1, 'Draft changed', 'before')
  await page.setViewportSize({ width: 320, height: 700 })
  await button('Actual size').click()
  await button('Previous image').click()
  await frame(4, 'Source paused', 'after')
  await button('Fit image').click()
  await dialog.locator('img').evaluate(el => {
    for (const [type, x] of [['touchstart', 245], ['touchend', 100]]) {
      const point = new Touch({identifier: 0, target: el, clientX: x, clientY: 200})
      el.dispatchEvent(new TouchEvent(type, {bubbles: true, touches: type === 'touchend' ? [] : [point], changedTouches: [point]}))
    }
  })
  await frame(1, 'Draft changed', 'before')
  await page.keyboard.press('Escape')
  assert.ok(await opener.evaluate(el => document.activeElement === el))
  await button('Add evidence').click()
  await page.getByLabel('Evidence type').selectOption('pull-request')
  await page.getByLabel('Title', { exact: true }).fill('Review diff')
  await page.getByLabel('Pull request URL').fill('https://github.com/example/project/pull/123')
  await page.getByLabel('Source and conditions').fill('Synthetic PR, no external request.')
  await button('Attach evidence').click()
  const link = review.getByRole('link', { name: /example\/project\/pull\/123/ })
  await link.waitFor()
  assert.equal(await link.getAttribute('href'), 'https://github.com/example/project/pull/123')
  assert.equal(await link.getAttribute('rel'), 'noopener noreferrer')
  assert.deepEqual(errors, [])
})

test('validate and display typed owner links without fetching the destination', async (t) => {
  const { page, origin, button, review, errors, capture } = await setup(t)
  const endpoint = origin + '/api/tasks/draft'
  const uploads = []
  page.on('request', req => {
    if (req.url() === endpoint + '/evidence' && req.method() === 'POST') uploads.push(req.url())
  })
  await page.setViewportSize({ width: 390, height: 850 })
  await button(/^Criterion attachments/).click()
  const links = [
    ['github-actions-run', 'GitHub Actions run', 'https://github.com/example/project/actions/runs/12345678901'],
    ['github-issue', 'GitHub issue', 'https://github.com/example/project/issues/72'],
    ['gitlab-merge-request', 'GitLab merge request', 'https://gitlab.com/group/subgroup/project/-/merge_requests/73'],
    ['gitlab-pipeline', 'GitLab pipeline', 'https://gitlab.com/group/project/-/pipelines/74'],
  ]
  for (const [i, [kind, label, url]] of links.entries()) {
    await button('Add evidence').click()
    await page.getByLabel('Evidence type').selectOption(kind)
    await page.getByLabel('Title', { exact: true }).fill('Review ' + label)
    await page.getByLabel('Source and conditions').fill('Synthetic URL. No external request.')
    const input = review.getByRole('textbox', { name: label + ' URL', exact: true })
    await input.fill(i ? url + '?token=example' : links[1][2])
    await page.keyboard.press('Enter')
    const alert = review.getByRole('alert')
    await alert.waitFor()
    assert.ok((await alert.innerText()).includes(label))
    assert.equal(await input.getAttribute('aria-invalid'), 'true')
    assert.ok((await input.getAttribute('aria-describedby')).split(' ').includes(await alert.getAttribute('id')))
    assert.ok(await input.evaluate(el => document.activeElement === el))
    assert.equal(uploads.length, i)
    if (!i) await capture('link-error-mobile')
    await input.fill(url)
    assert.equal(await input.getAttribute('aria-invalid'), 'false')
    assert.equal(await alert.count(), 0)
    await button('Attach evidence').click()
    const card = review.locator('.ev-card').filter({ hasText: 'Review ' + label })
    await card.getByText('Owner link · unverified', { exact: true }).waitFor()
    const link = card.getByRole('link', { name: new RegExp(label) })
    assert.equal(await link.getAttribute('href'), url)
    assert.equal(await link.getAttribute('target'), '_blank')
    assert.equal(await link.getAttribute('rel'), 'noopener noreferrer')
    assert.equal(await link.getAttribute('referrerpolicy'), 'no-referrer')
  }
  await page.reload()
  await review.getByText('Review GitLab pipeline', { exact: true }).waitFor()
  await review.locator('.ev-priorities').getByText('Unverified links').waitFor()
  await capture('links-mobile')
  assert.equal(uploads.length, links.length)
  const task = await (await page.request.get(endpoint)).json()
  assert.deepEqual(task.deliveryReview.items.map(item => item.content), links.map(([kind, , url]) => ({ kind, url })))

  // Even a malformed response must never turn an arbitrary string into an href.
  task.deliveryReview.items[0].content.url = 'https://other.invalid/unknown'
  await page.route(endpoint, route => route.fulfill({ json: task }))
  await page.reload()
  await review.getByText('The saved URL does not match the selected evidence type.').waitFor()
  assert.equal(await review.getByRole('link').count(), links.length - 1)
  assert.deepEqual(errors, [])
})
