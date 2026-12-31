/* Exercise a local Codex plan with synthetic responses. No request reaches a server or executor. */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const item = {
  id: 'a'.repeat(32), title: 'Report token use by verdict', body: 'Retain reported zero values.',
  connection_name: 'Example', project: 'example/HybridTeam', kind: 'commit', source_key: 'b'.repeat(40),
  sourceRevision: 'c'.repeat(64), sourceEnabled: true, refs: [],
}
const brief = { outcome: item.title, context: item.body, constraints: 'Use the standard library.',
  acceptance: 'Omit missing values and count every reported zero.' }
const requirements = { source: 'brief', preferredAgent: 'codex-patch-author', requiredSkills: ['revise-code'],
  materials: 'A single file at a fixed revision.' }
const plan = {
  ready: true, source: 'brief', agent: requirements.preferredAgent, fingerprint: 'd'.repeat(64),
  baseCommit: 'e'.repeat(40),
  sourceFiles: [{ path: 'workspace/hybridteam_workspace/metrics.py', sha256: 'f'.repeat(64) }],
  check: { module: 'test_verdict_tokens', sha256: '1'.repeat(64) },
  origin: { project: item.project, key: item.source_key, kind: item.kind, revision: item.sourceRevision,
    url: 'https://example.test/HybridTeam/commit/' + item.source_key },
  components: [
    { name: 'codex-model', category: 'Model', version: 'test-model', displayName: 'Test model',
      settings: { requestedModel: 'test-model', effort: 'high' } },
    { name: 'revise-code', category: 'Skill', version: '1.0', displayName: 'Revise code',
      settings: { instructions: 'Keep the public API.' } },
  ],
}
const catalog = [
  { name: requirements.preferredAgent, spec: { category: 'Agent', displayName: 'Patch author', version: '1.0',
    componentVersions: Object.fromEntries(plan.components.map(c => [c.name, c.version])) } },
  ...plan.components.map(c => ({ name: c.name, spec: c, registrationKind: c.category.toLowerCase() })),
]
const digest = '2'.repeat(64)
function detail(phase, revision) {
  const task = {
    metadata: { name: 'usage', uid: 'fixture', generation: 1, resourceVersion: String(revision),
      annotations: { 'hybridteam.local/source': item.id, 'hybridteam.local/source-revision': item.sourceRevision } },
    spec: { requestedBy: 'operator', request: item.title },
    status: { phase, observedGeneration: 1, suggestedRequirements: requirements,
      dialogue: [{ role: 'user', text: item.title }, { role: 'assistant', text: 'How should zero be handled?' }] },
  }
  if (phase === 'Clarifying') return task
  task.status.brief = brief
  if (phase === 'AwaitingConfirmation') return task
  Object.assign(task.spec, { brief, requirements })
  task.status.plan = structuredClone(plan)
  if (phase === 'Running') return task
  task.deliveryReview = { profiles: ['change'], proposals: [], items: [], inputs: [], limit: 10,
    criteria: [{ id: 'C1', text: brief.acceptance, topics: [] }] }
  if (phase === 'Planned') return task
  task.deliveryReview.digest = digest
  task.status.executionId = 'run-1'
  task.status.run = { executionId: 'run-1', result: 'An example patch', toolCalls: [], model: 'test-model',
    checks: [{ label: 'Candidate · test_verdict_tokens', passed: phase === 'Succeeded' }],
    codeChange: { baseCommit: plan.baseCommit, changedFiles: [plan.sourceFiles[0].path] } }
  return task
}

async function studio(t, initial, { review = false, capabilities = {} } = {}) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const issues = [], posts = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(issues, [])
  })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', viewport: { width: 1366, height: 860 } })
  page.setDefaultTimeout(6000)
  page.on('pageerror', error => issues.push(error.message))
  const session = { codexPilot: true, display: 'operator', owner: 'operator', readTasks: true, editTasks: true,
    author: true, namespace: 'engineering', projectName: 'HybridTeam · Local pilot', ...capabilities }
  if (review) Object.assign(session, { codexPilot: false, editTasks: false, author: false })
  const state = { signedIn: Boolean(initial), task: initial, conflict: false, session, items: [item],
    connections: { sites: [], connections: [], integrations: [] } }
  const index = fs.readFileSync(path.join(dist, 'index.html'), 'utf8')
    .replace('</head>', '<meta name="hybridteam-codex-' + (review ? 'review' : 'pilot') + '" content="local"></head>')
  await page.context().route('**/*', route => {
    const request = route.request(), url = new URL(request.url())
    const key = url.pathname + url.search
    if (url.origin === origin && request.method() === 'GET') {
      if (key === '/') return route.fulfill({ contentType: 'text/html', body: index })
      if (key.startsWith('/assets/')) return route.fulfill({ path: path.join(dist, key) })
      if (key === '/api/session' && !state.signedIn) return route.fulfill({ status: 401, json: {} })
      const reads = {
        '/api/session': session, '/api/catalog': catalog, '/api/tasks': [], '/api/tasks/usage': state.task,
        '/api/connections': state.connections, '/api/activity': state.items,
      }
      if (url.pathname === '/api/activity' && url.searchParams.has('item'))
        return route.fulfill({ json: state.items.filter(e => e.id === url.searchParams.get('item')) })
      if (reads[key]) return route.fulfill({ json: reads[key] })
    }
    if (url.origin === origin && request.method() === 'POST') {
      const body = request.postDataJSON()
      posts.push({ key, body })
      if (key === '/api/login') {
        state.signedIn = true
        return route.fulfill({ json: { owner: 'operator' } })
      }
      if (key === '/api/tasks') state.task = detail('Clarifying', 1)
      else if (key === '/api/tasks/usage/elicitation' && state.session.elicitor) {
        const elicitor = { ...state.session.elicitor, revision: body.revision, result: 'draft', usage: { inputTokens: 0 } }
        state.task = detail('AwaitingConfirmation', 2)
        Object.assign(state.task.status, { elicitor, elicitationTurns: [elicitor], acceptanceProposal: brief.acceptance })
      }
      else if (key !== '/api/tasks/usage/actions') issues.push(key)
      else if (body.action === 'reply') state.task = detail('AwaitingConfirmation', 2)
      else if (body.action === 'plan') state.task = detail('Planned', 3)
      else if (body.action === 'run' && state.conflict) {
        state.task = detail('Planned', 4)
        state.task.status.plan.fingerprint = '7'.repeat(64)
        return route.fulfill({ status: 409, json: { detail: 'The plan changed. Review the latest revision.' } })
      } else if (body.action === 'run' && state.task.status.plan.kubernetes) {
        state.task = { ...state.task, status:{...state.task.status, phase:'Running'} }
      } else if (body.action === 'run') state.task = detail('Running', 4)
      else if (body.action === 'evaluate') {
        state.task.status.evaluation = { by: 'operator', verdict: body.verdict, comment: body.comment }
        state.task.deliveryReview.reviewedDigest = body.evidenceDigest
      }
      else issues.push(key)
      return route.fulfill({ json: state.task })
    }
    issues.push(request.method() + ' ' + key)
    return route.abort()
  })
  await page.goto(origin + (initial ? '/#/task/usage' : '/#/studio'))
  return { page, posts, state, button: name => page.getByRole('button', { name, exact: true }) }
}

async function layout(page, width, name) {
  await page.setViewportSize({ width, height: 844 })
  await page.evaluate(() => document.fonts.ready)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name + ' ' + width)
  assert.doesNotMatch(await page.locator('body').innerText(), /Rancher|Substrate|Kubernetes/)
  if (process.env.HT_CODEX_PILOT_SHOTS)
    await page.screenshot({ path: path.join(process.env.HT_CODEX_PILOT_SHOTS, name + '-' + width + '.png'), fullPage: true })
}

async function checkContrast(button) {
  const colors = await button.evaluate(el => {
    const button = getComputedStyle(el)
    const panel = getComputedStyle(el.closest('section'))
    return [button.color, button.backgroundColor, button.outlineColor, panel.backgroundColor,
      getComputedStyle(document.getElementById('dispatch-effect')).color]
  })
  const [text, fill, focus, surface, description] = colors.map(color => {
    const [r, g, b] = color.match(/\d+/g).map(s => Number(s) / 255)
      .map(c => c <= .04045 ? c / 12.92 : ((c + .055) / 1.055) ** 2.4)
    return .2126 * r + .7152 * g + .0722 * b
  })
  const contrast = (a, b) => (Math.max(a, b) + .05) / (Math.min(a, b) + .05)
  assert.ok(contrast(text, fill) >= 4.5 && contrast(description, surface) >= 4.5)
  assert.ok(contrast(focus, surface) >= 3)
}

