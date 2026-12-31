/* Exercise the built Studio against synthetic project responses. */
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

const queuedAt = '2026-12-15T11:35:00Z'
const project = 'example/Project'
const baseCommit = 'a'.repeat(40)
const planDigest = 'f'.repeat(64)
const brief = { outcome:'Count zeros', context:'Read counts.py', constraints:'Keep existing totals.',
  acceptance:'Include zero in the report.' }
const proposal = { digest:'d'.repeat(64), files:['workspace/hybridteam_workspace/counts.py'], brief,
  coverage:{ C1:'C1' }, summary:'Compare counts.', test:'def test_c1_count(): pass' }

async function queuedProject(t, { locale='en-US', width=1180, document=false, conflict=false }={}) {
  const browser = await chromium.launch({ executablePath:process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({ locale, timezoneId:'UTC', offline:true, serviceWorkers:'block', reducedMotion:'reduce',
    viewport:{ width, height:860 } })
  page.setDefaultTimeout(6000)
  const errors = [], posts = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  page.on('pageerror', e => errors.push(e.message))
  const owner = { ...session, codexPilot:true, projectWork:true, projectWorkers:2,
    codexScope:{ kind:'project', project, key:'main' }, codexDelivery:true, codexRunEnabled:true, documentTasks:true }
  const plan = { ready:true, fingerprint:planDigest, components:[{ category:'Model', version:'sample-model' }],
    kubernetes:{ target:'sample', namespace:'sandbox', image:'sample-image', deadlineSeconds:600, checkDeadlineSeconds:60,
      destinationSha256:'b'.repeat(64), workerSha256:'c'.repeat(64) },
    ...(document ? { agent:'codex-document-author' } : { agent:'codex-patch-author', baseCommit, projectCheck:proposal.digest,
      deliveryProtocol:'studio-delivery-v1', origin:{ kind:'project', key:baseCommit, project },
      sourceFiles:proposal.files.map(path => ({ path, sha256:'e'.repeat(64) })),
      check:{ module:'test_project_counts', sha256:'9'.repeat(64), coverage:proposal.coverage } }) }
  const item = { metadata:{ name:'counts', uid:'task-id', resourceVersion:'4', generation:1, creationTimestamp:'2026-12-15T11:30:00Z' },
    spec:{ request:'Count every zero', requestedBy:session.owner, brief, ...(document ? {} : { projectCheck:proposal.digest }) },
    status:{ observedGeneration:1, classification:document ? 'document' : 'engineering', plan,
      phase:'Queued', executionId:'first', queuedAt } }
  function transition(phase, fields) {
    item.metadata.resourceVersion = String(Number(item.metadata.resourceVersion) + 1)
    item.status = { ...item.status, phase, ...fields }
  }
  const admit = () => transition('Running', { startedAt:'2026-12-15T11:36:04Z' })
  function withdraw(reason) {
    const { executionId, queuedAt } = item.status
    transition('Planned', { queueWithdrawal:{ reason, executionId, queuedAt, at:'2026-12-15T11:35:06Z' } })
    delete item.status.executionId
    delete item.status.queuedAt
  }
  await page.context().route('**/*', route => {
    const req = route.request(), url = new URL(req.url()), key = url.pathname
    if (url.origin === origin && req.method() === 'GET') {
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path:path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json:owner })
      if (key === '/api/catalog') return route.fulfill({ json:[] })
      if (key === '/api/tasks') return route.fulfill({ json:[task('counts', item.status.phase, item.spec.request, { planReady:true })] })
      if (key === '/api/tasks/counts') return route.fulfill({ json:item })
      if (key === '/api/tasks/counts/scope' && !document && item.status.phase === 'Planned')
        return route.fulfill({ json:{ project, baseCommit, state:'ready', proposal,
          files:proposal.files.map(path => ({ path, selected:true })) } })
    }
    if (url.origin === origin && req.method() === 'POST' && req.headers()['x-hybridteam-workspace'] === '1') {
      posts.push({ key, body:req.postDataJSON() })
      if (key === '/api/tasks/counts/cancel-queue' && item.status.phase === 'Queued') {
        if (conflict) {
          admit()
          return route.fulfill({ status:409, json:{ detail:'The task has already left the queue.' } })
        }
        withdraw('owner')
        return route.fulfill({ json:item })
      }
      if (key === '/api/tasks/counts/actions' && item.status.phase === 'Planned') {
        transition('Queued', { executionId:'second', queuedAt })
        return route.fulfill({ json:item })
      }
    }
    errors.push(req.method() + ' ' + key)
    return route.abort()
  })
  return { page, posts, item, owner, admit, withdraw }
}

