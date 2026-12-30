/* Exercise the built Studio with an offline task and in-memory evidence responses. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const digest = n => n.toString(16).padStart(64, '0')
const note = 'Local run · Chromium, 540 × 190'
const button = (scope, name) => scope.getByRole('button', { name, exact: true })

async function setup(t, { locale = 'en-US', pilot = true, conflict = false } = {}) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const context = await browser.newContext({ offline: true, serviceWorkers: 'block', locale, viewport: { width: 1366, height: 940 } })
  const page = await context.newPage()
  page.setDefaultTimeout(4000)
  const errors = [], uploads = [], images = new Map()
  page.on('pageerror', error => errors.push(error.message))
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  const session = { codexPilot: pilot, owner: 'owner', display: 'Owner', readTasks: true, editTasks: true, projectName: 'Example' }
  const report = { digest: digest(1), limit: 12, inputs: [], profiles: ['ui'], proposals: [], items: [], labTarget: digest(42),
    criteria: [
      { id: 'C1', text: 'Confirm the label stays visible in the search results.', expected: ['screenshots', 'test'], topics: ['ui'] },
      { id: 'C2', text: 'Compare the search latency with the baseline.', expected: ['measurement'], topics: ['performance'] },
    ] }
  const task = {
    metadata: { name: 'demo', uid: 'task-id', resourceVersion: '1', generation: 1, annotations: {} },
    spec: { requestedBy: 'owner', request: 'Keep the label in search results' },
    status: { phase: 'Succeeded', observedGeneration: 1, executionId: 'run-1', plan: { components: [] },
      run: { executionId: 'run-1', result: 'Updated the search results.', checks: [], codeChange: { changedFiles: ['search.py'] } } },
    deliveryReview: report,
  }
  await page.route('**/*', route => {
    const req = route.request(), url = new URL(req.url()), key = url.pathname + url.search
    if (url.origin === origin && req.method() === 'GET') {
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json: session })
      if (key === '/api/catalog') return route.fulfill({ json: [] })
      if (key === '/api/tasks/demo') return route.fulfill({ json: task })
      if (images.has(key)) return route.fulfill({ contentType: 'image/png', body: images.get(key) })
    }
    if (url.origin === origin && req.method() === 'POST' && key === '/api/tasks/demo/evidence') {
      const payload = req.postDataJSON()
      uploads.push(payload)
      const { uid, revision, digest: seen, ...item } = structuredClone(payload)
      if (conflict) report.digest = digest(99)
      if (uid !== task.metadata.uid || revision !== task.metadata.resourceVersion || seen !== report.digest)
        return route.fulfill({ status: 409, json: { detail: 'Stale review' } })
      task.metadata.resourceVersion = String(Number(revision) + 1)
      report.digest = digest(Number(revision) + 1)
      item.id = digest(100 + uploads.length)
      if (item.content.kind === 'screenshots') {
        for (const side of ['before', 'after']) {
          images.set(key + '/' + item.id + '/' + side, Buffer.from(item.content[side], 'base64'))
          item.content[side] = { width: 540, height: 190 }
        }
      }
      report.items.push({ ...item, by: 'owner', at: 1780623900 })
      return route.fulfill({ json: task })
    }
    errors.push(req.method() + ' ' + req.url())
    return route.abort()
  })
  const rail = page.locator('.criterion-evidence')
  const dialog = page.locator('.criterion-window')
  const add = rail.locator('.attach')
  const inspect = rail.locator('.inspect')
  const open = async () => {
    if (page.url().startsWith(origin)) await page.reload()
    else await page.goto(origin + '/#/task/demo')
    await page.locator(pilot ? '.review-desk' : '.delivery').first().waitFor()
  }
  async function capture(name, element) {
    await page.evaluate(() => document.fonts.ready)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
    assert.ok(await element.evaluate(el => el.scrollWidth <= el.clientWidth), name)
    if (process.env.HT_CRITERION_SHOTS)
      await element.screenshot({ path: path.join(process.env.HT_CRITERION_SHOTS, name + '.png'), animations: 'disabled' })
  }
  async function start(kind, title) {
    await add.press('Enter')
    const select = dialog.locator('select')
    await select.waitFor()
    assert.ok(await select.evaluate(el => document.activeElement === el))
    assert.equal(await dialog.locator('option[value="lab"]').count(), 0)
    if (kind) await select.selectOption(kind)
    await dialog.getByLabel('Title', { exact: true }).fill(title)
    await dialog.getByLabel('Source and conditions').fill(note)
  }
  async function save(count) {
    await button(dialog, 'Attach evidence').click()
    await dialog.waitFor({ state: 'hidden' })
    await inspect.filter({ hasText: count + ' attachment' }).waitFor()
  }
  return { page, session, task, report, uploads, open, capture, rail, dialog, add, inspect, start, save }
}