test('the operator reviews an import and a fingerprint before the single synthetic dispatch', async t => {
  const { page, posts, state, button } = await studio(t)
  state.session.codexRunEnabled = true
  state.session.codexScope = { kind: item.kind, key: item.source_key, project: item.project }
  state.items = [{ ...item, site: 'github', connection: 'source' }]
  state.connections.connections = [{ id: 'source', site: 'github', catalogRevision: { name: 'github-hybridteam' } }]
  await page.getByText(/local operator account/).waitFor()
  await page.getByLabel('Username').fill('operator')
  await page.getByLabel('Password').fill('test')
  await button('Sign in').press('Enter')
  const open = page.getByRole('link', { name: 'Open activity' })
  await open.waitFor()
  assert.equal(await page.locator('form.composer, a[href="#/automations"], a[href="#/permissions"]').count(), 0)
  assert.deepEqual(await page.locator('nav a').allTextContents(),
    ['Task studio', 'Catalog', 'Activity', 'Usage metrics', 'Connections'])
  await layout(page, 320, 'studio')
  await open.press('Enter')
  await page.getByRole('link', { name: 'Draft task' }).press('Enter')
  const editor = page.locator('#task-request')
  await editor.fill(item.title)
  await button('Start a task').click()
  await page.getByText('How should zero be handled?').waitFor()
  assert.equal(posts[1].body.source, item.id)
  assert.equal(posts[1].body.sourceRevision, item.sourceRevision)
  await page.getByLabel('Your reply').fill('Retain zero.')
  await button('Send reply').click()
  await page.locator('#task-brief:focus').waitFor()
  for (const name of ['Outcome', 'Context', 'Constraints', 'Acceptance criteria'])
    assert.equal(await page.getByLabel(name, { exact: true }).getAttribute('maxlength'), '1500')
  assert.equal(await page.getByLabel(/Supporting material|Executor profile|Delivery mode/).count(), 0)
  assert.equal(await page.getByText('Require specific skills').count(), 0)
  const criterion = page.getByLabel('Acceptance criteria', { exact: true })
  await criterion.fill('First criterion\nAnother one')
  assert.ok(await button('Confirm brief & plan').isDisabled())
  await criterion.fill(brief.acceptance)
  await layout(page, 390, 'brief')
  await button('Confirm brief & plan').press('Enter')
  await page.locator('#codex-scope:focus').waitFor()
  assert.deepEqual(posts[3].body, { action: 'plan', uid: 'fixture', revision: '2', brief, requirements })
  const scope = page.locator('#codex-scope'), dispatch = button('Run with Codex')
  await scope.getByText(plan.sourceFiles[0].path, { exact: true }).waitFor()
  await scope.getByText(plan.check.module, { exact: true }).waitFor()
  await page.keyboard.press('Tab')
  await scope.locator('summary:focus-visible').waitFor()
  await page.keyboard.press('Space')
  for (const value of [plan.fingerprint, plan.check.sha256, plan.sourceFiles[0].sha256, item.sourceRevision])
    await scope.getByText(value, { exact: true }).waitFor()
  await page.keyboard.press('Tab')
  assert.ok(await dispatch.evaluate(el => el.matches(':focus-visible') && getComputedStyle(el).outlineStyle !== 'none'))
  await checkContrast(dispatch)
  for (const width of [320, 390, 1024, 1440]) {
    await layout(page, width, 'plan')
    assert.ok(await dispatch.evaluate(el => el.offsetHeight >= 44))
  }
  await page.emulateMedia({ colorScheme: 'dark' })
  await layout(page, 390, 'plan-dark')
  await checkContrast(dispatch)
  const outcome = page.getByLabel('Outcome', { exact: true })
  await outcome.fill('Edit after planning')
  assert.ok(await dispatch.isDisabled())
  await outcome.fill(brief.outcome)
  assert.equal(posts.length, 4)
  await dispatch.press('Enter')
  await page.getByText('The local operator is running the Codex plan.').waitFor()
  assert.deepEqual(posts[4].body, { action: 'run', uid: 'fixture', revision: '3', planDigest: plan.fingerprint })
  assert.equal(await dispatch.count(), 0)
  state.task = detail('Succeeded', 5)
  await button('Review delivery').waitFor({ timeout: 10000 })
  await page.getByText('Proposed change', { exact: true }).waitFor()
  assert.equal(await button('Add evidence').count(), 1)
  assert.equal(await page.getByText(/Learning proposal/).count(), 0)
  await layout(page, 320, 'delivery')
  await button('Review delivery').click()
  await page.locator('dialog[open] :focus').waitFor()
  await layout(page, 320, 'decision')
  assert.equal(await page.locator('.decision-choices [aria-pressed=true]').count(), 0)
  assert.ok(await button('Save evaluation').isDisabled())
  assert.equal(posts.length, 5)
  await button('Request changes').click()
  await page.getByLabel('Assessment').fill('Review the zero case.')
  await button('Save evaluation').click()
  await page.getByText('Review the zero case.', { exact: true }).waitFor()
  assert.equal(await button('Add evidence').count(), 0)
  assert.deepEqual(posts[5].body, { action: 'evaluate', uid: 'fixture', revision: '5', verdict: 'needs-work',
    comment: 'Review the zero case.', evidenceDigest: digest })
  await page.goto(origin + '/#/studio')
  await page.getByText(/No Codex run is available/).waitFor()
  assert.equal(posts.length, 6)
})

test('a stale plan is refreshed without a second dispatch and incomplete receipts cannot be assessed', async t => {
  const { page, posts, state, button } = await studio(t, detail('Planned', 3))
  state.conflict = true
  await button('Run with Codex').click()
  await page.getByRole('alert').filter({ hasText: 'The plan changed' }).waitFor()
  await page.locator('#task-error:focus').waitFor()
  assert.equal(posts.length, 1)
  assert.equal(posts[0].body.planDigest, plan.fingerprint)
  delete state.task.status.plan.fingerprint
  await page.reload()
  await button('Run with Codex').waitFor()
  assert.ok(await button('Run with Codex').isDisabled())
  for (const phase of ['Failed', 'Succeeded']) {
    state.task = detail(phase, 4)
    if (phase === 'Succeeded') delete state.task.deliveryReview.digest
    await page.reload()
    await page.getByRole('heading', { name: 'Proposed change' }).waitFor()
    await page.getByText(phase === 'Failed' ? 'Execution failed' : 'Review unavailable').waitFor()
    assert.equal(await button('Review delivery').count(), 0)
    assert.equal(await button('Add evidence').count(), 0)
    assert.equal(await button('Save evaluation').count(), 0)
  }
  await page.goto(origin + '/#/catalog/codex-model')
  await page.getByText('Local snapshot').waitFor()
  await layout(page, 390, 'catalog')
  assert.equal(await button('Verify runtime binding').count(), 0)
  for (const path of ['permissions', 'automations']) {
    await page.goto(origin + '/#/' + path)
    await page.getByRole('heading', { name: 'Page unavailable' }).waitFor()
  }
  assert.equal(posts.length, 1)
})