const cancelRequest = { key:'/api/tasks/counts/cancel-queue', body:{ uid:'task-id', revision:'4', executionId:'first' } }
test('queued project code can be withdrawn, authorized again and followed into execution', async t => {
  const { page, posts, admit } = await queuedProject(t, { locale:'pt-BR', width:390 })
  await page.goto(origin + '/#/studio')
  const row = page.locator('.task-row')
  await row.getByText('Na fila', { exact:true }).waitFor()
  assert.equal(await row.locator('.next-action').count(), 0)
  await row.click()
  const queued = page.locator('#codex-queued')
  await queued.waitFor()
  assert.match(await queued.innerText(), /Aguardando uma vaga.*ainda não enviou dados ao modelo/)
  assert.match(await queued.innerText(), /Limite de execuções simultâneas · 2/)
  assert.equal(await queued.locator('time').getAttribute('datetime'), queuedAt)
  const remove = page.getByRole('button', { name:'Retirar da fila' })
  assert.ok(await remove.evaluate(el => el.offsetHeight >= 44))
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  if (process.env.HT_QUEUE_SCREENSHOTS)
    await page.screenshot({ path:path.join(process.env.HT_QUEUE_SCREENSHOTS,'project-queue-pt.png') })
  assert.equal(await page.locator('#codex-running, #codex-scope').count(), 0)
  await remove.press('Enter')
  await page.locator('#codex-withdrawn:focus').waitFor()
  assert.match(await page.locator('#codex-withdrawn').innerText(), /plano foi mantido/)
  assert.deepEqual(posts, [cancelRequest])
  await page.getByRole('button', { name:'Executar no Kubernetes' }).click()
  await page.locator('#codex-queued:focus').waitFor()
  assert.equal(await page.locator('#codex-withdrawn').count(), 0)
  await page.setViewportSize({ width:1366, height:900 })
  await page.goto(origin + '/#/task/counts?view=history&step=run')
  await page.locator('.trace-run').getByText('Na fila').waitFor()
  assert.match(await page.locator('.trace-detail').innerText(), /ainda não enviou dados ao modelo/)
  admit()
  await page.locator('#codex-running').waitFor()
  await page.locator('.trace-detail').getByText('Tempo na fila').waitFor()
  assert.match(await page.locator('.trace-detail').innerText(), /1 min 4 s/)
  assert.equal(await remove.count(), 0)
  assert.deepEqual(posts, [cancelRequest, { key:'/api/tasks/counts/actions',
    body:{ action:'run', uid:'task-id', revision:'5', planDigest } }])
})

test('queued project document refreshes a lost withdrawal race without retrying', async t => {
  const { page, posts } = await queuedProject(t, { document:true, conflict:true })
  await page.goto(origin + '/#/task/counts')
  const queued = page.locator('#codex-queued')
  await queued.waitFor()
  assert.match(await queued.innerText(), /Waiting for an execution slot.*has not sent anything to the model yet/)
  const remove = page.getByRole('button', { name:'Remove from queue' })
  await remove.click()
  await page.locator('#task-error:focus').waitFor()
  assert.match(await page.locator('#task-error').innerText(), /Execution has already started/)
  assert.match(await page.locator('#codex-running').innerText(), /Kubernetes/)
  assert.equal(await remove.count(), 0)
  assert.equal(await page.locator('#codex-scope').count(), 0)
  assert.deepEqual(posts, [cancelRequest])
})

test('queued project withdrawal needs the owner, edit rights, a current task and a reservation', async t => {
  const { page, owner, item, posts } = await queuedProject(t)
  await page.goto(origin + '/#/task/counts')
  await page.locator('#codex-queued').waitFor()
  for (const [person, canEdit, executionId, generation] of [
    ['peer', true, 'first', 1], [session.owner, false, 'first', 1],
    [session.owner, true, undefined, 1], [session.owner, true, 'first', 2],
  ]) {
    Object.assign(owner, { owner:person, editTasks:canEdit })
    item.status.executionId = executionId
    item.metadata.generation = generation
    await page.reload()
    await page.locator(generation === 1 ? '#codex-queued' : '.status[data-state="Processing"]').waitFor()
    assert.equal(await page.getByRole('button', { name:'Remove from queue' }).count(), 0)
  }
  assert.deepEqual(posts, [])
})

test('queued project withdrawals after a restart or authorization change require fresh confirmation', async t => {
  const { page, posts, withdraw, item } = await queuedProject(t, { document:true })
  await page.goto(origin + '/#/task/counts')
  await page.locator('#codex-queued').waitFor()
  withdraw('restart')
  await page.locator('#codex-withdrawn').waitFor()
  assert.match(await page.locator('#codex-withdrawn').innerText(), /restart.*confirm the plan again/)
  item.status.queueWithdrawal.reason = 'authorization'
  await page.reload()
  await page.locator('#codex-withdrawn').waitFor()
  assert.match(await page.locator('#codex-withdrawn').innerText(), /authorization.*confirm the plan again/)
  assert.ok(await page.getByRole('button', { name:'Run on Kubernetes' }).isEnabled())
  assert.deepEqual(posts, [])
})

test('queued project activity refreshes the Studio list without clearing its filter', async t => {
  const { page, posts, admit } = await queuedProject(t)
  await page.clock.install()
  await page.goto(origin + '/#/studio')
  const row = page.locator('.task-row')
  await row.getByText('Queued', { exact:true }).waitFor()
  const search = page.getByLabel('Search tasks')
  await search.fill('zero')
  admit()
  await page.clock.fastForward(5100)
  await row.getByText('Running', { exact:true }).waitFor()
  assert.equal(await search.inputValue(), 'zero')
  assert.deepEqual(posts, [])
})