test('pilot records a pair of PNGs, compares them and restores keyboard focus through both dialogs', async t => {
  const { page, uploads, open, capture, dialog, inspect, start, save } = await setup(t)
  await open()
  await capture('criterion-en', page.locator('.criterion-box'))
  await start(null, 'Search results')
  assert.equal(await dialog.getByLabel('Evidence type').inputValue(), 'screenshots')
  const fixture = await page.context().newPage()
  await fixture.setViewportSize({ width: 540, height: 190 })
  for (const side of ['Before', 'After']) {
    await fixture.setContent('<main style="font:20px sans-serif;padding:12px"><b>Search results</b><hr>Clear request' +
      (side === 'After' ? ' <mark style="background:#ccf9df;padding:5px;border-radius:5px">Ready</mark>' : '') + '</main>')
    await dialog.getByLabel(side + ' image').setInputFiles({
      name: side + '.png', mimeType: 'image/png', buffer: await fixture.screenshot(),
    })
  }
  await fixture.close()
  await capture('attach-en', dialog)
  await save(1)
  const { content, ...fields } = uploads[0]
  assert.deepEqual(fields, { uid: 'task-id', revision: '1', digest: digest(1), criterion: 'C1', title: 'Search results', note })
  assert.equal(content.kind, 'screenshots')
  assert.notEqual(content.before, content.after)
  await inspect.press('Enter')
  await page.waitForFunction(() => [...document.querySelectorAll('.ev-shot img')].filter(i => i.naturalWidth === 540).length === 2)
  await capture('inspect-en', dialog)
  const after = button(dialog, 'Enlarge after capture of Search results')
  await after.press('Enter')
  const gallery = page.getByRole('dialog', { name: 'Delivery captures' })
  await button(gallery, 'Actual size').click()
  await page.keyboard.press('ArrowLeft')
  assert.equal(await gallery.locator('img').getAttribute('alt'), 'Search results · before')
  await page.keyboard.press('Escape')
  assert.ok(await after.evaluate(el => document.activeElement === el))
  await page.keyboard.press('Escape')
  assert.ok(await inspect.evaluate(el => document.activeElement === el))
  await page.getByRole('button', { name: 'Português' }).click()
  await page.setViewportSize({ width: 360, height: 780 })
  await inspect.click()
  await capture('inspect-pt-mobile', dialog)
  await button(dialog, 'Ampliar captura (Antes) de Search results').click()
  const mobile = page.getByRole('dialog', { name: 'Capturas da entrega' })
  await button(mobile, 'Depois').click()
  assert.equal(await mobile.locator('img').getAttribute('alt'), 'Search results · Depois')
  await capture('image-pt-mobile', mobile)
  await button(mobile, 'Fechar').click()
  await button(dialog, 'Fechar').click()
})