test('only the configured import offers a draft and plan-only mode keeps the source inspectable', async t => {
  const { page, state, button, posts } = await studio(t, detail('Planned', 3))
  Object.assign(state.session, { codexScope: { project: item.project, kind: item.kind, key: item.source_key },
    codexRunEnabled: false, curate: true })
  const local = { ...item, site: 'github', connection: 'pilot' }
  state.items = [
    { ...local, id: '1'.repeat(32), title: 'Other repository', project: 'other/repository' },
    { ...local, id: '2'.repeat(32), title: 'Different kind', kind: 'issue' },
    { ...local, id: '3'.repeat(32), title: 'Other commit', source_key: '3'.repeat(40) },
    { ...item, id: '4'.repeat(32), title: 'Same commit on a public branch', site: 'public-github', connection: 'public' },
    { ...local, body: 'X'.repeat(1600), localTasks: [{ name: 'usage', phase: 'Planned', current: false }] },
  ]
  state.connections.sites = [{ id: 'github', name: 'GitHub', kind: 'github', projects: [item.project] }]
  state.connections.integrations = [{ site: 'github', project: item.project, ref: 'main',
    displayName: 'Local repository', catalogRevision: { name: 'github-hybridteam', uid: 'fixture', version: '1.0', generation: 1 } }]
  await page.reload()
  await page.getByText(/no available run allowance/).waitFor()
  assert.equal(await button('Run with Codex').count(), 0)
  await page.goto(origin + '/#/connections')
  const github = page.getByRole('group', { name: 'Providers' }).getByRole('button', { name: /^GitHub\b/ })
  await github.waitFor()
  assert.equal(await page.getByLabel('Connection name').count(), 0)
  await github.click()
  const panel = page.getByRole('region', { name: 'Connect to GitHub' })
  await panel.getByText(item.project, { exact: true }).waitFor()
  await panel.getByText('main', { exact: true }).waitFor()
  assert.equal(await panel.getByRole('link', { name: 'Inspect revision' }).getAttribute('href'), '#/catalog/github-hybridteam')
  assert.doesNotMatch(await page.locator('body').innerText(), /approved/i)
  await layout(page, 320, 'connections')
  await button('Cancel').click()
  assert.equal(await panel.count(), 0)
  state.connections.sites.push({ id: 'public-github', name: 'GitHub', kind: 'github', publicReadOnly: true, projects: [] })
  state.connections.connections = [
    { ...state.connections.integrations[0], id: local.connection, name: item.connection_name, enabled: true },
    { site: 'public-github', id: 'public', name: 'Public branch', project: item.project, ref: 'next', enabled: true, catalogRevision: null },
  ]
  await page.goto(origin + '/#/activity')
  const draft = page.getByRole('link', { name: 'Draft task' })
  await draft.waitFor()
  assert.equal(await draft.count(), 1)
  assert.equal(await page.getByRole('link', { name: 'Local task · Planned', exact: true }).getAttribute('href'), '#/task/usage')
  const history = page.getByRole('link', { name: 'Task history · ' + item.title, exact: true })
  assert.equal(await history.getAttribute('href'), '#/task/usage?view=history&step=origin')
  await page.getByText('Earlier import revision').waitFor()
  assert.equal(await page.locator('.activity-row').count(), 5)
  const publicRow = page.getByRole('article').filter({ hasText: 'Same commit on a public branch' })
  assert.equal(await publicRow.count(), 1)
  assert.equal(await publicRow.getByRole('link', { name: 'Draft task' }).count(), 0)
  assert.equal(await page.locator('.activity-row h2').first().innerText(), item.title)
  assert.equal(await draft.getAttribute('href'), '#/studio?source=' + item.id)
  await layout(page, 320, 'activity')
  await draft.click()
  await page.getByText(/Shorten the imported text/).waitFor()
  const editor = page.locator('#task-request')
  assert.ok((await editor.inputValue()).endsWith('X'.repeat(1600)))
  assert.ok(await button('Start a task').isDisabled())
  await editor.fill('My revised task')
  assert.ok(await button('Start a task').isEnabled())
  await page.goto(origin + '/#/studio?source=' + state.items[0].id)
  await page.getByText(/Choose the selected pilot item/).waitFor()
  assert.ok(await button('Start a task').isDisabled())
  assert.equal(posts.length, 0)
})

test('the read-only batch still offers inspection without dispatch, evaluation or imports', async t => {
  const { page, state, button, posts } = await studio(t, detail('Planned', 3), { review: true })
  await page.getByText('Local batch · Read only').waitFor()
  assert.equal(await button('Run with Codex').count(), 0)
  assert.equal(await button('Run in Substrate').count(), 0)
  state.task = detail('Succeeded', 4)
  await page.reload()
  await page.getByRole('heading', { name: 'Execution result' }).waitFor()
  assert.equal(await button('Save evaluation').count(), 0)
  await page.goto(origin + '/#/studio')
  await page.getByRole('heading', { name: 'Local Codex batch' }).waitFor()
  assert.equal(await page.locator('a[href="#/activity"], form.composer').count(), 0)
  assert.equal(posts.length, 0)
})

test('local curation keeps drafts separate from the catalog, task and other sessions', async t => {
  const { page, state, button, posts } = await studio(t, detail('Succeeded', 5))
  const href = '#/curation'
  await page.goto(origin + '/' + href)
  await page.getByText('Page unavailable').waitFor()
  assert.equal(await page.locator('a[href="#/curation"]').count(), 0)
  state.session.proposeCases = true
  await page.reload()
  await page.getByText('Skills & knowledge', { exact: true }).waitFor()
  await button('Templates').click()
  await page.getByRole('button', { name: /Use template · Reconcile usage reports/ }).click()
  await button('Create draft').click()
  const name = page.getByLabel('Name', { exact: true })
  const skill = page.getByLabel('Instructions for the agent')
  const original = await skill.inputValue()
  assert.equal(await skill.getAttribute('maxlength'), null)
  assert.equal(await name.inputValue(), 'Reconcile usage reports')
  assert.equal(await page.getByLabel('Draft ID').count(), 0)
  for (const width of [1366, 1024, 390, 320]) await layout(page, width, 'curation')
  await page.setViewportSize({ width: 1366, height: 860 })
  await skill.fill('Inspect <b>literal</b> evidence before concluding.')
  await button('Back').click()
  await button('Profile skills').click()
  await page.locator('.profile-link[href="#/catalog/revise-code"]').click()
  await page.getByRole('heading', { name: 'Skill instructions' }).waitFor()
  const instructions = page.getByRole('region', { name: 'Skill instructions' })
  assert.equal((await instructions.innerText()).trim(), 'Keep the public API.')
  await button('Original').click()
  assert.equal(await instructions.locator('pre').innerText(), 'Keep the public API.')
  await page.getByRole('link', { name: 'Curation', exact: true }).click()
  await button('Drafts').click()
  await page.getByRole('button', { name: /Reconcile usage reports/ }).click()
  assert.match(await skill.inputValue(), /literal/)
  await name.fill('---')
  assert.ok(await button('Preview draft').isDisabled())
  await name.fill('Check draft')
  const large = 'Inspect <b>literal</b> evidence.\n' + ('Revisão ∆. '.repeat(10) + '\n').repeat(500) + '  Preserve the final line.  \n'
  await skill.fill('é'.repeat(131073))
  await page.getByText(/exceed the 256 KiB inline limit/).waitFor()
  assert.ok(await button('Preview draft').isDisabled())
  assert.equal((await skill.inputValue()).length, 131073)
  await skill.fill(large)
  await button('Preview draft').click()
  const preview = page.getByLabel('Draft preview')
  assert.match(await preview.innerText(), /<b>literal<\/b>/)
  assert.equal(await preview.locator('b').count(), 0)
  const download = async label => {
    const event = page.waitForEvent('download')
    await page.getByRole('link', { name: label, exact: true }).click()
    const file = await event
    return fs.readFileSync(await file.path(), 'utf8')
  }
  const entry = JSON.parse(await download('Catalog draft'))
  assert.equal(entry.metadata.name, 'check-draft')
  assert.equal(entry.spec.reviewRequired, true)
  assert.equal(entry.spec.enabled, false)
  assert.equal(entry.status, undefined)
  assert.equal(entry.spec.settings.instructions, await download('Download SKILL.md'))
  assert.ok(entry.spec.settings.instructions.includes(large))
  await button('Back to Drafts').click()
  await button('Templates').click()
  await page.getByRole('button', { name: /How delivery tokens/ }).click()
  await button('Create draft').click()
  await page.getByLabel('What should the team know?').fill('Document fixture. Never send this draft.')
  await button('Preview draft').click()
  assert.match(await download('Download note'), /Document fixture/)
  assert.equal(await page.locator('a[download="SKILL.md"]').count(), 0)
  await button('Back to Drafts').click()
  await button('New draft').click()
  assert.ok(await button('Create draft').isDisabled())
  await name.fill('Check a release')
  await button('Create draft').click()
  assert.ok(await button('Preview draft').isDisabled())
  assert.equal(await skill.inputValue(), '')
  await page.reload()
  await button('Drafts').click()
  await page.getByText('No drafts in progress').waitFor()
  await button('Templates').click()
  await page.getByRole('button', { name: /Use template · Reconcile usage reports/ }).click()
  await button('Create draft').click()
  assert.equal(await skill.inputValue(), original)
  await button('Back').click()
  await button('Profile skills').click()
  await button('Copy Revise code').click()
  await button('Create draft').click()
  assert.equal(await skill.inputValue(), 'Keep the public API.')
  assert.equal(await name.inputValue(), 'Copy of Revise code')
  assert.match(await page.getByLabel('Source and revision').inputValue(), /revise-code at version 1.0/)
  await name.fill('revise-code')
  await page.getByLabel('When should the agent use this skill?').fill('When revising an API.')
  await page.getByLabel('When would this be wrong?').fill('A breaking API migration.')
  await page.getByLabel('Capability').fill('code.revise')
  assert.ok(await button('Preview draft').isDisabled())
  await name.fill('change-variant')
  assert.ok(await button('Preview draft').isEnabled())
  assert.equal(posts.length, 0)
  state.session.codexPilot = false
  await page.reload()
  await page.getByText('Page unavailable').waitFor()
  assert.equal(await page.locator('a[href="#/curation"]').count(), 0)
})

