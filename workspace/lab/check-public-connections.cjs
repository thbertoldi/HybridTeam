/* Exercise only built assets and in-memory API fixtures, including narrow and dark layouts. */
const { test } = require('node:test')
const assert = require('node:assert/strict')
const path = require('node:path')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))
const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const project = 'thbertoldi/HybridTeam'
const pin = { name: 'github-hybridteam', version: '1.0.0', generation: 1, uid: 'fixture' }
const local = { site: 'github', project, ref: 'main', displayName: 'Local repository', catalogRevision: pin }
const publicSites = ['github', 'gitlab'].map(kind => ({ id: 'public-' + kind, kind,
  name: kind === 'github' ? 'GitHub' : 'GitLab', projects: [], publicReadOnly: true }))

async function setup(t, locale = 'pt-BR') {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const errors = [], posts = []
  t.after(async () => { await browser.close(); assert.deepEqual(errors, []) })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale,
    viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' })
  page.on('pageerror', e => errors.push(e.message))
  page.setDefaultTimeout(3000)
  const session = { codexPilot: true, codexScope: null, publicForges: true, author: true, curate: true,
    readTasks: true, display: 'Operator', projectName: 'HybridTeam · Local pilot', namespace: 'engineering' }
  const sources = { sites: [...publicSites], integrations: [], connections: [] }
  const activity = []
  await page.route('**/*', route => {
    const req = route.request(), url = new URL(req.url()), key = url.pathname.slice(5)
    if (url.origin === origin && req.method() === 'GET') {
      if (url.pathname === '/') return route.fulfill({ path: path.join(dist, 'index.html') })
      if (url.pathname.startsWith('/assets/')) return route.fulfill({ path: path.join(dist, url.pathname) })
      const data = { session, connections: sources, activity }[key]
      if (data) return route.fulfill({ json: data })
    }
    if (url.origin === origin && req.method() === 'POST') {
      const body = req.postDataJSON()
      posts.push({ key, body })
      const c = sources.connections[0]
      if (key === 'connections') {
        const row = { id: 'test', revision: 1, activities: 0, enabled: true, ...body }
        sources.connections.push(row)
        return route.fulfill({ status: 201, json: row })
      }
      if (key === 'connections/test/sync') {
        c.synced = 1798468200
        c.activities = 1
        activity.push({ id: 'a'.repeat(32), project: c.project, site: c.site, connection: c.id, sourceEnabled: true,
          title: 'Keep the review history when a task changes', url: 'https://gitlab.com/team/studio/-/issues/37',
          source_key: '37', refs: [], kind: 'issue', recorded: c.synced, connection_name: c.name })
        return route.fulfill({ json: { read: 1 } })
      }
      if (key === 'connections/test/state') {
        c.enabled = body.enabled
        c.revision++
        return route.fulfill({ json: c })
      }
    }
    errors.push(key)
    return route.abort()
  })
  async function shot(name, width = 1440) {
    await page.setViewportSize({ width, height: width < 600 ? 844 : 900 })
    await page.evaluate(() => document.fonts.ready)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
    if (process.env.HT_CONNECTION_SHOTS) await page.screenshot({
      path: path.join(process.env.HT_CONNECTION_SHOTS, 'depois-' + name + '.png'), fullPage: true })
  }
  const button = name => page.getByRole('button', { name, exact: true })
  const open = async () => {
    await page.goto(origin + '/#/connections')
    await page.locator('#cx-github').waitFor()
  }
  return { page, shot, button, posts, session, sources, open, activity }
}