test('test, ordered flow and numeric measurement stay on the right criterion through refresh and closing review', async t => {
  const { page, task, uploads, open, capture, dialog, add, inspect, start, save } = await setup(t)
  await open()
  await start('test', 'Search check')
  await dialog.getByLabel('Expected result').fill('Ready')
  await dialog.getByLabel('Observed result').fill('<b>Ready</b>')
  await save(1)
  assert.ok(await inspect.evaluate(el => document.activeElement === el))
  await start('flow', 'Request path')
  await dialog.getByLabel(/Steps in order/).fill('Client')
  await button(dialog, 'Attach evidence').click()
  await dialog.getByRole('alert').waitFor()
  assert.equal(uploads.length, 1)
  await dialog.getByLabel(/Steps in order/).fill('Client\n\nAPI\n  Search  ')
  await save(2)
  await inspect.click()
  assert.deepEqual(await dialog.locator('.ev-flow li').allTextContents(), ['Step 1Client', 'Step 2API', 'Step 3Search'])
  await button(dialog, 'Previous attachment').click()
  assert.equal(await dialog.locator('.ev-pair p').last().innerText(), '<b>Ready</b>')
  assert.equal(await dialog.locator('.ev-pair b').count(), 0)
  await capture('test-en', dialog)
  await dialog.getByLabel('Choose attachment').selectOption({ index: 1 })
  await capture('flow-en', dialog)
  await button(dialog, 'Close').click()
  await button(page, 'Test results · Attachment').click()
  await dialog.getByRole('article', { name: 'Search check' }).waitFor()
  await button(dialog, 'Close').click()
  await button(page, 'Next criterion').click()
  assert.equal(await inspect.count(), 0)
  await start(null, 'Search latency')
  assert.equal(await dialog.getByLabel('Evidence type').inputValue(), 'measurement')
  await dialog.getByLabel('Before', { exact: true }).fill('225')
  await dialog.getByLabel('After', { exact: true }).fill('0')
  await dialog.getByLabel('Unit').fill('ms')
  await save(1)
  assert.equal(uploads[2].criterion, 'C2')
  assert.deepEqual(uploads[2].content, { kind: 'measurement', before: 225, after: 0, unit: 'ms' })
  await inspect.click()
  await dialog.getByText('Change · -225 ms').waitFor()
  assert.equal(await dialog.locator('.attachment-nav').count(), 0)
  await capture('measurement-en', dialog)
  await button(dialog, 'Close').click()
  task.spec.evaluation = task.status.evaluation = { verdict: 'accepted', comment: 'OK' }
  await open()
  assert.equal(await add.count(), 0)
  await inspect.click()
  await dialog.getByRole('list', { name: 'Flow diagram' }).waitFor()
  assert.equal(uploads.length, 3)
})

test('mobile PT links are checked before upload and after reload, and open only at the reader’s request', async t => {
  const { page, report, uploads, open, capture, dialog, add, inspect } = await setup(t, { locale: 'pt-BR' })
  await page.setViewportSize({ width: 360, height: 800 })
  await open()
  const sha = 'a'.repeat(40)
  const links = [
    ['github-commit', 'Commit no GitHub', 'https://github.com/example/project/commit/' + sha],
    ['gitlab-commit', 'Commit no GitLab', 'https://gitlab.com/example/project/-/commit/' + sha],
    ['gitlab-issue', 'Issue no GitLab', 'https://gitlab.com/example/project/-/issues/42'],
  ]
  for (const [i, [kind, label, url]] of links.entries()) {
    await add.click()
    await dialog.getByLabel('Tipo de evidência').selectOption(kind)
    await dialog.getByLabel('Título').fill('Revisão · ' + label)
    await dialog.getByLabel('Origem e condições').fill('Revisão do filtro de busca.')
    const input = dialog.getByLabel('URL · ' + label)
    await input.fill(url + '?ref=example')
    await input.press('Enter')
    await dialog.getByRole('alert').waitFor()
    assert.equal(await input.getAttribute('aria-invalid'), 'true')
    assert.equal(uploads.length, i)
    await input.fill(url)
    if (!i) await capture('commit-pt-mobile', dialog)
    await button(dialog, 'Anexar evidência').click()
    await inspect.filter({ hasText: (i + 1) + ' anexo' }).waitFor()
    await inspect.click()
    const link = dialog.getByRole('link')
    assert.equal(await link.getAttribute('href'), url)
    assert.equal(await link.getAttribute('target'), '_blank')
    assert.equal(await link.getAttribute('rel'), 'noopener noreferrer')
    assert.equal(await link.getAttribute('referrerpolicy'), 'no-referrer')
    assert.match(await dialog.innerText(), /Link do responsável · sem verificação/)
    if (i === 2) {
      await capture('link-pt-mobile', dialog)
      // Route the initial popup request locally, too.
      await page.context().route(url, route => route.fulfill({ body: 'Offline fixture' }), { times: 1 })
      const [popup] = await Promise.all([page.waitForEvent('popup'), link.click()])
      assert.equal(popup.url(), url)
      await popup.close()
    }
    await button(dialog, 'Fechar').click()
  }
  assert.deepEqual(uploads.map(row => row.content), links.map(([kind, , url]) => ({ kind, url })))
  report.items.at(-1).content.url = 'https://other.invalid/42'
  await open()
  await inspect.click()
  await dialog.getByText('A URL salva não corresponde ao tipo de evidência selecionado.').waitFor()
  assert.equal(await dialog.getByRole('link').count(), 0)
})