test('only an explicitly chosen reviewed revision travels from memory to the next plan', async t => {
  const task = detail('Succeeded', 5)
  task.status.plan.adaptation = { memory: 'enabled' }
  const { page, state, posts, button } = await studio(t, task)
  Object.assign(state.session, { proposeCases: true, localMemory: true })
  const writes = []
  const row = {
    item: 'example', revision: 1, digest: '1'.repeat(64), state: 'draft',
    author: 'Receipt check', created: '2026-12-23T12:00:00Z',
    origin: { task: 'usage', agent: 'patch-author', test: 'test_usage', evidence: digest },
    document: { kind: 'Knowledge', name: 'fixture', version: '1.0.0', title: 'Count zeros', capability: '',
      applies: 'Measuring tokens.', body: 'A reported zero is present.', exception: 'Missing data.', source: 'Synthetic' },
    blocked: 'Awaiting owner evaluation', history: [], reviews: [], publishedDigest: null,
  }
  await page.route(origin + '/api/memory**', async route => {
    const req = route.request(), key = new URL(req.url()).pathname
    if (req.method() === 'GET') {
      if (key === '/api/memory') return route.fulfill({ json: [row] })
      assert.equal(key, '/api/memory/references')
      return route.fulfill({ json: row.state === 'approve' ?
        [{ ...row.document, digest: row.digest, revision: row.revision, reviewedBy: 'operator' }] : [] })
    }
    const body = req.postDataJSON()
    writes.push(body)
    if (key === '/api/memory/save') {
      assert.equal(body.previous, row.digest)
      assert.equal(body.previousState, 'draft')
      row.history = [structuredClone(row)]
      Object.assign(row, { document: body.document, revision: 3, digest: '3'.repeat(64) })
    } else {
      assert.equal(key, '/api/memory/decision')
      assert.deepEqual(body, { digest: row.digest, action: 'approve' })
      row.state = body.action
      row.publishedDigest = row.digest
    }
    return route.fulfill({ json: row })
  })
  await page.reload()
  await page.getByRole('heading', { name: item.title, exact: true }).waitFor()
  assert.equal(await page.getByRole('link', { name: 'Review memory suggestions' }).count(), 0)
  await page.goto(origin + '/#/curation?task=usage')
  const approve = button('Approve for local use')
  await approve.waitFor()
  assert.ok(await approve.isDisabled())
  assert.match(await page.locator('.receipt').innerText(), /Awaiting owner evaluation/)
  await page.getByText('Provenance & review history').click()
  await page.getByText(digest, { exact: true }).waitFor()
  for (const width of [1366, 390, 320]) await layout(page, width, 'pending-review')
  row.blocked = ''
  await button('Refresh').click()
  await approve.click()
  await button('Confirm approval').waitFor()
  Object.assign(row, { revision: 2, digest: '2'.repeat(64) })
  await button('Refresh').click()
  await approve.waitFor()
  assert.equal(await button('Confirm approval').count(), 0)
  assert.equal(writes.length, 0)
  await button('Edit draft').click()
  await page.getByLabel('What should the team know?').fill('A known zero is present.')
  await button('Preview draft').click()
  await button('Save new revision').click()
  await page.getByText('Revision saved locally.', { exact: false }).waitFor()
  await approve.click()
  await button('Confirm approval').click()
  await button('Withdraw revision').waitFor()
  assert.equal(writes.length, 2)
  assert.equal(posts.length, 0)
  state.task = detail('AwaitingConfirmation', 2)
  await page.goto(origin + '/#/task/usage')
  const picker = page.getByLabel('Reviewed reference (optional)')
  await picker.locator('option').last().waitFor({ state: 'attached' })
  assert.equal(await picker.inputValue(), '')
  await picker.selectOption(row.digest)
  await page.getByText('A known zero is present.').waitFor()
  for (const width of [320, 390, 1366]) await layout(page, width, 'selected-reference')
  await button('Confirm brief & plan').click()
  await button('Rebuild configuration').waitFor()
  assert.equal(posts.at(-1).body.referenceDigest, row.digest)
  assert.equal(posts.length, 1)
})

test('compare an existing item from the same check and preserve edits across a concurrent revision', async t => {
  const { page, state, posts, button } = await studio(t, detail('Succeeded', 5))
  Object.assign(state.session, { proposeCases: true, localMemory: true })
  const proposal = {
    item: 'suggestion', revision: 1, digest: '1'.repeat(64), state: 'draft', author: 'Receipt check',
    created: '2026-12-23T12:00:00Z', history: [], reviews: [], publishedDigest: null,
    origin: { task: 'usage', file: 'metrics.py', test: 'test_usage' },
    document: { kind: 'Knowledge', name: 'proposal', title: 'Zero counts', version: '1.0.0', capability: '',
      applies: 'Usage reporting.', body: 'Keep zeros.', exception: 'Billing.', source: 'Receipt' },
  }
  const existing = {
    ...proposal, item: 'existing', digest: '2'.repeat(64), state: 'approve', publishedDigest: '2'.repeat(64),
    origin: { ...proposal.origin, task: 'older' },
    document: { ...proposal.document, name: 'previous', title: 'Earlier finding', exception: 'Invoices.' },
  }
  await page.route(origin + '/api/memory**', route => {
    assert.equal(route.request().method(), 'GET')
    return route.fulfill({ json: [proposal, existing] })
  })
  await page.goto(origin + '/#/curation')
  await page.reload()
  await button('Drafts').click()
  await page.getByRole('button', { name: /Zero counts/ }).click()
  await page.getByText('Compare an existing item from this check').click()
  await page.getByText('Exception · Invoices.').waitFor()
  await button('Open existing item').click()
  await button('Edit draft').click()
  const editor = page.getByLabel('What should the team know?')
  await editor.fill('Local unsaved change.')
  const previous = structuredClone(existing)
  Object.assign(existing, { revision: 2, history: [previous], digest: '3'.repeat(64), state: 'draft',
    document: { ...existing.document, body: 'Other saved change.' } })
  await button('Refresh').click()
  await page.getByText('A newer revision was saved elsewhere.', { exact: false }).waitFor()
  await page.getByText('Published locally · R1 · Available for selection').waitFor()
  assert.equal(await editor.inputValue(), 'Local unsaved change.')
  await button('Preview draft').click()
  assert.ok(await button('Save new revision').isDisabled())
  await button('Discard edits and load latest').click()
  assert.match(await page.getByLabel('Draft preview').innerText(), /Other saved change/)
  assert.equal(posts.length, 0)
})

test('withdraw the published revision with a draft open and restore only into a new draft', async t => {
  const { page, state, posts, button } = await studio(t, detail('Succeeded', 5))
  Object.assign(state.session, { proposeCases: true, localMemory: true })
  const published = {
    revision: 1, digest: '1'.repeat(64), state: 'approve', author: 'operator', created: '2026-12-23T12:00:00Z',
    document: { kind: 'Knowledge', name: 'fixture', version: '1.0.0', title: 'Count zeros', capability: '',
      applies: 'Measuring tokens.', body: 'Keep measured zeros.', exception: 'Billing.', source: 'Synthetic' },
    reviews: [{ action: 'approve', actor: 'operator', created: '2026-12-23T12:00:00Z' }],
  }
  const latest = {
    ...published, revision: 2, digest: '2'.repeat(64), state: 'draft', reviews: [],
    document: { ...published.document, body: 'Keep measured zeros and identify missing values.' },
  }
  const row = { ...latest, item: 'example', publishedDigest: published.digest, history: [published] }
  const writes = []
  await page.route(origin + '/api/memory**', async route => {
    const req = route.request(), key = new URL(req.url()).pathname
    if (req.method() === 'GET') return route.fulfill({ json: key === '/api/memory' ? [row] : [] })
    const body = req.postDataJSON()
    writes.push(body)
    if (key === '/api/memory/decision') {
      assert.deepEqual(body, { digest: published.digest, action: 'withdraw' })
      published.state = 'withdraw'
      published.reviews.push({ action: 'withdraw', actor: 'operator', created: '2026-12-24T12:00:00Z' })
      row.publishedDigest = null
    } else {
      assert.equal(key, '/api/memory/save')
      assert.deepEqual(body, {
        previous: latest.digest, previousState: 'draft', restore: published.digest, document: published.document,
      })
      Object.assign(row, { revision: 3, digest: '3'.repeat(64), document: body.document,
        history: [latest, published], restoredFrom: published.digest })
    }
    return route.fulfill({ json: row })
  })
  await page.goto(origin + '/#/curation')
  await page.reload()
  await page.getByRole('button', { name: /Count zeros/ }).click()
  await page.getByText('Keep measured zeros.', { exact: true }).waitFor()
  await button('Open latest draft').click()
  await page.getByText('Published locally · R1 · Available for selection').waitFor()
  await page.getByText('Latest revision 2 · Pending review').waitFor()
  await page.getByText('Compare published R1 with R2').click()
  assert.match(await page.locator('.comparison').innerText(), /Published · Keep measured zeros\./)
  for (const width of [320, 390, 1366]) await layout(page, width, 'draft-with-publication')
  await button('Edit draft').click()
  const editor = page.getByLabel('What should the team know?')
  await editor.fill('A draft in progress.')
  await button('Withdraw revision').click()
  await button('Confirm withdrawal').click()
  await page.getByText('No revision published locally').waitFor()
  assert.equal(await editor.inputValue(), 'A draft in progress.')
  await editor.fill(latest.document.body)
  await button('Preview draft').click()
  await page.getByText('Provenance & review history').click()
  await page.getByText('Revision 1 · Withdrawn · operator').click()
  await button('Restore R1 as draft').click()
  await page.getByText('Latest revision 3 · Pending review').waitFor()
  await page.getByText('Restored from R1').waitFor()
  await page.getByText('Revision 2 · Pending review · operator').waitFor()
  await button('Approve for local use').waitFor()
  assert.equal(await button('Withdraw revision').count(), 0)
  assert.equal(writes.length, 2)
  assert.equal(posts.length, 0)
})

