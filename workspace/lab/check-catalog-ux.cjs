/* Offline Studio catalog checks. Only the built assets and synthetic reads are available. */
const assert = require('node:assert/strict')
const { test, before, after } = require('node:test')
const path = require('node:path')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const version = '1.0.0'
const entry = (name, category, displayName, settings, fields) => ({
  name, spec: { category, displayName, version, settings, ...fields },
})
const instructions = '---\nname: inspect\ndescription: Inspect each proposed edit.\n---\n\n# Inspect edits\n\n' +
  'Preserve the original file.\n\n'.repeat(70) + '<img src=x onerror="bad()">'
const entries = [
  entry('patch', 'Agent', 'Patch author', {}, { capabilities: ['code.revise'], componentVersions: {
    model: version, cli: version, check: version, inspect: version, missing: '0.1', stale: '0.1',
  } }),
  entry('writer', 'Agent', 'Document author', {}, { capabilities: ['docs.write'],
    componentVersions: { model: version, 'text-cli': version } }),
  entry('model', 'Model', 'Shared model', { requestedModel: 'example-model', effort: 'max' }),
  entry('cli', 'Harness', 'Local CLI', { shell: 'disabled', access: 'read-only', output: 'exact replacements' }),
  entry('text-cli', 'Harness', 'Local CLI', { shell: 'disabled', access: 'read-only', output: 'structured text' }),
  entry('check', 'Runtime', 'Patch check', { test: 'Isolated check', mode: 'operator', empty: '' }),
  entry('inspect', 'Skill', 'Inspect edits', { instructions }, { capabilities: ['code.review'] }),
  entry('stale', 'Harness', 'Other revision', { shell: 'enabled', output: 'Do not substitute' }),
  entry('tool', 'Tool', 'Read report', { operation: 'get_report', destination: 'Reports', limits: { retries: 0 }, optional: false }),
]
let browser
before(async () => { browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH }) })
after(async () => { await browser?.close() })

async function studio(t, { width = 1440, locale = 'en-US', colorScheme = 'light', project = false, catalog = entries } = {}) {
  const issues = []
  const page = await browser.newPage({
    offline: true, serviceWorkers: 'block', locale, colorScheme, viewport: { width, height: 850 },
  })
  page.setDefaultTimeout(4000)
  page.on('pageerror', e => issues.push(e.message))
  t.after(async () => {
    await page.close()
    assert.deepEqual(issues, [])
  })
  const reads = {
    '/api/session': { projectName: 'Example', namespace: 'engineering', display: 'Reviewer',
      readTasks: true, codexPilot: !project, codexScope: null },
    '/api/catalog': catalog,
  }
  if (project) reads['/api/catalog/registration'] = { guard: true, canCreate: true, types: {
    skill: { label: 'Skill', fields: [
      { key: 'instructions', label: 'Instructions supplied to the executor', required: true, control: 'textarea', options: [] },
    ] },
  } }
  await page.context().route('**/*', route => {
    const request = route.request()
    const url = new URL(request.url())
    const key = url.pathname
    if (url.origin === origin && request.method() === 'GET' && !url.search) {
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (Object.hasOwn(reads, key)) return route.fulfill({ json: reads[key] })
    }
    issues.push(request.method() + ' ' + key)
    return route.abort()
  })
  await page.goto(origin + '/#/catalog')
  await page.locator('main h1').waitFor()
  return page
}

async function tabTo(page, locator) {
  await locator.waitFor()
  for (let i = 0; i < 24; i++) {
    await page.keyboard.press('Tab')
    if (await locator.evaluate(el => document.activeElement === el)) {
      assert.ok(await locator.evaluate(el => {
        const rect = el.getBoundingClientRect()
        const indicator = el.closest('.cat-search') || el
        return el.matches(':focus-visible') && getComputedStyle(indicator).outlineStyle !== 'none' &&
          rect.bottom > 0 && rect.top < innerHeight
      }))
      return
    }
  }
  assert.fail('Tab never reached ' + locator)
}

