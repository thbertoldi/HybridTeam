/* Exercise the workstation lab through its two user interfaces using the demo presenter. */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const tls = require('node:tls')
const { createHash, X509Certificate } = require('node:crypto')
const { chromium } = require('../../tests/rancher-ui/node_modules/playwright')
const yaml = require('../../tests/rancher-ui/node_modules/yaml')

process.umask(0o077)
const state = path.join(
  process.env.XDG_DATA_HOME || path.join(os.homedir(), '.local/share'),
  'hackweek-26-agents'
)
const evidence = path.join(state, 'workspace-demo')
const receiptPath = path.join(evidence, 'roundtrip-receipt.json')
const account = JSON.parse(fs.readFileSync(path.join(state, 'factory-demo/presenter.json')))
const cluster = JSON.parse(fs.readFileSync(path.join(state, 'factory-demo/factory-receipt.json'))).clusterId
const namespace = 'hybridteam-demo'
const studio = 'http://127.0.0.1:18471'
const rancher = 'https://127.0.0.1:19443'
const project = yaml.parse(
  fs.readFileSync(path.resolve(__dirname, '../../deploy/ai-factory/aiworkloads/hybridteam-project.yaml'), 'utf8')
)
const { name: blueprintName, version: blueprintVersion } = project.spec.source.blueprint
const expectedBlueprint = `${blueprintName}-${blueprintVersion}`
const demoRequest = 'Review the CI report before release for the Git handoff rehearsal.'
const check = 'handoff-links'
const json = async (response) => {
  assert.ok(response.ok(), 'Project API returned ' + response.status())
  return response.json()
}
const screenshot = (page, file) => page.screenshot({ path: path.join(evidence, file) })
const heading = (page, name) => page.getByRole('heading', { name, exact: true })
const link = (page, name) => page.getByRole('link', { name, exact: true })
const button = (page, name) => page.getByRole('button', { name, exact: true })

async function selectProject(page) {
  const chosen = (ns) =>
    JSON.stringify(window.$nuxt?.$store?.getters?.namespaceFilters) === JSON.stringify(['ns://' + ns])
  const selector = page.getByTestId('namespaces-dropdown')
  await selector.waitFor()
  await page.waitForFunction(
    (id) => window.$nuxt?.$store?.getters?.clusterReady && window.$nuxt.$store.getters.clusterId === id,
    cluster
  )
  if (!(await page.evaluate(chosen, namespace))) {
    await selector.click({ position: { x: 6, y: 8 } })
    const menu = page.getByTestId('namespaces-menu'),
      option = menu.locator('#ns_' + namespace)
    await option.waitFor()
    if ((await option.getAttribute('aria-selected')) !== 'true') await option.click()
    if (await menu.isVisible()) await menu.getByRole('listbox').press('Escape')
  }
  await page.waitForFunction(chosen, namespace)
}

async function openFactory(ctx) {
  const page = await ctx.newPage()
  await page.goto(rancher + '/dashboard/auth/login')
  await page.locator('input[type=password]').fill(account.password)
  await page.locator('input[type=text]:visible').first().fill(account.username)
  await page.getByRole('button', { name: /Log in with Local User/i }).click()
  await page.waitForURL((url) => !url.pathname.includes('/auth/login'))
  const url = rancher + '/dashboard/c/local/suseai/workloads'
  await page.goto(url, { waitUntil: 'domcontentloaded' })
  const row = page.getByRole('row').filter({ hasText: 'hybridteam-project-' + cluster })
  await row.first().waitFor()
  await row.first().getByText('Running', { exact: true }).waitFor()
  const summary = await row.first().innerText()
  assert.ok(summary.split(/\s+/).includes(expectedBlueprint), `Expected installed Blueprint ${expectedBlueprint}`)
  await screenshot(page, '08-factory-workload.png')
  console.log('Rancher login and installed Factory workload verified.')
  return { url, blueprint: expectedBlueprint, summary }
}

async function verifiedPublicKey() {
  const address = new URL(rancher)
  const ca = fs.readFileSync(path.join(state, 'rancher-case-demo/ca.pem'))
  return new Promise((resolve, reject) => {
    const socket = tls.connect(
      { host: address.hostname, port: Number(address.port), ca, rejectUnauthorized: true },
      () => {
        try {
          const certificate = new X509Certificate(socket.getPeerCertificate().raw)
          const publicKey = certificate.publicKey.export({ type: 'spki', format: 'der' })
          resolve(createHash('sha256').update(publicKey).digest('base64'))
        } catch (error) {
          reject(error)
        } finally {
          socket.end()
        }
      }
    )
    socket.setTimeout(10000, () => socket.destroy(new Error('Rancher TLS check timed out.')))
    socket.once('error', reject)
  })
}