test('memory explains suggestions in the conversation and outcome without writing the brief', async t => {
  const { page, posts, state, button } = await studio(t, detail('Clarifying', 1))
  Object.assign(state.session, { proposeCases: true, localMemory: true, memorySuggestions: true })
  const entry = {
    kind: 'Knowledge', name: 'synthetic-usage', title: 'Report token usage', revision: 3,
    applies: 'Reconcile token totals by verdict.', body: 'Keep <unknown> distinct from zero.',
    exception: 'Not for invoices.', digest: '4'.repeat(64), version: '1.0.0', reviewedBy: 'operator',
  }
  const reads = []
  let active = true
  await page.route(origin + '/api/memory**', async route => {
    const req = route.request()
    if (req.method() === 'GET' && req.url().endsWith('/api/memory')) return route.fulfill({ json: [] })
    if (req.method() === 'GET' && req.url().endsWith('/api/memory/references'))
      return route.fulfill({ json: active ? [entry] : [] })
    assert.equal(req.url(), origin + '/api/memory/suggest')
    const body = req.postDataJSON()
    if (body.selected) assert.equal(body.selected, entry.digest)
    assert.equal(body.explain, true)
    assert.deepEqual(Object.keys(body), body.selected ? ['text', 'selected', 'explain'] : ['text', 'explain'])
    reads.push(body.text)
    const match = active && body.text === item.title
    return route.fulfill({ json: {
      references: active ? [entry] : [],
      suggestions: match ? [{ digest: entry.digest, terms: ['token', 'verdict'], sourceTask: 'reviewed' }] : [],
    } })
  })
  await page.reload()
  const offers = page.getByRole('region', { name: 'Suggested project references' })
  await offers.waitFor()
  assert.match(await offers.innerText(), /verdict/)
  assert.equal(await offers.getByRole('button').count(), 0)
  await offers.locator('summary').press('Enter')
  assert.match(await offers.innerText(), /Keep <unknown>/)
  assert.equal(await offers.getByRole('link').getAttribute('href'), '#/task/reviewed')
  assert.equal(posts.length, 0)
  await page.getByLabel('Your reply').fill(item.title)
  await button('Send reply').click()
  const picker = page.getByLabel('Reviewed reference (optional)')
  const choose = button('Choose reference · Report token usage')
  await choose.waitFor()
  assert.equal(await picker.inputValue(), '')
  assert.equal(posts.length, 1)
  for (const width of [1366, 390, 320]) await layout(page, width, 'memory-intake')
  await choose.press('Enter')
  assert.equal(await picker.inputValue(), entry.digest)
  await button('Remove selection · Report token usage').click()
  assert.equal(await picker.inputValue(), '')
  await choose.click()
  const outcome = page.getByLabel('Outcome', { exact: true })
  await outcome.fill('Write a migration guide')
  assert.equal(await offers.count(), 0)
  await button('Refresh references').click()
  await page.getByText(/No close match for this outcome/).waitFor()
  assert.equal(await picker.inputValue(), entry.digest)
  await button('Browse all references').click()
  await button('Browse all references').waitFor({ state: 'hidden' })
  assert.equal(await picker.inputValue(), entry.digest)
  active = false
  await button('Refresh references').click()
  await page.getByText(/Choose a current revision/).waitFor()
  assert.ok(await button('Confirm brief & plan').isDisabled())
  await picker.selectOption('')
  assert.ok(await button('Confirm brief & plan').isEnabled())
  assert.equal(await page.getByLabel('Acceptance criteria', { exact: true }).inputValue(), brief.acceptance)
  assert.equal(await outcome.inputValue(), 'Write a migration guide')
  assert.deepEqual(reads, [item.title, item.title, 'Write a migration guide', 'Write a migration guide'])
  assert.equal(posts.length, 1)
  await page.goto(origin + '/#/curation')
  await page.getByText('Try a request').click()
  await page.getByLabel('Example task').fill(item.title)
  await button('Find suggestions').press('Enter')
  await page.getByText(/No matching approved revision/).waitFor()
  active = true
  await button('Find suggestions').click()
  await offers.waitFor()
  assert.equal(await offers.getByRole('button').count(), 0)
  for (const width of [320, 1366]) await layout(page, width, 'memory-trial')
  await page.getByLabel('Example task').fill('Unrelated')
  assert.equal(await offers.count(), 0)
  assert.equal(posts.length, 1)
})

const skillTemplates = [
  ['suse-dashboard-design', 'observability.dashboard.design'],
  ['otel-collector-review', 'otel.pipeline.review'],
  ['obs-build-plan', 'obs.build.prepare'],
  ['ibs-build-plan', 'ibs.build.prepare'],
]
const templateText = id => fs.readFileSync(path.join(__dirname, '../ui/src/skills', id, 'SKILL.md'), 'utf8').replaceAll('\r\n', '\n')