test('an evidence conflict retains the draft, blocks stale retries and respects read-only and execution limits', async t => {
  const { task, report, session, uploads, open, dialog, add, start } = await setup(t, { conflict: true })
  await open()
  await start('test', 'Concurrency')
  await dialog.getByLabel('Expected result').fill('Before')
  await dialog.getByLabel('Observed result').fill('After')
  await button(dialog, 'Attach evidence').click()
  await dialog.getByText(/The evidence changed/).waitFor()
  assert.equal(await dialog.getByLabel('Title', { exact: true }).inputValue(), 'Concurrency')
  assert.ok(await button(dialog, 'Attach evidence').isDisabled())
  await button(dialog, 'Cancel').click()
  report.limit = 0
  await open()
  assert.equal(await add.count(), 0)
  session.editTasks = false
  report.limit = 12
  await open()
  assert.equal(await add.count(), 0)
  session.editTasks = true
  task.status.run.executionId = 'different'
  await open()
  assert.equal(await add.count(), 0)
  assert.equal(uploads.length, 1)
})

test('managed review keeps its lab option and uses the same form and link renderer in English', async t => {
  const { open, page, uploads } = await setup(t, { pilot: false })
  await open()
  const review = page.locator('.delivery').first()
  await review.getByRole('button', { name: /^Criterion attachments/ }).click()
  await button(review, 'Add evidence').click()
  const select = review.getByLabel('Evidence type')
  await select.selectOption('lab')
  await review.getByLabel('Studio lab scenario').waitFor()
  await select.selectOption('pull-request')
  await review.getByLabel('Title', { exact: true }).fill('Change')
  await review.getByLabel('Source and conditions').fill(note)
  const url = 'https://github.com/example/project/pull/42'
  await review.getByLabel('GitHub pull request URL').fill(url)
  await button(review, 'Attach evidence').click()
  assert.equal(await review.locator('.ev-pr').getAttribute('href'), url)
  assert.equal(uploads.length, 1)
})

test('history opens the requested attachment on another criterion, even if a later item exists', async t => {
  const { page, task, report, open, capture, dialog, inspect, add, uploads } = await setup(t)
  const common = { criterion: 'C2', by: 'owner', at: 1780623900, note }
  report.items = [
    { ...common, id: digest(10), title: 'First sample', content: { kind: 'measurement', unit: 'ms', before: 32, after: 16 } },
    { ...common, id: digest(11), title: 'Second sample', content: { kind: 'measurement', unit: 'ms', before: 43, after: 30 } },
  ]
  await open()
  await button(page, 'Trace this criterion').press('Enter')
  const history = page.locator('.trace')
  await history.getByRole('article', { name: 'Evidence' }).waitFor()
  await history.getByRole('combobox', { name: 'Criterion' }).selectOption('C2')
  await history.getByRole('button', { name: /First sample/ }).press('Enter')
  await dialog.getByRole('article', { name: 'First sample' }).waitFor()
  await dialog.getByText('Change · -16 ms').waitFor()
  await button(dialog, 'Next attachment').click()
  await dialog.getByText('Change · -13 ms').waitFor()
  await page.keyboard.press('Escape')
  assert.ok(await inspect.evaluate(el => document.activeElement === el))
  assert.equal(await button(page, 'C2').getAttribute('aria-current'), 'step')
  await page.setViewportSize({ width: 320, height: 750 })
  await capture('criterion-narrow', page.locator('.criterion-box'))
  task.status.executionId = 'other'
  await open()
  await button(page, 'Next criterion').click()
  assert.equal(await add.count(), 0)
  assert.equal(await inspect.count(), 0)
  assert.deepEqual(uploads, [])
})

