/* Exercise the built Studio with synthetic managed plans and destination receipts. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const resource = 'hybridteam-ci-report'
const subject = 'system:serviceaccount:engineering:hybridteam-ci-reader'
const destination = 'engineering/' + resource
const record = 'ci-run-4821'
const operation = 'read_ci_report'
const server = { kind: 'RemoteMCPServer', namespace: 'kagent', name: resource, uid: 'server-uid', generation: 3, operation }
const version = '1.0.0'
const executionId = 'ht-example'
const tool = {
  category: 'Tool', name: 'read-ci-report', displayName: 'Read project CI report', version,
  reference: 'k8s://api.kagent.dev/v1alpha3/namespaces/kagent/remotemcpservers/' + resource,
  settings: { operation, destination, requiredGrant: 'ci-read-grant' },
}
const grant = {
  category: 'Permission', name: 'ci-read-grant', displayName: 'Read one CI report', version,
  settings: { subject, namespace: 'engineering', resource: 'configmaps', resourceName: resource, verb: 'get' },
}
const source = { category: 'KnowledgeSource', name: 'project-ci-report', version,
  settings: { record, resource: destination, key: 'report' } }
const planned = {
  metadata: { name: 'ci', uid: 'fixture', generation: 1, resourceVersion: '7' },
  spec: { request: 'Summarize the latest CI report', requestedBy: 'developer', requirements: { source: 'project', record },
    brief: { outcome: 'Summarize the check', context: 'CI', constraints: 'Read only', acceptance: 'Name the check and outcome.' } },
  status: { phase: 'Planned', observedGeneration: 1, plan: { agent: 'ci-summarizer', ready: true,
    source: 'project', components: [source, tool, grant], runtimeBinding: { bindings: [server] }, destinationAccess: {
      method: 'LocalSubjectAccessReview', subject, resource, read: true, write: false,
      verbs: { get: true, patch: false, update: false, delete: false },
    } } },
}

function completed() {
  const task = structuredClone(planned)
  const proof = { receiptId: 'read-1', toolCallId: 'call-1', identity: subject, namespace: 'engineering',
    resource, resourceVersion: '42', uid: 'resource-uid', modelChoice: { executionId, mode: 'native' } }
  const sha256 = 'd'.repeat(64)
  Object.assign(task.status, { phase: 'Succeeded', executionId, effectStatus: 'receipt-recorded',
    run: { executionId, result: 'Build passed', checks: [], bindings: [{ ...server }], toolCalls: [{ id: 'call-1', name: operation }],
      evidence: [
        { ...proof, operation, outcome: 'Allowed', httpStatus: 200, sha256 },
        { ...proof, operation: 'PATCH dry-run', outcome: 'Denied', httpStatus: 403, unchanged: true },
        { ...proof, operation: 'GET outside grant', resource: resource + '-restricted', outcome: 'Denied', httpStatus: 403 },
      ] } })
  task.deliveryReview = { profiles: ['ci'], criteria: [], expected: [], items: [], proposals: [], digest: 'c'.repeat(64),
    inputs: [{ label: 'Project CI report', role: 'read', entry: source.name, version, call: proof.toolCallId,
      receipt: proof.receiptId, uid: proof.uid, sha256 }] }
  return task
}

async function studio(t) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  t.after(() => browser.close())
  const page = await browser.newPage({ viewport: { width: 1440, height: 1040 }, locale: 'en-US' })
  page.setDefaultTimeout(4000)
  const session = { owner: 'developer', display: 'Developer', readTasks: true, projectName: 'Engineering',
    namespace: 'engineering', rancher: 'https://rancher.test' }
  const errors = []
  let task
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', route => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin === origin && request.method() === 'GET') {
      const key = url.pathname
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json: session })
      if (key === '/api/catalog') return route.fulfill({ json: [] })
      if (key === '/api/tasks/ci') return route.fulfill({ json: task })
    }
    errors.push(request.method() + ' ' + url.pathname)
    return route.abort()
  })
  t.after(() => assert.deepEqual(errors, []))
  const panel = page.locator('.task-tools')
  async function open(next) {
    task = next
    if (page.url().startsWith(origin)) await page.reload()
    else await page.goto(origin + '/#/task/ci')
    await page.locator('.detail-side .config').waitFor()
  }
  async function capture(name) {
    assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth), 'tool panel must fit the viewport')
    if (process.env.HT_TASK_TOOLS_CAPTURE)
      await panel.screenshot({ path: path.join(process.env.HT_TASK_TOOLS_CAPTURE, name + '.png') })
  }
  return { page, session, panel, open, capture }
}

test('planned permissions, named gateways and blocked reviews stay separate from use', async t => {
  const { page, session, panel, open, capture } = await studio(t)
  await open(planned)
  assert.match(await panel.innerText(), /Selected in plan/)
  assert.match(await panel.innerText(), /Generation 3/)
  assert.doesNotMatch(await panel.innerText(), /Same at dispatch|Read confirmed|server-uid/)
  assert.match(await panel.innerText(), /kagent\/hybridteam-ci-report/)
  assert.ok((await panel.innerText()).includes(destination))
  assert.equal(await panel.locator('a[href="#/catalog/read-ci-report"]').count(), 1)
  assert.equal(await panel.locator('a[href="#/catalog/ci-read-grant"]').count(), 1)
  assert.equal((await panel.locator('a[href="#/catalog/project-ci-report"]').innerText()).trim(), record)
  await capture('planned')
  await panel.locator('summary').press('Enter')
  assert.ok((await panel.innerText()).includes(subject))
  assert.ok((await panel.innerText()).includes(server.uid))
  assert.match(await panel.innerText(), /Denied\s+PATCH, UPDATE, DELETE/)
  await page.getByRole('button', { name: 'Português' }).click()
  await page.setViewportSize({ width: 390, height: 844 })
  assert.match(await panel.innerText(), /Selecionada no plano/)
  await capture('plano-pt')
  const other = structuredClone(planned)
  delete other.status.plan.runtimeBinding
  delete other.status.plan.components[1].reference
  other.status.plan.components.pop()
  other.status.plan.components[1].settings.gateway = 'catalog-gateway'
  await open(other)
  assert.equal(await panel.locator('a[href="#/catalog/catalog-gateway"]').count(), 1)
  assert.match(await panel.innerText(), /Ausente no plano/)
  assert.doesNotMatch(await panel.innerText(), /Permitido|Leitura confirmada/)
  const stale = structuredClone(planned)
  stale.status.plan.destinationAccess.subject = 'other'
  await open(stale)
  await panel.locator('summary').press('Enter')
  assert.match(await panel.innerText(), /verificação de acesso correspondente/)
  assert.doesNotMatch(await panel.innerText(), /Permitido|LocalSubjectAccessReview/)
  const blocked = structuredClone(planned)
  blocked.status.phase = 'Blocked'
  blocked.status.plan.ready = false
  blocked.status.plan.components = []
  blocked.status.plan.destinationAccess.verbs = { get: false, patch: false, update: true, delete: null }
  await open(blocked)
  assert.match(await panel.innerText(), /Nenhuma ferramenta selecionada/)
  assert.match(await panel.innerText(), /Permitido\s+UPDATE\s+Negado\s+GET, PATCH\s+Sem confirmação\s+DELETE/)
  await capture('bloqueio-pt')
  blocked.status.plan.source = 'supplied'
  await open(blocked)
  assert.equal(await panel.count(), 0)
  session.codexPilot = true
  await open(planned)
  assert.equal(await panel.count(), 0)
})

test('only a complete, correlated project read and both scope probes confirm use', async t => {
  const { page, panel, open, capture } = await studio(t)
  await open(completed())
  assert.match(await panel.innerText(), /Read confirmed · HTTP 200/)
  assert.match(await panel.innerText(), /Generation 3 · Same at dispatch/)
  assert.match(await panel.innerText(), /403.*simulated PATCH.*GET/)
  assert.doesNotMatch(await panel.innerText(), /[a-f0-9]{64}/)
  await capture('receipt')
  await page.getByRole('button', { name: 'Português' }).click()
  await page.emulateMedia({ colorScheme: 'dark' })
  await page.setViewportSize({ width: 390, height: 844 })
  assert.match(await panel.innerText(), /Leitura confirmada/)
  await capture('recibo-pt')
  // A later failure to extract the outcome cannot undo a confirmed read.
  const failed = completed()
  failed.status.phase = 'Failed'
  failed.status.run.checks = [{ label: 'Reported outcome', passed: false }]
  await open(failed)
  assert.match(await panel.innerText(), /Leitura confirmada/)
  const legacy = completed()
  delete legacy.status.plan.runtimeBinding
  delete legacy.status.run.bindings
  await open(legacy)
  assert.match(await panel.innerText(), /MCP declarado no plano/)
  assert.match(await panel.innerText(), /Leitura confirmada/)
  assert.doesNotMatch(await panel.innerText(), /Conferida no envio|Geração/)
  for (const change of [
    task => { task.status.run.bindings[0].uid = 'replaced' },
    task => { task.status.run.bindings[0].generation++ },
    task => { task.status.run.bindings[0].operation = 'other' },
    task => { task.status.run.bindings[0].namespace = 'other' },
    task => { task.status.run.bindings = [] },
    task => { task.status.plan.components[1].reference += '-other' },
  ]) {
    const task = completed()
    change(task)
    await open(task)
    assert.match(await panel.innerText(), /vínculos do MCP divergem/, String(change))
    assert.doesNotMatch(await panel.innerText(), /Conferida no envio|Leitura confirmada|HTTP 200/, String(change))
  }
  await capture('mcp-divergente-pt')
  for (const change of [
    task => { task.status.executionId = 'other' },
    task => { task.status.effectStatus = 'unknown' },
    task => { task.status.phase = 'Blocked' },
    task => { task.status.run.toolCalls[0].pending = true },
    task => { task.status.run.toolCalls = [] },
    task => { task.status.run.evidence[0].identity = 'other' },
    task => { task.status.run.evidence[1].unchanged = false },
    task => { task.status.run.evidence[2].httpStatus = 200 },
    task => { task.status.run.evidence[2].receiptId = 'other' },
    task => { task.status.run.evidence.pop() },
    task => { task.status.plan.components[1].settings.requiredGrant = 'other' },
    task => { task.deliveryReview.inputs[0].call = 'other' },
    task => { task.deliveryReview.inputs = [] },
    task => { task.deliveryReview.unavailable = true },
    task => { task.spec.requirements.record = 'other' },
  ]) {
    const task = completed()
    change(task)
    await open(task)
    assert.doesNotMatch(await panel.innerText(), /Leitura confirmada|HTTP 200|403/, String(change))
  }
  await capture('sem-confirmacao-pt')
})

test('history shows the planned MCP access and the observed receipt on the relevant steps', async t => {
  const { page, panel, open, capture } = await studio(t)
  await open(completed())
  await page.goto(origin + '/#/task/ci?view=history&step=run')
  const access = page.locator('.trace-detail .task-tools')
  await access.waitFor()
  assert.equal(await panel.count(), 1)
  assert.match(await access.innerText(), /Read confirmed · HTTP 200/)
  await page.locator('a.trace-agent').press('Enter')
  await page.locator('.trace-agent[aria-current]').waitFor()
  assert.match(await access.innerText(), /Generation 3 · Same at dispatch/)
  await page.setViewportSize({ width: 360, height: 820 })
  await capture('task-history-tools')
  await page.locator('a.trace-evidence').click()
  await page.locator('.trace-evidence[aria-current]').waitFor()
  assert.equal(await access.count(), 0)
  assert.equal(await panel.count(), 1)
})