test('engineering templates export intact disabled drafts and preserve local edits', async t => {
  const { page, state, button, posts } = await studio(t, detail('Succeeded', 5))
  state.session.proposeCases = true
  await page.goto(origin + '/#/curation')
  await page.reload()
  for (const [i, [id, capability]] of skillTemplates.entries()) {
    await button('Templates').click()
    await page.getByRole('button', { name: /Use template/ }).nth(i).click()
    await button('Create draft').click()
    assert.equal(await page.getByLabel('Name', { exact: true }).inputValue(), templateText(id).match(/^# (.*)$/m)[1])
    await button('Preview draft').click()
    const [download] = await Promise.all([
      page.waitForEvent('download'),
      page.getByRole('link', { name: 'Catalog draft', exact: true }).click(),
    ])
    const entry = JSON.parse(fs.readFileSync(await download.path(), 'utf8'))
    assert.equal(entry.metadata.name, id)
    assert.equal(entry.spec.settings.instructions, templateText(id))
    assert.deepEqual(entry.spec.capabilities, [capability])
    assert.equal(entry.spec.enabled, false)
    assert.equal(entry.spec.reviewRequired, true)
    assert.equal(entry.status, undefined)
    await button('Back to Drafts').click()
  }
  await button('Templates').click()
  await page.getByRole('button', { name: /Use template/ }).nth(3).click()
  assert.ok(await button('Create draft').isDisabled())
  await page.getByText('This name and version already exist.', { exact: false }).waitFor()
  await page.getByLabel('Name', { exact: true }).fill('Edited draft')
  await button('Create draft').click()
  await page.getByLabel('Instructions for the agent').fill('Keep this instruction.')
  await button('Back').click()
  await page.getByRole('button', { name: /Edited draft/ }).click()
  assert.equal(await page.getByLabel('Name', { exact: true }).inputValue(), 'Edited draft')
  assert.equal(await page.getByLabel('Instructions for the agent').inputValue(), 'Keep this instruction.')
  await button('Back').click()
  await button('Templates').click()
  await page.getByText('Inspect instructions and limits').first().click()
  await layout(page, 320, 'skill-template')
  assert.deepEqual(posts, [])
})

test('project templates only fill blank skill registrations, with no grant or automatic save', async t => {
  const { page, state, button, posts } = await studio(t, detail('Succeeded', 5))
  state.session.codexPilot = false
  const types = { skill: { label: 'Skill', fields: [
    { key: 'instructions', label: 'Instructions supplied to the executor', required: true, control: 'textarea', options: [] },
  ] } }
  await page.route('**/api/catalog/registration', r => r.fulfill({ json: { types, guard: true, canCreate: true } }))
  await page.route('**/api/connection-sites', r => r.fulfill({ json: { sites: [] } }))
  await page.goto(origin + '/#/catalog')
  await page.reload()
  for (const [i, [id, capability]] of skillTemplates.entries()) {
    await button('Register component').click()
    await page.getByText('Start from an engineering template').click()
    await page.getByLabel('Engineering templates').selectOption({ index: i })
    await button('Fill from template').click()
    assert.equal(await page.getByLabel('Catalog identifier', { exact: true }).inputValue(), id)
    assert.equal(await page.getByLabel('Instructions supplied to the executor').inputValue(), templateText(id))
    assert.equal(await page.getByLabel('Capabilities').inputValue(), capability)
    assert.equal(await page.getByLabel('Offer this revision').isChecked(), false)
    assert.equal(await button('Fill from template').count(), 0)
    await button('Cancel').click()
  }
  await button('Register component').click()
  await page.getByLabel('Display name').fill('Work in progress')
  assert.equal(await page.getByText('Start from an engineering template').count(), 0)
  const instructions = page.getByLabel('Instructions supplied to the executor')
  assert.equal(await instructions.getAttribute('maxlength'), null)
  const exact = 'éx'.repeat(87381) + 'x'
  await instructions.fill(exact + 'y')
  await page.getByText(/exceed the 256 KiB inline limit/).waitFor()
  assert.ok(await button('Save for review').isDisabled())
  assert.equal(await instructions.inputValue(), exact + 'y')
  await instructions.fill(exact)
  await page.getByText(/262144 of 262144 UTF-8 bytes/).waitFor()
  assert.ok(await button('Save for review').isEnabled())
  assert.deepEqual(posts, [])
})

test('a document task can find related work and be reviewed without opening a repository', async t => {
  const { page, state, button, posts } = await studio(t, detail('Clarifying', 1))
  Object.assign(state.session, {
    documentTasks: true, experienceSearch: true, codexScope: null, codexRunEnabled: false,
  })
  const request = 'Evaluate bilingual search quality'
  await page.route(origin + '/api/experience/search', async route => {
    assert.deepEqual(route.request().postDataJSON(), { text: request })
    return route.fulfill({ json: {
      retrieval: { mode: 'hybrid', model: 'BGE-M3' },
      matches: [{ name: 'review', kind: 'delivery', phase: 'Succeeded', title: 'Search review', digest,
        applies: 'Assess false positives.', method: 'semantic', tentative: true, terms: [] }],
    } })
  })
  await page.goto(origin + '/#/studio')
  await page.reload()
  await page.locator('#task-request').fill(request)
  await button('Find similar deliveries').click()
  const results = page.getByRole('region', { name: 'Project experience' })
  await results.getByText(/Possible connection/).waitFor()
  assert.match(await results.innerText(), /Awaiting review/)
  assert.equal(await results.locator('a').getAttribute('href'), '#/task/review')
  assert.equal(await page.locator('#task-request').inputValue(), request)
  await layout(page, 360, 'related work')
  await page.locator('#task-request').fill(request + ' again')
  assert.equal(await results.locator('article').count(), 0)
  assert.equal(await page.getByText('Import activity').count(), 0)
  await button('Start a task').click()
  await page.getByLabel('Your reply').waitFor()
  assert.equal(posts[0].body.source, null)
  assert.equal(posts[0].body.request, request + ' again')

  function document(phase) {
    const task = detail(phase, 4)
    task.metadata.annotations = {}
    task.spec.request = request
    task.spec.requirements = { source: 'brief', preferredAgent: 'codex-document-author', requiredSkills: [], materials: '' }
    task.status.classification = 'document'
    task.status.plan = { ...plan, agent: 'codex-document-author', origin: undefined, sourceFiles: undefined,
      baseCommit: undefined, check: undefined }
    task.deliveryReview.profiles = ['docs']
    task.deliveryReview.criteria[0].signal = { kind: 'missing' }
    return task
  }
  state.task = document('Planned')
  await page.reload()
  await page.getByText(/No tools or repository access/).waitFor()
  assert.ok(await button('Run with Codex').isEnabled())
  await page.getByLabel('Acceptance criteria', { exact: true }).fill('Measure recall.\nReport false positives.')
  assert.ok(await button('Run with Codex').isDisabled())
  assert.equal(await page.getByText('Git base commit').count(), 0)

  state.task = document('Succeeded')
  const run = state.task.status.run
  delete run.codeChange
  run.document = { summary: 'Both methods abstained.', artifact: '# Comparison\nOne unwanted suggestion.',
    reviewCriteria: ['Review the trace.'], limits: ['Prepared controls only.'] }
  run.checks = ['Confirmed inputs', 'Document format', 'Saved proposal'].map(label => ({ label, passed: true }))
  run.modelSource = 'requested'
  await page.reload()
  await page.getByText('Awaiting owner review').waitFor()
  const overview = page.getByRole('region', { name: 'Review by criterion' })
  assert.equal(await button('Add evidence').count(), 1)
  assert.match(await overview.innerText(), /Both methods abstained/)
  assert.match(await overview.innerText(), /Format and inputs were checked/)
  await button('Agent').click()
  await page.getByText(/routing unverified/).waitFor()
  await button('Result').click()
  await overview.getByRole('button', { name: 'Document', exact: true }).click()
  await page.getByRole('heading', { name: 'Comparison' }).waitFor()
  assert.equal(await page.locator('.ev-diff, .ev-patch').count(), 0)
  await layout(page, 360, 'document review')
  await button('Review delivery').click()
  assert.equal(await page.locator('.decision-choices [aria-pressed=true]').count(), 0)
  assert.ok(await button('Save evaluation').isDisabled())
  await page.keyboard.press('Escape')
  assert.equal(posts.length, 1)
})

test('one delivery shows the passage for each criterion, preserves missing evidence and keeps reuse out of the decision', async t => {
  const task = detail('Succeeded', 5)
  Object.assign(task.status, { classification: 'document' })
  delete task.status.run.codeChange
  task.status.run.document = { summary: 'Two findings.', artifact: 'A distinct section. Another result.',
    reviewCriteria: ['Check the source.'], limits: ['Source unavailable.'] }
  task.status.plan.agent = 'codex-document-author'
  const criteria = task.deliveryReview.criteria = [
    { id: 'C1', text: 'Compare the baseline.', expected: ['document'], passage: { source: 'agent', text: 'A distinct section.' } },
    { id: 'C2', text: 'Measure latency.', expected: ['measurement'], passage: { source: 'agent', text: 'Another result.' } },
    { id: 'C3', text: 'Read the whole document. '.repeat(16), expected: ['document'] },
  ]
  const { page, posts, button } = await studio(t, task)
  const evidence = page.locator('.desk-view')
  await evidence.getByText('A distinct section.').waitFor()
  assert.doesNotMatch(await evidence.innerText(), /Another result/)
  await button('C2').press('Enter')
  await evidence.getByText('Another result.').waitFor()
  assert.doesNotMatch(await evidence.innerText(), /A distinct section/)
  await page.getByText('Comparable measurements · Not verified').waitFor()
  await button('Next criterion').press('Enter')
  await evidence.getByText(/No unique passage for C3/).waitFor()
  await button('Read full criterion').press('Enter')
  assert.equal(await page.locator('.criterion-copy').textContent(), criteria[2].text)
  await button('Português').click()
  await button('Critério anterior').click()
  await evidence.getByText('Another result.').waitFor()
  await page.getByText('Medições comparáveis · Sem comprovação').waitFor()
  assert.doesNotMatch(await page.locator('.review-desk').innerText(), /Learning proposal|Proposta de aprendizado|SHA-256|run-1/)
  for (const width of [320, 390, 960, 1440]) await layout(page, width, 'review by criterion')
  await button('Avaliar entrega').press('Enter')
  assert.equal(await page.locator('.decision-choices [aria-pressed=true]').count(), 0)
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('dialog[open]').count(), 0)
  assert.equal(posts.length, 0)
})

test('changing the brief updates only its evidence preview and ignores out-of-order responses', async t => {
  const task = detail('AwaitingConfirmation', 2)
  task.status.classification = 'document'
  task.status.suggestedRequirements = { source: 'brief', requiredSkills: [], preferredAgent: 'codex-document-author' }
  const { page, posts, state } = await studio(t, task)
  Object.assign(state.session, { reviewPreview: true, documentTasks: true })
  const readings = []
  let release
  const hold = new Promise(resolve => { release = resolve })
  await page.route(origin + '/api/tasks/usage/review-preview', async route => {
    const { acceptance, report } = route.request().postDataJSON()
    readings.push({ acceptance, report })
    if (acceptance === 'Old criterion') await hold
    const expected = acceptance === 'Measure latency' ? ['measurement'] : ['screenshots']
    return route.fulfill({ json: { type: 'docs', expected: ['document'], criteria: [{ id:'C1', text:acceptance, expected }] } })
  })
  await page.reload()
  const preview = page.locator('.expectations')
  const criterion = page.getByLabel('Acceptance criteria', { exact: true })
  await preview.getByText('Before and after images').waitFor()
  const pending = page.waitForRequest(r => r.url().endsWith('/review-preview'))
  await criterion.fill('Old criterion')
  await pending
  const stale = page.waitForResponse(r => r.url().endsWith('/review-preview') &&
    r.request().postDataJSON().acceptance === 'Old criterion')
  await criterion.fill('Measure latency')
  await preview.getByText('Comparable measurements').waitFor()
  release()
  await stale
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  assert.equal(await criterion.inputValue(), 'Measure latency')
  assert.match(await preview.innerText(), /Comparable measurements/)
  assert.doesNotMatch(await preview.innerText(), /Before and after images/)
  assert.deepEqual(readings.at(-1), { acceptance: 'Measure latency', report: false })
  assert.equal(posts.length, 0)
})


test('the elicitor sees only the confirmed reply and returns an editable draft without planning or running', async t => {
  const { page, state, posts, button } = await studio(t, detail('Clarifying', 1))
  state.session.elicitor = { agent: 'task-elicitor', version: '1', modelEntry: 'intake-model',
    model: 'test-model', modelSource: 'requested', effort: 'high', skill: 'clarify-task',
    harness: 'intake-cli', profile: digest, externalTools: 'None',
    componentVersions: { 'intake-cli': '2', 'intake-model': 'test-model', 'clarify-task': '1' } }
  await page.reload()
  await page.locator('.intake-agent summary').click()
  const info = page.locator('.intake-agent')
  assert.equal(await info.locator('a').count(), 4)
  assert.equal(await info.locator('a').first().getAttribute('href'), '#/catalog/task-elicitor')
  assert.match(await info.innerText(), /No external tools/)
  await layout(page, 320, 'intake-preview')
  await page.getByLabel('Your reply').fill('Count reported zeros.')
  assert.deepEqual(posts, [])
  await button('Consult the elicitor').press('Enter')
  await page.locator('#task-brief').waitFor()
  assert.deepEqual(posts, [{ key: '/api/tasks/usage/elicitation', body: {
    uid: 'fixture', revision: '1', profile: digest, confirm: true, answer: 'Count reported zeros.' } }])
  await page.locator('.intake-turn').waitFor()
  assert.match(await info.innerText(), /Input tokens 0/)
  const criterion = page.locator('#task-brief textarea').nth(3)
  assert.equal(await criterion.inputValue(), brief.acceptance)
  await criterion.fill('Keep the value zero.')
  await layout(page, 1280, 'intake-result')
  assert.equal(posts.length, 1)
})

function kubernetesTask(phase, document = false) {
  const task = detail(phase, 3)
  const { status } = task
  const { plan, run } = status
  const kubernetes = {
    target: 'test-west', namespace: 'review-agents', runtimeClassName:'example-runtime',
    deadlineSeconds:600, checkDeadlineSeconds:90, image:'registry.test/python@sha256:'+'b'.repeat(64),
    workerSha256:'a'.repeat(64), destinationSha256:'c'.repeat(64),
  }
  status.classification = document ? 'document' : 'engineering'
  plan.kubernetes = kubernetes
  plan.components = [
    plan.components[0],
    { name:'codex-cli', category:'Harness', displayName:'Codex CLI', version:'test' },
    { name:'kubernetes-'+(document?'document':'code'), category:'Runtime', displayName:'Kubernetes', version:'1.0.0' },
    ...(document ? [] : [plan.components[1], {name:'python-unittest',category:'Tool',displayName:'Python unittest',version:'1.0.0'}]),
  ]
  if (document) {
    task.metadata.annotations = {}
    task.spec.request = 'Explain the reported counts'
    task.spec.requirements = { source:'brief', materials:'Only published observations.' }
    plan.agent = 'codex-document-author'
    for (const key of ['sourceFiles','origin','check','baseCommit']) delete plan[key]
    plan.memoryReference = { title:'Handling missing counts', kind:'Case', revision:2, digest:'7'.repeat(64), body:'Check the sample.' }
    plan.deliveryContract = { inputs:[{source:'requirements.materials'},{source:'memoryReference'}] }
  } else {
    plan.deliveryProtocol = 'studio-delivery-v1'
    plan.check.dependencies = [{ path:'workspace/hybridteam_workspace/private_dependency.py', sha256:'6'.repeat(64) }]
    plan.check.coverage = { C1:'test_zero' }
  }
  if (!run) return task
  status.startedAt = '2026-12-01T12:00:00Z'
  status.finishedAt = '2026-12-01T12:00:08Z'
  const versions = document ? ['agent'] : ['agent','original','candidate']
  const jobs = versions.map((version,i) => ({
    version, name:'internal-job-'+version, uid:'job-uid-'+version, pod:'internal-pod-'+version, podUID:'pod-uid-'+version,
    serviceAccount:'temporary-'+version, imageID:kubernetes.image, cleaned:true,
    started:'2026-12-01T12:00:0'+[1,2,5][i]+'Z', finished:'2026-12-01T12:00:0'+[8,3,7][i]+'Z',
  }))
  run.kubernetes = { target:kubernetes.target, namespace:kubernetes.namespace, workerSha256:kubernetes.workerSha256,
    planFingerprint:plan.fingerprint, jobs }
  run.workerPool = 'Kubernetes'
  run.harness = 'Codex CLI'
  run.modelSource = 'requested'
  run.toolCalls = jobs.slice(1).map(job => ({name:'python-unittest', version:job.version, jobUID:job.uid}))
  if (document) {
    delete run.codeChange
    run.document = {summary:'Sample report',artifact:'Zero and missing values are distinct.'}
    run.checks = ['Confirmed inputs','Document format','Saved proposal'].map(label=>({label,passed:true}))
  } else {
    run.checks.unshift({ label:'Original · '+plan.check.module, passed:true, observed:'Assertion failed' })
    run.delivery = {suitePassed:true, evidence:[{ criterion:'C1', originalPassed:false, candidatePassed:true,
      change:'Keep reported zero values.', verify:'Read the two observations.', limitation:'One fixture.' }]}
  }
  return task
}

async function agentLayout(page, selector, width, name) {
  await page.setViewportSize({width,height:880})
  const panel = page.locator(selector)
  await panel.waitFor()
  await page.evaluate(() => document.fonts.ready)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),name)
  assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth),name)
  assert.doesNotMatch(await panel.innerText(), /[a-f0-9]{64}|internal-job-|job-uid-|internal-pod-|Local regression|Local checks|Verificações locais/)
  if (process.env.HT_AGENT_EXECUTION_SHOTS)
    await panel.screenshot({path:path.join(process.env.HT_AGENT_EXECUTION_SHOTS,name+'-'+width+'.png')})
}