function fileReceipt(task, provider = 'github') {
  const project = provider === 'github' ? 'owner/project' : 'group/nested/project'
  const link = 'https://' + provider + '.com/' + project + (provider === 'github' ? '/' : '/-/')
  // The activity that triggered intake can differ from the version that supplied the file.
  const key = 'a'.repeat(40), baseCommit = 'b'.repeat(40), revision = digest(3)
  const file = { path: 'src/search results.py', sha256: digest(4) }
  const source = { provider, project, kind: 'commit', key, url: link + 'commit/' + key, revision, title: 'Old title' }
  task.provenance = { state: 'changed', binding: 'studio', source }
  Object.assign(task.status.plan, { origin: { project, revision }, baseCommit, sourceFiles: [file] })
  task.status.run.codeChange = { baseCommit, changedFiles: [file.path] }
  task.status.run.inputDigests = { files: { [file.path]: file.sha256 } }
  task.deliveryReview.inputs = [{ role: 'sent', label: file.path, sha256: file.sha256,
    sourceFile: { path: file.path, commit: baseCommit } }]
  return { source, original: link + 'blob/' + baseCommit + '/src/search%20results.py' }
}

for (const provider of ['github', 'gitlab']) {
  test(provider + ' keeps the intake link, original file and criterion distinct across history navigation', async t => {
    const { page, task, capture, uploads } = await setup(t, { locale: 'pt-BR' })
    const { source, original } = fileReceipt(task, provider)
    await page.setViewportSize({ width: 360, height: 780 })
    await page.emulateMedia({ colorScheme: 'dark' })
    const url = origin + '/#/task/demo?view=history&step=evidence&criterion=C2'
    await page.goto(url)
    const history = page.locator('.trace'), detail = page.locator('.trace-detail')
    await detail.waitFor()
    assert.equal(await history.locator('.trace-nav a').count(), 6)
    assert.equal(await page.locator('.origin-badge').getAttribute('href'), source.url)
    for (const current of ['.trace-nav [aria-current="step"]', '.trace-overview [aria-current="true"]'])
      assert.equal(await history.locator(current).getAttribute('href'), url.slice(origin.length + 1))
    assert.match(await detail.innerText(), /Compare the search latency/)
    const file = detail.getByRole('link', { name: /Arquivo original/ })
    assert.equal(await file.getAttribute('href'), original)
    assert.equal(await file.getAttribute('target'), '_blank')
    assert.match(await file.getAttribute('rel'), /noreferrer/)
    await capture(provider + '-history-mobile', history)
    await button(history, 'Link desta etapa').press('Enter')
    assert.equal(await history.locator('input:focus').inputValue(), url)
    await history.locator('.trace-nav .trace-origin').press('Enter')
    await history.locator('.trace-heading h3:focus').waitFor()
    assert.match(await detail.locator('.trace-warn').innerText(), /mudou/)
    assert.equal(await detail.locator('a[target="_blank"]').getAttribute('href'), source.url)
    await page.goBack()
    await detail.locator('.trace-callout').waitFor()
    await button(page, 'Resultado').click()
    assert.equal(await page.locator('.criterion-track [aria-current]').getAttribute('aria-label'), 'C2')
    assert.equal(await page.locator('.desk-file a').getAttribute('href'), original)
    assert.deepEqual(uploads, [])
  })
}