async function runRehearsal() {
  const spki = await verifiedPublicKey()
  const browser = await chromium.launch({
    executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH || chromium.executablePath(),
    args: ['--ignore-certificate-errors-spki-list=' + spki],
  })
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 970 } })
  ctx.setDefaultTimeout(45000)
  const api = async (p) => json(await ctx.request.get(studio + '/api/' + p))
  try {
    const factory = await openFactory(ctx)
    const page = await ctx.newPage()
    await page.goto(studio)
    await page.getByLabel('Username').fill(account.username)
    await page.getByLabel('Password').fill(account.password)
    await button(page, 'Sign in').click()
    await heading(page, 'Task studio').waitFor()
    const session = await api('session')
    assert.equal(session.namespace, namespace)
    await page
      .getByRole('link', { name: /Attached CI report reader/ })
      .first()
      .waitFor()
    await screenshot(page, '01-studio.png')
    await link(page, 'Connections').click()
    const source = page.locator('article').filter({ has: heading(page, 'Engineering handoff · demo') })
    if (!(await api('connections')).connections.some((c) => c.name === 'Engineering handoff · demo')) {
      await button(page, 'Add connection').click()
      await page.getByLabel('Connection name').fill('Engineering handoff · demo')
      await page.getByLabel('Provider', { exact: true }).selectOption('lab-git')
      await page.getByLabel('Repository', { exact: true }).selectOption('engineering-handoff')
      await button(page, 'Save connection').click()
    }
    const sync = () =>
      Promise.all([
        page.waitForResponse((r) => r.url().endsWith('/sync') && r.request().method() === 'POST'),
        source.getByRole('button', { name: 'Sync now' }).click(),
      ])
    assert.ok((await sync())[0].ok())
    const sourceRows = () =>
      api('activity').then((rows) => rows.filter((r) => r.connection_name === 'Engineering handoff · demo'))
    const activities = await sourceRows()
    assert.equal(activities.length, 3)
    assert.ok((await sync())[0].ok())
    assert.equal((await sourceRows()).length, activities.length)
    assert.ok(activities.some((a) => a.refs.some((r) => r.task && r.runtimeAgent)))
    await link(page, 'Activity').click()
    await heading(page, 'Review the CI report before release').waitFor()
    await screenshot(page, '02-activity.png')
    const record = activities.find((a) => a.title === 'Review the CI report before release')
    const draft = page.locator('article').filter({ has: heading(page, record.title) })
    await draft.getByRole('link', { name: 'Draft task' }).click()
    await page.waitForFunction(() =>
      document.getElementById('task-request')?.value.includes('Review the CI report')
    )
    await page.getByLabel('What needs doing?').fill(demoRequest)
    await button(page, 'Start a task').click()
    await page.waitForURL('**/#/task/studio-*')
    const name = page.url().split('/').pop()
    const live = () => api('tasks/' + name)
    const end = Date.now() + 540000
    let current
    do {
      current = await live()
      const phase =
        current.metadata.generation === current.status?.observedGeneration ? current.status.phase : 'Updating'
      if (phase === 'Succeeded') break
      if (phase === 'Failed' || phase === 'Blocked') throw Error('Project task is ' + phase)
      if (phase === 'Clarifying') {
        await screenshot(page, '05-elicitation.png')
        await page
          .getByLabel('Your reply')
          .fill(
            'Outcome: Identify the CI check and its outcome.\nContext: I am supplying this synthetic report: check=' +
              check +
              ' result=passed.\nConstraints: Read only. Use the supplied text without external tools.\nAcceptance: Return the check name ' +
              check +
              ' and its observed outcome passed.'
          )
        await button(page, 'Send reply').click()
      } else if (phase === 'AwaitingConfirmation') {
        if (current.status.executorChoices) {
          await page.getByRole('combobox', { name: 'Delivery mode' }).selectOption('report')
        }
        await page.getByLabel('Supplied with the task').check()
        await page.getByLabel('Supplied report', { exact: true }).fill('check=' + check + ' result=passed')
        await button(page, 'Confirm brief & plan').click()
      } else if (phase === 'Planned') await button(page, 'Run in Substrate').click()
      await new Promise((resolve) => setTimeout(resolve, 2100))
    } while (Date.now() < end)
    assert.equal(current.status?.phase, 'Succeeded')
    assert.ok(current.status.run.checks.every((c) => c.passed))
    assert.equal(current.status.run.toolCalls.length, 0)
    assert.equal(current.metadata.annotations['hybridteam.local/source'], record.id)
    await heading(page, 'Execution result').waitFor()
    await screenshot(page, '06-imported-result.png')
    const rancherLink = link(page, 'Open in Rancher')
    const [detail] = await Promise.all([ctx.waitForEvent('page'), rancherLink.click()])
    await selectProject(detail)
    await heading(detail, 'Substrate run').waitFor()
    await detail.locator('.ht-result').getByText(check, { exact: true }).waitFor()
    const direct = await detail.evaluate(
      async ([cluster, ns, name]) => {
        const r = await fetch(
          '/k8s/clusters/' +
            cluster +
            '/apis/hybridteam.local/v1alpha1/namespaces/' +
            ns +
            '/engineeringtasks/' +
            name
        )
        if (!r.ok) throw Error('Rancher task lookup failed: ' + r.status)
        const t = await r.json()
        return { uid: t.metadata.uid, run: t.status.run.taskId }
      },
      [cluster, namespace, name]
    )
    assert.deepEqual(direct, { uid: current.metadata.uid, run: current.status.run.taskId })
    await screenshot(detail, '09-rancher-task.png')
    const [back] = await Promise.all([ctx.waitForEvent('page'), link(detail, 'Open in Task Studio').click()])
    await heading(back, 'Execution result').waitFor()
    assert.equal(back.url(), studio + '/#/task/' + name)
    await link(back, 'Imported activity').click()
    await heading(back, record.title).waitFor()
    assert.equal(await back.locator('article.activity-row').count(), 1)
    await link(back, 'Automations').click()
    const timer = (await api('automations')).find((r) => r.name === 'CI handoff · timer rehearsal')
    assert.ok(timer && !timer.enabled)
    const tick = timer.occurrences.find((o) => o.trigger === 'timer' && o.state === 'Succeeded')
    assert.ok(tick?.task)
    const repeated = await api('tasks/' + tick.task)
    assert.equal(repeated.metadata.annotations['hybridteam.local/automation'], timer.id)
    assert.ok(repeated.status.run.taskId)
    await heading(back, timer.name).waitFor()
    await screenshot(back, '04-automations.png')
    const receipt = {
      observedAt: new Date().toISOString(),
      project: namespace,
      account: session.owner,
      factory,
      source: { id: record.id, commit: record.source_key, itemsAfterSecondSync: activities.length },
      task: {
        name,
        uid: direct.uid,
        phase: current.status.phase,
        elicitationTurns: current.spec.answers.length,
        profile: current.status.plan.agent,
        runtimeAgent: current.status.run.agent,
        components: current.status.plan.components.map((c) => c.name),
        executionId: current.status.executionId,
        substrateTask: direct.run,
        result: current.status.run.result,
        checks: current.status.run.checks,
        toolCalls: current.status.run.toolCalls.length,
      },
      links: {
        studio: page.url(),
        rancher: detail.url(),
        returnedTo: studio + '/#/task/' + name,
        matchedUID: direct.uid,
      },
      timer: {
        enabled: Boolean(timer.enabled),
        trigger: tick.trigger,
        task: tick.task,
        state: tick.state,
        substrateTask: repeated.status.run.taskId,
      },
    }
    const recordJSON = JSON.stringify(receipt, null, 2) + '\n'
    fs.writeFileSync(path.join(evidence, name + '-receipt.json'), recordJSON, { mode: 0o600, flag: 'wx' })
    fs.writeFileSync(receiptPath, recordJSON, { mode: 0o600 })
    console.log('Verified Git → elicitation → execution, both links and paused timer.', name, direct.uid)
  } finally {
    await ctx.request
      .post(studio + '/api/logout', { headers: { origin: studio, 'x-hybridteam-workspace': '1' }, data: {} })
      .catch(() => {})
    await browser.close()
  }
}
runRehearsal().catch((e) => {
  console.error(e.message)
  process.exitCode = 1
})