test('Kubernetes code plan separates model inputs, agent work and test jobs before one bound authorization', async t => {
  const task = kubernetesTask('Planned')
  const { page, posts, state, button } = await studio(t,task,{capabilities:{codexRunEnabled:true,codexDelivery:true}})
  const scope = page.locator('#codex-scope')
  const dispatch = button('Run on Kubernetes')
  await dispatch.waitFor()
  assert.ok(await dispatch.isEnabled())
  assert.equal(await button('Run with Codex').count(),0)
  assert.match(await scope.innerText(), /Code agent · Kubernetes/)
  assert.match(await scope.innerText(), /test-west/)
  assert.match(await scope.innerText(), /review-agents/)
  assert.match(await scope.innerText(), /one potentially billable model request/)
  assert.match(await scope.innerText(), /Codex credentials stay outside the cluster/)
  assert.match(await scope.innerText(), /cannot write to the repository/)
  assert.match(await page.locator('#scope-inputs').innerText(), /dependencies stay out of the model request/)
  assert.doesNotMatch(await page.locator('#scope-inputs').innerText(), /test_verdict_tokens|private_dependency/)
  assert.match(await page.locator('#scope-cluster').innerText(), /separate Jobs run Python unittest/)
  assert.match(await page.locator('#scope-cluster').innerText(), /Test dependencies · 1/)
  assert.match(await dispatch.getAttribute('aria-describedby'), /scope-destination/)
  await agentLayout(page,'#codex-scope',1366,'code-plan')
  await scope.locator('.cluster-settings summary').press('Enter')
  assert.match(await scope.innerText(), /private_dependency.py/)
  assert.match(await scope.innerText(), /metrics.py/)
  assert.match(await scope.innerText(), /600 s/)
  assert.match(await scope.innerText(), /90 s/)
  await agentLayout(page,'#codex-scope',320,'code-plan-files')
  await scope.locator('.cluster-settings summary').press('Enter')
  const outcome = page.getByLabel('Outcome',{exact:true})
  await outcome.fill('A different change')
  assert.ok(await dispatch.isDisabled())
  await outcome.fill(brief.outcome)
  assert.equal(posts.length,0)
  await dispatch.press('Enter')
  await page.locator('#codex-running:focus').waitFor()
  assert.match(await page.locator('#codex-running').innerText(), /Kubernetes.*test-west \/ review-agents/)
  assert.deepEqual(posts,[{key:'/api/tasks/usage/actions',body:{uid:'fixture',revision:'3',action:'run',planDigest:task.status.plan.fingerprint}}])
  state.task = kubernetesTask('Succeeded')
  state.task.status.run.kubernetes.jobs[2].cleaned = false
  await page.reload()
  await page.getByText(/Separate Kubernetes Jobs ran the same/).waitFor()
  await page.getByRole('link',{name:'Kubernetes · View execution'}).click()
  await agentLayout(page,'.trace-detail',1366,'code-history')
  assert.equal(await page.locator('.agent-execution li').count(),3)
  assert.match(await page.locator('.agent-execution').innerText(),/Removal unconfirmed/)
  await button('Agent').click()
  await agentLayout(page,'.desk-secondary',1366,'code-agent')
  assert.match(await page.locator('.desk-secondary').innerText(),/Tool calls · 2/)
  await button('Português').click()
  await agentLayout(page,'.desk-secondary',320,'codigo-agente')
  assert.equal(posts.length,1)
})