test('missing provenance, plan mismatches and stale reviews never imply a verified source or acceptance', async t => {
  const { page, task, report } = await setup(t)
  const { source } = fileReceipt(task)
  const url = origin + '/#/task/demo?view=history&step=evidence&criterion=C1'
  const history = page.locator('.trace')
  async function noFile(cause) {
    await page.reload()
    await history.locator('.trace-callout').waitFor()
    assert.equal(await history.locator('a[target="_blank"]').count(), 0, cause)
  }
  await page.goto(url)
  await history.locator('a[target="_blank"]').waitFor()
  report.inputs[0].role = 'mismatch'
  await noFile('wrong contents')
  report.inputs[0].role = 'sent'
  task.status.plan.origin.revision = digest(33)
  await noFile('unrelated plan')
  task.status.plan.origin.revision = source.revision
  task.provenance.binding = 'annotations'
  await noFile('legacy annotation only')
  assert.equal(await page.locator('.origin-badge').count(), 0)
  task.provenance.binding = 'studio'
  source.url += '?private=1'
  await noFile('unexpected query')
  assert.equal(await page.locator('.origin-badge').count(), 0)
  delete task.provenance
  task.status.evaluation = { verdict: 'accepted', comment: 'Previous assessment' }
  report.reviewedDigest = digest(991)
  await noFile('source no longer readable')
  await history.locator('a.trace-decision').click()
  await history.locator('.trace-warn').waitFor()
  assert.equal(await page.locator('.desk-state.done').count(), 0)
  assert.match(await history.locator('.trace-banner h4').innerText(), /Unverified review/)
  assert.match(await history.locator('.trace-detail').innerText(), /Previous assessment/)
})

for (const pilot of [true, false]) {
  test((pilot ? 'pilot' : 'managed') + ' flags conflicting observations and opens the exact one without a verdict', async t => {
    const { page, task, report, capture, dialog, uploads } = await setup(t, { pilot, locale: 'pt-BR' })
    const item = { by: 'owner', at: 1780623900, note }
    report.criteria = [
      { id: 'C1', text: 'Manter o título visível.', expected: ['screenshots'], signal: { kind: 'missing' } },
      { id: 'C2', text: 'Manter a busca abaixo de 100 ms.', expected: ['test'], signal: { kind: 'text-differs', item: digest(2) } },
      { id: 'C3', text: 'Publicar a revisão.', expected: [], signal: { kind: 'links-only', item: digest(4) } },
    ]
    report.items = [
      { ...item, criterion: 'C2', id: digest(2), title: 'Teste com cache frio', content: { kind: 'test', expected: '100 ms', observed: '220 ms' } },
      { ...item, criterion: 'C2', id: digest(3), title: 'Teste com cache quente', content: { kind: 'test', expected: '80 ms', observed: '80 ms' } },
      { ...item, criterion: 'C3', id: digest(4), title: 'Publicação', content: { kind: 'github-commit', url: 'https://github.com/owner/repo/commit/' + 'a'.repeat(40) } },
    ]
    await page.goto(origin + '/#/task/demo?view=history&step=evidence&criterion=C1')
    const history = page.locator('.trace')
    const index = history.getByRole('navigation', { name: 'Evidências por critério' })
    await index.waitFor()
    assert.equal(await index.getByRole('link').count(), 3)
    assert.match(await index.innerText(), /Sem anexo ou trecho/)
    await index.getByRole('link', { name: /Apenas links/ }).press('Enter')
    await history.locator('.trace-callout').getByText('Publicar a revisão.').waitFor()
    assert.equal(await history.locator('.trace-difference').count(), 0)
    await index.getByRole('link', { name: /Divergência/ }).press('Enter')
    const compare = button(history, 'Comparar o esperado com o observado')
    await compare.waitFor()
    assert.match(page.url(), /criterion=C2$/)
    await capture('overview-' + (pilot ? 'pilot' : 'managed'), history)
    await page.setViewportSize({ width: 320, height: 780 })
    await page.emulateMedia({ colorScheme: 'dark' })
    await capture('overview-narrow-' + (pilot ? 'pilot' : 'managed'), history)
    await compare.press('Enter')
    if (pilot) await dialog.getByRole('article', { name: 'Teste com cache frio' }).waitFor()
    else await page.locator('#review-item-' + digest(2) + ':focus').waitFor()
    assert.equal(task.status.evaluation, undefined)
    assert.deepEqual(uploads, [])
    report.criteria[1].signal.item = digest(4)
    await page.goto(origin + '/#/task/demo?view=history&step=evidence&criterion=C2')
    await page.reload()
    await index.waitFor()
    assert.equal(await history.locator('.trace-difference').count(), 0, 'never jump to another criterion')
    report.unavailable = true
    await page.reload()
    await history.locator('.trace-warn').waitFor()
    assert.equal(await index.count(), 0)
  })
}