async function layout(page) {
  await page.evaluate(() => document.fonts.ready)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  const small = await page.locator('main :is(a,button,summary,select,input[type=search]):visible').evaluateAll(items =>
    items.filter(e => e.offsetWidth < 24 || e.offsetHeight < 24).map(e => e.outerHTML.slice(0, 120)))
  assert.deepEqual(small, [])
}

test('keyboard traversal keeps filters, follows only exact pins and discloses identifiers', async t => {
  const page = await studio(t)
  const main = page.locator('main')
  await tabTo(page, main.getByRole('searchbox'))
  await page.keyboard.type('patch')
  await tabTo(page, main.getByRole('button', { name: /^Agent/ }))
  await page.keyboard.press('Space')
  await tabTo(page, main.getByRole('link', { name: /^Patch author/ }))
  await page.keyboard.press('Enter')
  await main.getByRole('heading', { name: 'Configuration' }).waitFor()
  for (const text of ['Revise code', 'Requested model', 'example-model', 'disabled', 'read-only', 'exact replacements', 'Isolated check'])
    await main.getByText(text, { exact: true }).first().waitFor()
  assert.equal(await main.getByText('Pinned version unavailable', { exact: true }).count(), 2)
  assert.equal(await main.locator('a[href="#/catalog/stale"]').count(), 0)
  assert.doesNotMatch(await main.innerText(), /Do not substitute|code\.revise|None declared/)
  await tabTo(page, main.locator('summary'))
  await page.keyboard.press('Space')
  await main.getByText('code.revise', { exact: true }).waitFor()
  await tabTo(page, main.locator('a[href="#/catalog/model"]'))
  await page.keyboard.press('Enter')
  await main.getByRole('heading', { name: 'Used by' }).waitFor()
  assert.equal(await main.locator('.cat-stack a').count(), 2)
  assert.equal(await main.locator('nav a[href="#/catalog/patch"]').count(), 1)
  await tabTo(page, main.getByRole('link', { name: 'Catalog', exact: true }))
  await page.keyboard.press('Enter')
  await main.getByRole('searchbox').waitFor()
  assert.equal(await main.getByRole('searchbox').inputValue(), 'patch')
  assert.equal(await main.getByRole('button', { pressed: true }).count(), 1)
  assert.equal(await main.getByRole('link').count(), 1)
  await main.locator('a[href="#/catalog/patch"]:focus').waitFor()
  assert.equal(await main.getByRole('button', { name: /Register|Approve|Verify runtime/ }).count(), 0)
})

for (const [width, colorScheme] of [[320, 'light'], [390, 'dark'], [960, 'light'], [1440, 'dark']]) {
  test('Portuguese component filters and bounded skill source at ' + width + 'px', async t => {
    const page = await studio(t, { width, locale: 'pt-BR', colorScheme })
    const main = page.locator('main')
    await layout(page)
    await main.getByRole('searchbox').fill('substituicoes')
    await main.getByText('Substituições exatas · Somente leitura').waitFor()
    assert.equal(await main.locator('a[href="#/catalog/text-cli"]').count(), 0)
    await main.getByRole('button', { name: 'Limpar pesquisa' }).click()
    if (await main.getByRole('combobox').isVisible()) await main.getByRole('combobox').selectOption('Skill')
    else await main.getByRole('button', { name: /^Skill/ }).click()
    assert.equal(await main.getByRole('link').count(), 1)
    await main.getByRole('link').click()
    const reader = main.getByRole('region', { name: 'Instruções da skill' })
    await reader.waitFor()
    assert.doesNotMatch(await reader.innerText(), /name: inspect/)
    assert.equal(await reader.locator('img').count(), 0)
    await tabTo(page, reader)
    await page.keyboard.press('PageDown')
    await page.waitForFunction(() => document.querySelector('#cat-reader').scrollTop > 0)
    await main.getByRole('button', { name: 'Original' }).click()
    assert.equal(await reader.textContent(), instructions)
    await layout(page)
    await main.locator('.cat-stack a').click()
    await main.getByText('Somente leitura', { exact: true }).waitFor()
    await layout(page)
  })
}