test('public providers, cancel, save, pause, sync and read-only activity', async t => {
  const { page, shot, button, posts, open } = await setup(t)
  await open()
  assert.equal(await page.locator('.cx-providers button').count(), 6)
  assert.equal(await page.locator('form').count(), 0)
  await shot('conexoes')
  await page.locator('#cx-github').press('Enter')
  await page.getByLabel('Repositório público').fill('https://github.com/octocat/Hello-World')
  await page.getByLabel('Branch (opcional)').fill('main')
  await shot('github')
  await shot('celular', 390)
  await shot('estreito', 320)
  await page.keyboard.press('Escape')
  assert.equal(await page.evaluate(() => document.activeElement.id), 'cx-github')
  for (const kind of ['git', 'gitea', 'forgejo', 'jira']) {
    await page.locator('#cx-' + kind).click()
    await page.getByText('Como conectar', { exact: true }).waitFor()
    assert.equal(await page.locator('form').count(), 0)
    await button('Cancelar').click()
  }
  assert.equal(posts.length, 0)
  await page.locator('#cx-gitlab').click()
  const input = page.getByLabel('Repositório público')
  await input.fill('https://other.example/team/studio')
  assert.ok(await button('Salvar conexão').isDisabled())
  await input.fill('team/studio')
  await page.getByLabel('Branch (opcional)').fill('release/v2')
  await shot('gitlab')
  await button('Salvar conexão').click()
  await button('Sincronizar').waitFor()
  assert.deepEqual(posts[0].body, { project: 'team/studio', site: 'public-gitlab', ref: 'release/v2',
    name: 'GitLab · team/studio · release/v2', catalogRevision: null })
  await shot('salva')
  await page.locator('#cx-gitlab').click()
  assert.equal(await page.locator('form').count(), 0)
  await button('Conectar outra origem no GitLab').click()
  await input.fill('TEAM/STUDIO')
  await button('Ver conexão').click()
  assert.equal(posts.length, 1)
  await button('Pausar').click()
  await button('Retomar').waitFor()
  assert.ok(await button('Sincronizar').isDisabled())
  await button('Retomar').click()
  await button('Sincronizar').click()
  await page.getByText(/Itens lidos/).waitFor()
  await shot('sincronizada')
  assert.equal(await page.locator('.cx a[href="#/activity"]').count(), 0)
  await page.locator('nav a[href="#/activity"]').click()
  await page.locator('.activity-row').waitFor()
  assert.equal(await page.locator('.cx a[href="#/connections"]').count(), 0)
  assert.equal(await page.locator('a[href*="studio?source="], form').count(), 0)
  await shot('atividade')
  await page.emulateMedia({ colorScheme: 'dark' })
  await shot('atividade-escura', 390)
  assert.equal(posts.length, 4)
})

test('only the pinned local row is eligible, even for identical public issue keys', async t => {
  const { page, shot, button, posts, open, session, sources, activity } = await setup(t, 'en-US')
  session.codexScope = { project, kind: 'issue', key: '37' }
  sources.sites = [{ id: 'github', kind: 'github', name: 'GitHub', projects: [project] }]
  sources.integrations = [local]
  await open()
  await shot('piloto')
  await page.locator('#cx-github').click()
  await page.getByText('Inspect revision').waitFor()
  await shot('revisao')
  await button('Save connection').click()
  await button('Sync now').waitFor()
  assert.deepEqual(posts[0].body.catalogRevision, pin)
  const row = { id: 'a'.repeat(32), project, kind: 'issue', source_key: '37', title: 'Review', refs: [],
    connection: 'test', site: 'github', sourceEnabled: true }
  activity.push(row, { ...row, id: 'b'.repeat(32), site: 'public-github', connection: 'other' })
  await page.goto(origin + '/#/activity')
  await page.getByText('Selected for this pilot', { exact: true }).waitFor()
  assert.equal(await page.getByRole('link', { name: 'Draft task' }).count(), 1)
  await shot('atividade-piloto', 320)
})

test('managed Jira preserves the approved project, blocks stale revisions and hides controls for readers', async t => {
  const { page, shot, button, posts, open, session, sources } = await setup(t)
  Object.assign(session, { codexPilot: false, publicForges: false })
  sources.sites = [{ id: 'tickets', kind: 'jira', name: 'Jira Cloud', projects: ['ENG'] }]
  sources.integrations = [{ site: 'tickets', project: 'ENG', ref: '', displayName: 'Engineering',
    catalogRevision: { ...pin, name: 'eng-work' } }]
  await open()
  await page.locator('#cx-jira').click()
  await page.getByText('ENG', { exact: true }).waitFor()
  assert.equal(await page.getByLabel(/Branch/).count(), 0)
  await button('Salvar conexão').click()
  await button('Sincronizar').waitFor()
  assert.deepEqual(posts[0].body.catalogRevision, sources.integrations[0].catalogRevision)
  sources.integrations[0].catalogRevision.generation++
  await page.reload()
  await page.getByText('Revisão necessária').waitFor()
  assert.ok(await button('Sincronizar').isDisabled())
  await shot('jira-revisao', 1024)
  session.curate = false
  await page.reload()
  await page.getByText('Revisão necessária').waitFor()
  assert.equal(await button('Sincronizar').count(), 0)
  assert.equal(posts.length, 1)
})