test('a deep link keeps the selected criterion visible in a long mobile overview', async t => {
  const { page, report } = await setup(t)
  report.criteria = Array.from({ length: 18 }, (_, i) => ({
    id: 'C' + (i + 1), text: 'Criterion ' + (i + 1), expected: [], signal: { kind: 'missing' },
  }))
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(origin + '/#/task/demo?view=history&step=evidence&criterion=C18')
  const index = page.locator('.trace-overview')
  const current = index.locator('[aria-current]')
  await current.waitFor()
  const visible = () => current.evaluate(el => {
    const a = el.getBoundingClientRect(), b = el.parentElement.getBoundingClientRect()
    return a.top >= b.top && a.bottom <= b.bottom
  })
  assert.match(await current.innerText(), /C18/)
  assert.ok(await visible())
  await page.locator('.trace-head select').selectOption('C1')
  await current.filter({ hasText: /^C1\D/ }).waitFor()
  assert.ok(await visible())
})

for (const pilot of [true, false]) {
  test((pilot ? 'pilot' : 'managed') + ' displays capture deadlines and handles expiry during review', async t => {
    const { page, report, open, dialog, inspect, capture } = await setup(t, { pilot, locale: 'pt-BR' })
    const dimensions = { width: 1, height: 1 }
    const pair = { id: digest(75), by: 'owner', at: 1780623900, expiresAt: 1783215900, expired: false,
      criterion: 'C1', title: 'Busca', note, content: { kind: 'screenshots', before: dimensions, after: dimensions } }
    report.items.push(pair)
    let requests = 0, gone = false
    await page.route('**/api/tasks/demo/evidence/**', route => {
      requests++
      if (gone) return route.fulfill({ status: 410, json: { detail: 'The capture has expired.' } })
      return route.fulfill({ contentType: 'image/png', headers: { 'cache-control': 'no-store' },
        body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=', 'base64') })
    })
    await open()
    if (pilot) await inspect.click()
    const article = (pilot ? dialog : page).getByRole('article', { name: 'Busca' })
    await article.getByText(/Capturas válidas até/).waitFor()
    assert.equal(await article.locator('time').getAttribute('datetime'), new Date(pair.expiresAt * 1000).toISOString())
    await page.waitForFunction(() => [...document.querySelectorAll('.ev-shot img')].filter(i => i.naturalWidth === 1).length === 2)
    assert.equal(requests, 2)
    gone = true
    if (pilot) {
      await button(dialog, 'Ampliar captura (Antes) de Busca').click()
      const gallery = page.getByRole('dialog', { name: 'Capturas da entrega' })
      await gallery.getByText(/Este par de capturas expirou/).waitFor()
    } else {
      await open()
      await article.getByText(/Recarregue a tarefa para atualizar a avaliação/).waitFor()
      assert.equal(await article.locator('.ev-shot').count(), 0)
    }
    pair.expired = report.unavailable = true
    report.digest = null
    const previous = requests
    await page.setViewportSize({ width: 360, height: 780 })
    await open()
    const status = page.locator(pilot ? '.criterion-evidence .capture-expiry' : '.ev-card .capture-expiry')
    await status.filter({ hasText: 'Capturas expiradas' }).waitFor()
    await capture('expired-' + (pilot ? 'pilot' : 'managed'), status)
    assert.equal(requests, previous, 'do not request expired PNGs')
    assert.equal(await page.locator('.ev-shot, .criterion-evidence .attach').count(), 0)
  })
}