test('project editor localizes the form and cancels without a write', async t => {
  const page = await studio(t, { locale: 'pt-BR', width: 390, project: true })
  await page.getByRole('button', { name: 'Cadastrar componente' }).click()
  await page.getByLabel('Nome de exibição').fill('Revisão')
  await page.getByLabel('Instruções fornecidas ao executor').fill('Revisar o relatório.')
  await layout(page)
  await page.getByRole('button', { name: 'Cancelar' }).click()
  await page.locator('[data-catalog-edit]:focus').waitFor()
})

test('switching languages keeps the search, selected type and different outputs of identically named entries', async t => {
  const page = await studio(t)
  const main = page.locator('main')
  await main.getByRole('searchbox').fill('Local CLI')
  await main.getByRole('button', { name: /^Harness/ }).click()
  await page.getByRole('button', { name: 'Português' }).click()
  await main.getByRole('button', { name: /^Executor/, pressed: true }).waitFor()
  assert.equal(await main.getByRole('searchbox').inputValue(), 'Local CLI')
  assert.equal(await main.getByRole('link').count(), 2)
  assert.match(await main.locator('a[href="#/catalog/cli"]').innerText(), /Substituições exatas/)
  assert.match(await main.locator('a[href="#/catalog/text-cli"]').innerText(), /Texto estruturado/)
})

test('empty results, limits and false values remain distinguishable', async t => {
  const page = await studio(t)
  const main = page.locator('main')
  await main.getByRole('searchbox').fill('unmatched')
  await main.getByRole('button', { name: 'Clear filters' }).click()
  await main.getByRole('link', { name: /^Read report/ }).click()
  await main.getByText('get_report', { exact: true }).waitFor()
  assert.match(await main.innerText(), /"retries": 0/)
  await main.getByText('No', { exact: true }).waitFor()
  assert.doesNotMatch(await main.innerText(), /None declared|undefined/)
})

test('Kubernetes profiles distinguish document integrity and the Python unittest tool in Portuguese', async t => {
  const catalog = [
    entry('code', 'Agent', 'Code agent', {}, { capabilities:['code.revise','python.test'],
      description:'Propose a scoped change and verify both versions in separate Kubernetes Jobs.',
      componentVersions:{ 'kubernetes-code':version, 'python-unittest':version } }),
    entry('kubernetes-code', 'Runtime', 'Kubernetes', {mode:'Kubernetes',test:'Python unittest'}),
    entry('kubernetes-document', 'Runtime', 'Kubernetes', {mode:'Kubernetes',test:'Document integrity'}),
    entry('python-unittest', 'Tool', 'Python unittest', {
      access:'read-only',shell:'disabled',output:'Assertions per criterion and suite',
    }, {capabilities:['python.test']}),
  ]
  const page = await studio(t, { locale:'pt-BR', width:390, catalog })
  const main = page.locator('main')
  await main.locator('a[href="#/catalog/kubernetes-document"]').getByText('Integridade do documento').waitFor()
  await main.locator('a[href="#/catalog/kubernetes-code"]').getByText('Python unittest').waitFor()
  await main.locator('a[href="#/catalog/code"]').click()
  await main.getByText(/testa as duas versões em Jobs separados no Kubernetes/).waitFor()
  await main.getByText('Executar testes em Python',{exact:true}).waitFor()
  assert.doesNotMatch(await main.innerText(), /python\.test|isolado|Integridade do documento/)
  await main.locator('a[href="#/catalog/python-unittest"]').click()
  await main.getByText(/Verificações por critério e para a suíte de testes/).waitFor()
  await main.getByText('Somente leitura',{exact:true}).waitFor()
  await layout(page)
})