test('Kubernetes document authorization in Portuguese shows materials and one author Job without regression tools', async t => {
  const {page,state,posts,button} = await studio(t,kubernetesTask('Planned',true),{capabilities:{documentTasks:true}})
  await button('Português').click()
  await agentLayout(page,'#codex-scope',1280,'documento-plano')
  const scope = page.locator('#codex-scope')
  assert.match(await scope.innerText(),/Autor de documentos · Kubernetes/)
  assert.match(await scope.innerText(),/material de referência/)
  assert.match(await scope.innerText(),/Handling missing counts/)
  assert.match(await scope.innerText(),/Um Job prepara o documento/)
  assert.match(await scope.innerText(),/credenciais do Codex ficam fora do cluster/)
  assert.doesNotMatch(await scope.innerText(),/unittest|módulo de teste|regressão/)
  await agentLayout(page,'#codex-scope',320,'documento-plano')
  await button('Executar no Kubernetes').click()
  await page.locator('#codex-running').waitFor()
  assert.equal(posts.length,1)
  state.task = kubernetesTask('Succeeded',true)
  await page.reload()
  await page.getByRole('link',{name:'Kubernetes · Ver execução'}).waitFor()
  await agentLayout(page,'.review-desk',1280,'documento-resultado')
  await button('Agente').click()
  await agentLayout(page,'.desk-secondary',1280,'documento-agente')
  assert.match(await page.locator('.desk-secondary').innerText(),/Esforço · Alto/)
  assert.equal(await page.locator('.agent-execution li').count(),1)
  assert.doesNotMatch(await page.locator('.agent-execution').innerText(),/Python unittest|Versão proposta/)
  assert.equal(posts.length,1)
})

test('an incomplete Kubernetes plan, a different receipt and missing or partial Jobs never imply a verified run', async t => {
  const task = kubernetesTask('Planned')
  delete task.status.plan.kubernetes.workerSha256
  const {page,button,posts,state} = await studio(t,task)
  await page.getByText(/The plan is incomplete/).waitFor()
  assert.ok(await button('Run on Kubernetes').isDisabled())
  state.task = kubernetesTask('Succeeded')
  state.task.status.run.kubernetes.namespace = 'different'
  await page.reload()
  await button('Agent').click()
  await page.getByText(/could not match the Job records/).waitFor()
  assert.equal(await page.locator('.agent-execution li').count(),0)
  assert.equal(await button('Review delivery').count(),0)
  state.task = kubernetesTask('Failed')
  state.task.status.phase = 'Running'
  state.task.status.run.kubernetes.jobs = [{version:'agent'}]
  delete state.task.status.run.codeChange
  delete state.task.deliveryReview
  await page.reload()
  await page.getByText('Awaiting result',{exact:true}).waitFor()
  assert.doesNotMatch(await page.locator('.agent-execution').innerText(),/Removal unconfirmed|Execution failed/)
  for (const jobs of [[], [{version:'agent',name:'internal-job-1'}]]) {
    state.task = kubernetesTask('Failed')
    state.task.status.run.state = 'TASK_STATE_FAILED'
    state.task.status.run.kubernetes.jobs = jobs
    state.task.status.run.kubernetes.modelAttempted = !!jobs.length
    delete state.task.status.run.codeChange
    delete state.task.status.run.result
    if (!jobs.length) delete state.task.deliveryReview
    await page.reload()
    await agentLayout(page,'.agent-execution',390,'failed-'+jobs.length)
    assert.equal(await page.locator('.agent-execution li').count(),jobs.length)
    assert.match(await page.locator('.agent-execution').innerText(),jobs.length ? /may be incomplete/ : /without a Job record/)
    assert.match(await page.locator('.agent-execution').innerText(),jobs.length ? /may have sent.*unconfirmed.*Charges may apply/ : /No model request attempt/)
    await page.getByRole('heading',{name:'No delivery to review'}).waitFor()
    assert.doesNotMatch(await page.locator('body').innerText(),/TASK_STATE_FAILED|owner evaluates the returned artifact|internal-job-/)
    assert.equal(await button('Review delivery').count(),0)
  }
  await page.setViewportSize({width:1280,height:880})
  await button('Português').click()
  await page.getByRole('heading',{name:'Sem entrega para avaliar'}).waitFor()
  await agentLayout(page,'.agent-execution',390,'falha-parcial')
  assert.match(await page.locator('.agent-execution').innerText(),/pode ter enviado.*não foi confirmada.*Pode haver cobrança/)
  state.task.status.run.kubernetes.jobs.push({version:'original',name:'original'})
  state.task.status.run.kubernetes.modelAttempted=false
  state.task.status.run.kubernetes.originalPassed=true
  await page.reload()
  await page.getByText(/A versão original passou em todos os testes vinculados/).waitFor()
  await page.getByText(/Confira as asserções/).waitFor()
  assert.doesNotMatch(await page.locator('.agent-execution').innerText(),/Pode haver cobrança/)
  await page.getByText('Evidências da execução',{exact:true}).click()
  assert.match(await page.locator('body').innerText(),/TASK_STATE_FAILED/)
  delete state.task.status.run
  delete state.task.deliveryReview
  await page.reload()
  await page.getByText(/não informa se houve chamada ao modelo/).waitFor()
  assert.equal(posts.length,0)
})

test('Kubernetes Case drafts require the two matching unittest job receipts and an accepted delivery', async t => {
  const task = kubernetesTask('Succeeded')
  task.status.plan.adaptation = { memory:'enabled' }
  task.status.evaluation = { verdict:'accepted', by:'operator', comment:'Reviewed.' }
  task.deliveryReview.reviewedDigest = digest
  const {page,posts,state} = await studio(t,task,{capabilities:{proposeCases:true,localMemory:true,caseExport:true}})
  await page.route('**/api/memory',route=>route.fulfill({json:[]}))
  await page.goto(origin+'/#/curation?task=usage')
  await page.getByText('Prepare a Case draft').waitFor()
  for (const change of [
    status => { status.run.toolCalls[0].jobUID = 'other' },
    status => { status.run.toolCalls[0].version = 'candidate' },
    status => { status.run.toolCalls[0].name = 'other-tool' },
    status => { status.run.toolCalls = [] },
    status => status.run.toolCalls.push({ name:'other-tool' }),
    status => status.plan.components.pop(),
    status => status.plan.components.push({ category:'Tool', name:'other-tool' }),
    status => { status.run.kubernetes.jobs[0].uid = status.run.kubernetes.jobs[1].uid },
    status => { status.evaluation.verdict = 'needs-work' },
  ]) {
    state.task = structuredClone(task)
    change(state.task.status)
    await page.reload()
    await page.getByRole('link',{name:'View delivery'}).waitFor()
    assert.equal(await page.locator('.case-draft').count(),0)
    await page.getByText('No draft is available for this delivery.').waitFor()
  }
  assert.equal(posts.length,0)
})
