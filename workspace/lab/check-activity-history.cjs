/* Navigate in both directions using only the local build and synthetic Studio responses. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))
const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const host = 'https://studio.test'
const project = 'example/project'
const connection = { id: 'approved', site: 'github', project, catalogRevision: { name: 'github-hybridteam' } }
const item = { connection: connection.id, site: connection.site, connection_name: 'Example', id: 'a'.repeat(32),
  kind: 'commit', source_key: 'b'.repeat(40), title: 'Retain zero counts', sourceEnabled: true,
  sourceRevision: 'c'.repeat(64), refs: [], url: 'https://github.com/' + project + '/commit/' + 'b'.repeat(40) }

function fixtures(pilot) {
  const tasks = [
    { name: 'current', phase: 'Clarifying', current: true },
    { name: 'previous', phase: 'Clarifying', current: false },
  ]
  const links = pilot ? { localTasks: tasks, project } : {
    tasks: [...tasks.map(task => ({ ...task, binding: 'studio' })),
      { name: 'legacy', phase: 'Processing', binding: 'annotations', current: null }],
  }
  return [
    { ...item, ...links },
    { ...item, id: 'e'.repeat(32), kind: 'issue', source_key: '42', title: 'Unassigned', url: '' },
    { ...item, id: 'f'.repeat(32), kind: 'issue', source_key: '43', title: 'Run reference only', url: '',
      refs: [{ id: 'demo-run', task: 'mentioned', agent: 'reviewer' }] },
  ]
}

function task(name) {
  const current = name === 'current'
  const revision = current ? item.sourceRevision : 'd'.repeat(64)
  return {
    metadata: { name, uid: name + '-uid', generation: 1, resourceVersion: '1',
      annotations: { 'hybridteam.local/source': item.id, 'hybridteam.local/connection': item.connection,
        'hybridteam.local/source-revision': revision } },
    spec: { request: 'Show the count', requestedBy: 'developer' },
    status: { phase: 'Clarifying', observedGeneration: 1, question: { id: 'q1', text: 'Which count?' } },
    provenance: { state: current ? 'current' : 'changed', binding: 'studio', enabled: true,
      source: { id: item.id, project, provider: 'github', key: item.source_key, url: item.url, kind: item.kind,
        revision, title: current ? item.title : 'Original title' } },
  }
}

for (const locale of ['pt-BR', 'en-US']) for (const pilot of [true, false]) {
  const label = (pilot ? 'pilot-' : 'managed-') + locale
  test(label + ' connects the activity, task and history without inferring origins from run IDs', async t => {
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
    const page = await browser.newPage({ locale, offline: true, serviceWorkers: 'block',
      viewport: { width: locale === 'pt-BR' ? 320 : 1390, height: 920 } })
    const pt = locale === 'pt-BR'
    const session = { owner: 'developer', display: 'Developer', author: true, readTasks: true, editTasks: true,
      namespace: 'engineering', projectName: 'Example', rancher: 'https://rancher.test', codexPilot: pilot,
      codexScope: pilot ? { kind: item.kind, key: item.source_key, project } : null }
    const events = fixtures(pilot)
    const errors = []
    t.after(async () => {
      await browser.close()
      assert.deepEqual(errors, [])
    })
    page.setDefaultTimeout(4000)
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => {
      const request = route.request(), url = new URL(request.url()), key = url.pathname + url.search
      if (url.origin === host && request.method() === 'GET') {
        if (key === '/' || key.startsWith('/assets/'))
          return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
        const responses = {
          '/api/session': session, '/api/connections': { connections: [connection] }, '/api/catalog': [],
          '/api/activity': events, ['/api/activity?item=' + item.id]: [events[0]],
          '/api/tasks/current': task('current'), '/api/tasks/previous': task('previous'),
        }
        if (Object.hasOwn(responses, key)) return route.fulfill({ json: responses[key] })
      }
      errors.push(request.method() + ' ' + key)
      return route.abort()
    })
    await page.goto(host + '/#/activity')
    const listing = page.locator('.activity-row')
    const source = listing.filter({ hasText: item.title })
    const linked = source.locator('.cx-activity-task')
    const draft = pt ? 'Criar rascunho' : 'Draft task'
    await linked.first().waitFor()
    assert.equal(await linked.count(), pilot ? 2 : 3)
    assert.match(await linked.first().innerText(), pt ? /Revisão atual/ : /Current import revision/)
    assert.match(await linked.nth(1).innerText(), pt ? /Revisão anterior/ : /Earlier import revision/)
    if (!pilot) assert.match(await linked.last().innerText(), pt ? /Revisão não registrada/ : /Revision not recorded/)
    assert.doesNotMatch(await source.innerText(), /[a-f0-9]{32}/)
    assert.equal(await source.getByRole('link', { name: draft }).getAttribute('href'), '#/studio?source=' + item.id)
    assert.equal(await source.locator('a[target="_blank"]').getAttribute('href'), item.url)
    const standalone = listing.filter({ hasText: 'Unassigned' })
    assert.equal(await standalone.locator('a[href^="#/task/"]').count(), 0)
    assert.equal(await standalone.getByRole('link', { name: draft }).count(), pilot ? 0 : 1)
    const reference = listing.filter({ hasText: 'Run reference only' })
    assert.equal(await reference.locator('a[href="#/task/mentioned"]').count(), 1)
    assert.equal(await reference.locator('a[href="#/catalog/reviewer"]').count(), 1)
    assert.equal(await reference.locator('a[href*="view=history"]').count(), 0)
    await page.evaluate(() => document.fonts.ready)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    assert.ok(await linked.evaluateAll(rows => rows.every(row => row.scrollWidth <= row.clientWidth)))
    if (process.env.HT_ACTIVITY_SHOTS)
      await source.screenshot({ path: path.join(process.env.HT_ACTIVITY_SHOTS, label + '.png') })

    const filter = page.locator('.cx-tools select')
    await filter.selectOption('linked')
    assert.equal(await listing.count(), 1)
    assert.equal(await reference.count(), 1)
    await filter.selectOption('tasks')
    assert.equal(await listing.count(), 1)
    assert.equal(await source.count(), 1)
    for (const [i, name] of ['current', 'previous'].entries()) {
      const normal = '#/task/' + name, history = normal + '?view=history&step=origin'
      const pair = linked.nth(i).getByRole('link')
      assert.equal(await pair.first().getAttribute('href'), normal)
      assert.equal(await pair.last().getAttribute('href'), history)
      await pair.last().press('Enter')
      await page.waitForURL(host + '/' + history)
      const panel = page.getByRole('region', { name: pt ? 'Histórico da tarefa' : 'Task history' })
      await panel.waitFor()
      assert.equal(await panel.locator('a[aria-current="step"]').getAttribute('href'), history)
      assert.equal(await panel.locator('.trace-banner h4').innerText(), i ? 'Original title' : item.title)
      await panel.getByRole('link', { name: pt ? 'Importação atual' : 'Current import', exact: true }).click()
      await page.waitForURL(host + '/#/activity?item=' + item.id)
      await linked.first().waitFor()
      assert.equal(await listing.count(), 1)
    }
    events[0].sourceEnabled = false
    await page.reload()
    await linked.first().waitFor()
    assert.equal(await source.getByRole('link', { name: draft }).count(), 0)
    await linked.first().getByRole('link').first().click()
    await page.waitForURL(host + '/#/task/current')
    await page.getByRole('heading', { name: 'Show the count', exact: true }).waitFor()
    assert.equal(await page.locator('.trace').count(), 0)
  })
}
