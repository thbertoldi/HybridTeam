/* Synthetic receipts only. The first fixture matches the lab aggregates, not individual runs. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const session = { display: 'Developer', readTasks: true, namespace: 'platform-dev',
  projectName: 'Platform engineering', rancher: 'https://rancher.test' }
const receipts = [
  [1296, 184], [944, 156], [716, 91], [1480, 312], [980, 150], [1000, 155],
  [1110, 176], [512, 109], [1510, 182], [1070, 203], [1000, 155],
  [972, 120], [1140, 121], [1330, 134], [968, 99], [1332, 139],
].map(([inputTokens, outputTokens], i) => ({
  task: 'studio-example-' + (116 - i), phase: 'Succeeded',
  agent: i === 2 ? 'ci-summarizer' : 'engineering-executor',
  provider: [1, 5, 10].includes(i) ? 'OpenAI' : 'Ollama', model: 'qwen2.5-coder:7b',
  inputTokens, outputTokens, tools: i === 2 ? [{ name: 'read_ci_report', count: 1 }] : [],
  finishedAt: new Date(Date.UTC(2026, 11, 14, 18, -i * 37)).toISOString(),
}))

async function studio(t, responses, reader = true, locale = 'en-US') {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({
    viewport: { width: 1440, height: 960 }, timezoneId: 'UTC', locale, offline: true, serviceWorkers: 'block',
  })
  page.setDefaultTimeout(5000)
  const errors = []
  t.after(async () => {
    await browser.close()
    assert.deepEqual(errors, [])
  })
  page.on('pageerror', (e) => errors.push(e.message))
  await page.route('**/*', (route) => {
    const request = route.request()
    const url = new URL(request.url())
    if (url.origin === origin && request.method() === 'GET') {
      const key = url.pathname
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json: { ...session, readTasks: reader } })
      if (key === '/api/catalog/registration') return route.fulfill({ json: { types: {} } })
      if (key === '/api/catalog' || key === '/api/tasks') return route.fulfill({ json: [] })
      if (key === '/api/usage' && responses.length) return route.fulfill(responses.shift())
      if (key === '/api/tasks/studio-example-114') return route.fulfill({ json: {
        metadata: { name: 'studio-example-114', generation: 1 }, spec: { request: 'Fixture task' },
        status: { phase: 'Succeeded', observedGeneration: 1 },
      } })
    }
    errors.push(request.method() + ' ' + url.pathname)
    return route.abort()
  })
  return page
}

async function checkTargets(page) {
  const targets = page.locator('.usage :is(a, button, input, select, summary):not(details:not([open]) a), a[href="#/usage"]:visible')
  const small = await targets.evaluateAll((controls) => {
    const minimum = innerWidth <= 960 ? 44 : 24
    return controls.filter((node) => {
      const { width, height } = node.getBoundingClientRect()
      return width < minimum || height < minimum
    }).map((node) => [node.tagName, node.textContent.trim(), node.getBoundingClientRect().height])
  })
  assert.deepEqual(small, [])
}

async function capture(page, name, fullPage = page.viewportSize().width < 1100) {
  await page.evaluate(() => document.fonts.ready)
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
  await checkTargets(page)
  if (process.env.HT_USAGE_SCREENSHOTS) {
    if (fullPage) await page.evaluate(() => window.scrollTo(0, 0))
    await page.screenshot({ path: path.join(process.env.HT_USAGE_SCREENSHOTS, name + '.png'), fullPage, animations: 'disabled' })
  }
}

test('retained lab totals, provider keys, tool events, filters and keyboard navigation', async (t) => {
  const p = await studio(t, [{ json: { receipts } }])
  await p.goto(origin + '/#/studio')
  await p.setViewportSize({ width: 390, height: 844 })
  await p.getByRole('button', { name: 'Open navigation' }).press('Enter')
  await p.locator('nav a[href="#/usage"]').waitFor()
  await checkTargets(p)
  await p.keyboard.press('Escape')
  await p.setViewportSize({ width: 1440, height: 960 })
  await p.locator('header.studio-title').getByRole('link', { name: 'Usage metrics' }).press('Enter')
  await p.locator('.usage tbody').first().waitFor()
  assert.equal(await p.locator('nav [aria-current]').innerText(), 'Usage metrics')
  assert.equal(await p.getByRole('link', { name: 'Raw Prometheus' }).getAttribute('href'), '/api/metrics')
  assert.equal(await p.locator('.total').innerText(), '19,846')
  assert.deepEqual(await p.locator('.legend b').allTextContents(), ['17,360', '2,486'])
  assert.deepEqual(await p.locator('.coverage dd').allTextContents(), ['16', '0', '0'])
  assert.equal(await p.locator('tbody tr').count(), 16)
  assert.match(await p.locator('.events').innerText(), /1 call in 1 run/)
  const models = p.locator('.model-row')
  assert.match(await models.first().innerText(), /Ollama.*14,416.*2,020/s)
  assert.match(await models.last().innerText(), /OpenAI-compatible API.*2,944.*466/s)
  await capture(p, 'usage-light')
  await p.setViewportSize({ width: 1280, height: 800 })
  await capture(p, 'usage-laptop')
  await p.setViewportSize({ width: 390, height: 844 })
  await capture(p, 'usage-mobile')
  await p.setViewportSize({ width: 1440, height: 960 })
  await p.emulateMedia({ colorScheme: 'dark' })
  await capture(p, 'usage-dark')
  await models.last().press('Enter')
  await p.locator('#run-details:focus').waitFor()
  await checkTargets(p)
  assert.deepEqual(JSON.parse(await p.getByLabel('Provider and model').inputValue()), ['OpenAI', receipts[1].model])
  assert.equal(await p.locator('tbody tr').count(), 3)
  await p.getByRole('button', { name: 'Clear filters' }).click()
  await p.getByLabel('Search runs').fill('example-114')
  assert.equal(await p.locator('tbody tr').count(), 1)
  await p.getByLabel('Token coverage', { exact: true }).selectOption('Unreported')
  await p.getByText('No runs match these filters.').waitFor()
  await p.locator('.events button').press('Enter')
  assert.equal(await p.locator('tbody tr').count(), 1)
  await p.getByRole('link', { name: 'studio-example-114' }).press('Enter')
  await p.getByRole('heading', { name: 'Fixture task' }).waitFor()
})

test('partial, unreported and zero, including failed runs, on narrow screens', async (t) => {
  const partial = [
    { ...receipts[0], inputTokens: 0, outputTokens: null, finishedAt: null, phase: 'Failed',
      tools: [{ name: 'fetch_file', count: 2 }, { name: 'read_ci_report', count: 1 }] },
    { ...receipts[1], inputTokens: null, outputTokens: null, provider: 'unknown', model: 'unknown' },
    { ...receipts[2], inputTokens: 0, outputTokens: 0 },
    { ...receipts[3], inputTokens: null, outputTokens: 8, task: 'task/' + 'x'.repeat(60),
      provider: 'OpenAI', model: 'example-model' },
  ]
  const p = await studio(t, [{ json: { receipts: partial } }, { status: 503, json: {} },
    { json: { receipts: [partial[1]] } }])
  await p.goto(origin + '/#/usage')
  await p.locator('tbody').first().waitFor()
  assert.deepEqual(await p.locator('.coverage dd').allTextContents(), ['1', '2', '1'])
  assert.deepEqual(await p.locator('.legend b').allTextContents(), ['0', '8'])
  assert.deepEqual(await p.locator('.events button b').allTextContents(), ['2', '2'])
  assert.match(await p.locator('tbody tr').last().innerText(), /OpenAI-compatible API.*example-model/s)
  assert.match(await p.locator('tbody tr').first().innerText(), /0.*Missing.*Not recorded.*Failed/s)
  assert.match(await p.locator('tbody a').last().getAttribute('href'), /^#\/task\/task%2F/)
  for (const width of [320, 390, 720, 768, 1024, 1280]) {
    await p.setViewportSize({ width, height: 844 })
    await capture(p, 'usage-mixed-' + width)
  }
  await p.setViewportSize({ width: 390, height: 844 })
  await p.emulateMedia({ colorScheme: 'dark' })
  await capture(p, 'usage-mixed-dark')
  await p.getByRole('button', { name: 'Review 3 incomplete runs' }).press('Enter')
  assert.equal(await p.locator('tbody tr').count(), 3)
  await checkTargets(p)
  await p.getByLabel('Tool', { exact: true }).selectOption('fetch_file')
  assert.equal(await p.locator('tbody tr').count(), 1)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await p.getByRole('alert').waitFor()
  assert.match(await p.getByRole('alert').innerText(), /last successful snapshot/)
  assert.equal(await p.locator('tbody tr').count(), 1)
  await checkTargets(p)
  await p.getByRole('button', { name: 'Try again' }).click()
  await p.getByText('Not reported', { exact: true }).waitFor()
  assert.deepEqual(await p.locator('.legend b').allTextContents(), ['Missing', 'Missing'])
  await p.getByText('No tool calls were recorded.').waitFor()
})

test('failed requests, retry, empty project and catalog-only access', async (t) => {
  const p = await studio(t, [{ status: 503, json: { detail: 'No snapshot available.' } }, { json: { receipts: [] } }])
  await p.goto(origin + '/#/usage')
  await p.getByRole('alert').waitFor()
  await capture(p, 'usage-error')
  await p.getByRole('button', { name: 'Try again' }).click()
  await p.getByText('No executor receipts yet').waitFor()
  await capture(p, 'usage-empty')
  assert.equal(await p.locator('.total').count(), 0)
  const denied = await studio(t, [], false)
  await denied.goto(origin + '/#/usage')
  await denied.waitForURL('**/#/catalog')
  assert.equal(await denied.getByRole('link', { name: 'Usage metrics' }).count(), 0)
})

test('elapsed time and owner decisions remain distinct from successful execution', async (t) => {
  const runs = receipts.slice(0, 6).map((run, i) => ({
    ...run,
    evaluation: ['accepted', 'needs-work', 'accepted', null, null, null][i],
    durationMs: [2000, 0, 7400, 350, null, -50][i],
  }))
  const p = await studio(t, [{ json: { receipts: runs } }, { json: { receipts: [
    { ...receipts[0], durationMs: 50 }, receipts[1], receipts[2],
  ] } }, { json: { receipts: [receipts[0]] } }])
  await p.goto(origin + '/#/usage')
  await p.locator('tbody').first().waitFor()
  const times = p.locator('.timing dd')
  assert.deepEqual(await times.allTextContents(), ['1.175 s', '7.4 s'])
  assert.match(await p.locator('.timing small').innerText(), /4 of 6 timed/)
  assert.deepEqual(await p.locator('.verdict b').allTextContents(), ['2', '1', '3'])
  await p.getByRole('button', { name: 'Needs work 1' }).press('Enter')
  await p.locator('#run-details:focus').waitFor()
  assert.equal(await p.locator('tbody tr').count(), 1)
  assert.match(await p.locator('tbody tr').innerText(), /0 ms.*Needs work.*Completed/s)
  await p.getByRole('button', { name: 'Clear filters' }).press('Enter')
  await p.getByRole('button', { name: 'No verdict 3' }).click()
  assert.equal(await p.locator('tbody tr').count(), 3)
  assert.match(await p.locator('tbody tr').last().innerText(), /Unknown.*No verdict/s)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await p.getByText('1 of 3 timed', {exact: false}).waitFor()
  assert.deepEqual(await times.allTextContents(), ['50 ms', '50 ms'])
  await p.getByRole('button', { name: 'Refresh' }).click()
  await p.getByText('0 of 1 timed', {exact: false}).waitFor()
  assert.deepEqual(await times.allTextContents(), ['Unknown', 'Unknown'])
})

test('switching language keeps filters, receipt sources and independent learning calls without refetching', async t => {
  const model = 'studio-assistant'
  const sample = [
    { ...receipts[0], task: 'release-notes', provider: 'Codex', model, modelSource: 'requested',
      agent: 'document-author', inputTokens: 12250, cachedInputTokens: 8500, outputTokens: 750,
      durationMs: 2450, evaluation: 'needs-work' },
    { ...receipts[1], task: 'check-report', model: 'local/review:7b', inputTokens: 1000, outputTokens: 0,
      cachedInputTokens: 0, durationMs: 11250, evaluation: 'accepted', tools: [{ name: 'read_ci_report', count: 2 }] },
    { ...receipts[2], task: 'compare-snapshots', agent: 'report-reader', provider: 'Codex', model,
      inputTokens: 40, outputTokens: null, durationMs: 3600 },
  ]
  const learning = [
    { task: sample[0].task, delivery: 'document', deliveredAt: sample[0].finishedAt,
      model, state: 'proposed', inputTokens: 2530, cachedInputTokens: 1030, outputTokens: 700 },
    { task: sample[1].task, delivery: 'code', deliveredAt: sample[1].finishedAt,
      model, state: 'abstained', inputTokens: 0, cachedInputTokens: 0 },
  ]
  const p = await studio(t, [{ json: { receipts: sample, learning } }], true, 'pt-BR')
  await p.goto(origin + '/#/usage')
  await p.getByRole('heading', { name: 'Consumo', exact: true }).waitFor()
  await p.locator('tbody').first().waitFor()
  assert.equal(await p.locator('.total').innerText(), '14.040')
  assert.deepEqual(await p.locator('.legend b').allTextContents(), ['13.290', '750'])
  assert.match(await p.locator('.tokens').innerText(), /Total parcial.*Cache na entrada.*8.500.*informado em 2 de 3 execuções.*Custo desconhecido/s)
  assert.deepEqual(await p.locator('.coverage dd').allTextContents(), ['2', '1', '0'])
  assert.deepEqual(await p.locator('.timing dd').allTextContents(), ['3,6 s', '11,25 s'])
  assert.deepEqual(await p.locator('tbody .cache-count').allTextContents(), ['Cache 8.500', 'Cache 0', 'Cache sem dados'])
  assert.match(await p.locator('tbody tr').first().innerText(), /Solicitado · rota não confirmada.*Ajustes solicitados.*dez.*Concluída/s)
  assert.equal(await p.locator('tbody .requested').count(), 1)
  assert.match(await p.locator('.model-row').first().innerText(), /Solicitado · rota não confirmada.*1 de 2/s)
  assert.match(await p.locator('.model-row').last().innerText(), /API compatível com OpenAI/)
  assert.equal(await p.getByRole('link', { name: 'Dados do Prometheus' }).getAttribute('href'), '/api/metrics')
  await capture(p, 'consumo-projeto-pt', true)
  await p.getByRole('button', { name: 'Fontes e cálculos' }).press('Enter')
  const guide = p.locator('#usage-guide')
  assert.match(await guide.innerText(), /cache já faz parte.*tarifas.*agente vem do plano.*P95/s)
  await capture(p, 'consumo-fontes-pt')
  await p.getByRole('button', { name: 'Fontes e cálculos' }).click()
  const turns = p.locator('.learning')
  await turns.locator('summary').press('Enter')
  assert.match(await turns.innerText(), /Turnos de aprendizado.*Fora dos totais.*Prometheus.*Total parcial.*2.530.*1.030.*700.*rota e o custo são desconhecidos/s)
  assert.match(await turns.locator('.turn').first().innerText(), /Documento.*release-notes.*dez.*Proposta pronta.*Solicitado.*studio-assistant/s)
  assert.match(await turns.locator('.turn').last().innerText(), /Alteração de código.*Sem proposta.*Entrada\s*0.*Cache\s*0.*Saída\s*Ausente/s)
  assert.equal(await turns.locator('a').first().getAttribute('href'), '#/task/release-notes')
  assert.equal(await turns.locator('button').count(), 0)
  await p.getByRole('button', { name: 'Ajustes solicitados 1' }).press('Enter')
  await p.locator('#run-details:focus').waitFor()
  await p.getByLabel('Buscar execuções').fill('release')
  await p.getByLabel('Cobertura de tokens', { exact: true }).selectOption('Complete')
  assert.equal(await p.locator('tbody tr').count(), 1)
  assert.deepEqual(await p.locator('.selection b').allTextContents(), ['12.250', '750'])
  assert.equal(await p.locator('.total').innerText(), '14.040')
  await capture(p, 'consumo-selecao-pt', true)
  await p.getByRole('button', { name: 'English' }).click()
  assert.equal(await p.getByLabel('Owner evaluation', { exact: true }).inputValue(), 'needs-work')
  assert.equal(await p.getByLabel('Search runs').inputValue(), 'release')
  assert.equal(await p.getByLabel('Token coverage', { exact: true }).inputValue(), 'Complete')
  assert.equal(await p.locator('tbody tr').count(), 1)
  assert.equal(await p.locator('.total').innerText(), '14,040')
  assert.match(await p.locator('tbody tr').innerText(), /Requested · routing unverified.*Cache 8,500.*2.45 s.*Needs work.*Dec.*Completed/s)
  assert.match(await turns.innerText(), /Learning calls.*Outside executor totals.*2,530.*1,030.*Proposal ready.*No proposal/s)
  assert.equal(await turns.locator('summary').evaluate(el => el.parentElement.open), true)
  assert.deepEqual(await p.locator('.selection b').allTextContents(), ['12,250', '750'])
  await p.getByRole('button', { name: 'Clear filters' }).click()
  await p.getByLabel('Search runs').fill('compatible')
  await p.getByRole('button', { name: 'Português' }).click()
  assert.equal(await p.locator('tbody a').innerText(), 'check-report')
  await p.getByRole('button', { name: 'Limpar filtros' }).click()
  await p.getByRole('button', { name: 'English' }).click()
  await p.emulateMedia({ colorScheme: 'dark', reducedMotion: 'reduce' })
  await capture(p, 'consumo-aprendizado-en', true)
  const contrast = await p.locator('.verdict').evaluateAll(buttons => {
    const luminance = rgb => rgb.match(/\d+/g).reduce((sum, v, i) => {
      const c = Number(v) / 255
      return sum + [0.2126, 0.7152, 0.0722][i] * (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4)
    }, 0)
    return buttons.map(el => {
      const style = getComputedStyle(el)
      return (luminance(style.color) + 0.05) / (luminance(style.backgroundColor) + 0.05)
    })
  })
  assert.ok(contrast.every(ratio => ratio >= 4.5))
  await p.getByRole('button', { name: 'Português' }).click()
  await p.setViewportSize({ width: 390, height: 844 })
  await capture(p, 'consumo-celular-pt')
})

test('unknown identities, invalid counts and a failed refresh do not produce zero usage or fabricated links', async t => {
  const gap = { ...receipts[0], task: 'unknown', agent: 'unknown', model: 'unknown', provider: 'unknown',
    inputTokens: null, outputTokens: -1, cachedInputTokens: 1, phase: 'Failed', finishedAt: null }
  const p = await studio(t, [{ json: { receipts: [gap], learning: [] } },
    { status: 503, json: { detail: 'Internal detail.' } }, { json: { receipts: [], learning: [
      { task: 'doc/test', delivery: 'document', state: 'failed', model: 'test-model' },
      { task: 'review', delivery: 'code', state: 'saved', model: 'test-model', inputTokens: 1, cachedInputTokens: 2 },
      { task: 'pending', delivery: 'code', state: 'running', model: 'test-model' },
    ] } }], true, 'pt-BR')
  await p.goto(origin + '/#/usage')
  await p.locator('tbody').first().waitFor()
  assert.equal(await p.locator('.total').innerText(), 'Sem dados')
  assert.equal(await p.locator('tbody a').count(), 0)
  assert.match(await p.locator('tbody').innerText(), /Tarefa desconhecida.*Desconhecido.*Ausente.*Cache sem dados.*Sem registro.*Falhou/s)
  await p.locator('.learning summary').click()
  await p.getByText('Ainda não há turnos de aprendizado verificáveis.').waitFor()
  await p.getByRole('button', { name: 'Atualizar', exact: true }).click()
  const alert = p.getByRole('alert')
  await alert.waitFor()
  assert.match(await alert.innerText(), /última consulta bem-sucedida/)
  assert.doesNotMatch(await alert.innerText(), /Internal detail/)
  await p.getByRole('button', { name: 'English' }).click()
  assert.match(await alert.innerText(), /last successful snapshot/)
  await p.getByRole('button', { name: 'Try again' }).click()
  await p.getByText('No executor receipts yet').waitFor()
  assert.equal(await p.locator('.total').count(), 0)
  assert.equal(await p.locator('.learning a').first().getAttribute('href'), '#/task/doc%2Ftest')
  assert.match(await p.locator('.learning').innerText(), /Cache in input Missing.*Failed.*Draft saved.*Running/s)
})

test('dense receipts preserve full names, large counts, keyboard access and tool filters on narrow screens', async t => {
  const sample = receipts.slice(0, 5).map((r, i) => ({
    ...r, task: 'analysis-of-release-report-' + 'x'.repeat(34) + i,
    agent: 'report-auditor-' + 'a'.repeat(32), model: 'local/' + 'v'.repeat(43) + ':' + i,
    inputTokens: 123456789, cachedInputTokens: i ? 0 : 98765432, outputTokens: 12345678,
    durationMs: 1432210, modelSource: 'requested', evaluation: 'needs-work',
    tools: [{ name: 'validate_release_report_' + 'b'.repeat(35) + i, count: 1337 - i }],
  }))
  const p = await studio(t, [{ json: { receipts: sample } }], true, 'pt-BR')
  await p.goto(origin + '/#/usage')
  await p.locator('tbody').first().waitFor()
  assert.equal(await p.locator('.learning').count(), 0)
  await p.getByRole('button', { name: 'Todos os modelos (5)' }).press('Enter')
  await p.getByRole('button', { name: 'Todas as ferramentas (5)' }).press('Enter')
  assert.equal(await p.locator('.model-row').count(), 5)
  assert.equal(await p.locator('.events .tool').count(), 5)
  for (const width of [320, 390, 720, 768, 960, 1024, 1280, 1440]) {
    await p.setViewportSize({ width, height: 900 })
    await p.evaluate(() => document.fonts.ready)
    assert.ok(await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth), String(width))
    const overflow = await p.locator('.usage :is(.panel, button, td, th, tbody a, .total, .pair):visible')
      .evaluateAll(els => els.filter(el => el.scrollWidth > el.clientWidth + 1).map(el => el.className || el.tagName))
    assert.deepEqual(overflow, [], 'No clipping at ' + width)
    await checkTargets(p)
  }
  assert.equal(await p.locator('tbody a').first().innerText(), sample[0].task)
  await p.locator('.events .tool').last().press('Enter')
  await p.locator('#run-details:focus').waitFor()
  assert.equal(await p.getByLabel('Ferramenta', { exact: true }).inputValue(), sample[4].tools[0].name)
  assert.equal(await p.locator('tbody a').innerText(), sample[4].task)
  await p.getByRole('button', { name: 'Mostrar menos modelos' }).click()
  await p.getByRole('button', { name: 'Mostrar menos ferramentas' }).click()
  await capture(p, 'consumo-denso-pt', true)
})

test('elicitation is visible before dispatch and stays separate from executor and learning totals', async t => {
  const elicitation = [
    { task: 'studio-example-114', result: 'question', turn: 1, inputTokens: 1020, cachedInputTokens: 1000, outputTokens: 0 },
    { task: 'studio-example-114', result: 'draft', turn: 2, inputTokens: null, cachedInputTokens: 4, outputTokens: 13 },
  ]
  const learning = [{ task: 'studio-example-114', delivery: 'document', state: 'saved', inputTokens: 99, outputTokens: 9 }]
  const p = await studio(t, [
    { json: { receipts: [], elicitation } },
    { json: { receipts: [receipts[0]], elicitation, learning } },
    { json: { receipts: [], elicitation: [{ task: 'unknown', turn: 1, result: null }] } },
    { json: { receipts: [] } },
  ], true, 'pt-BR')
  await p.goto(origin + '/#/usage')
  const panel = p.getByRole('region', { name: 'Tokens de elicitação' })
  await panel.waitFor()
  assert.equal(await p.locator('.tokens, .learning, #runs').count(), 0)
  assert.match(await panel.innerText(), /1.033.*Total parcial.*Cache na entrada.*1.000.*1 de 2/s)
  assert.deepEqual(await panel.locator('.context b').allTextContents(), ['1.020', '1.000', '13'])
  await panel.locator('summary').press('Enter')
  assert.match(await panel.locator('.turn').first().innerText(), /Turno 1 · Pergunta.*Saída\s+0/s)
  assert.match(await panel.locator('.turn').last().innerText(), /Turno 2 · Proposta de tarefa.*Entrada\s+Ausente.*Cache\s+Ausente/s)
  assert.equal(await panel.locator('a').first().getAttribute('href'), '#/task/studio-example-114')
  await p.setViewportSize({ width: 390, height: 844 })
  await capture(p, 'consumo-elicitacao-pt')
  await p.setViewportSize({ width: 1440, height: 960 })
  await p.getByRole('button', { name: 'English' }).click()
  const english = p.getByRole('region', { name: 'Elicitation tokens' })
  assert.match(await english.innerText(), /1,033.*Partial total.*Question.*Proposed brief/s)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await p.locator('.learning summary').click()
  assert.match(await p.locator('.learning').innerText(), /Input\s+99.*Output\s+9/s)
  assert.equal(await p.locator('.tokens .total').innerText(), '1,480')
  assert.equal(await english.locator('strong').innerText(), '1,033')
  await capture(p, 'usage-elicitation-en', true)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await english.getByText('Not reported').waitFor()
  assert.deepEqual(await english.locator('.context b').allTextContents(), ['Missing', 'Missing', 'Missing'])
  assert.equal(await english.locator('a').count(), 0)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await english.waitFor({ state: 'detached' })
})

test('Job time, removal and elapsed time stay separate across locales, including partial readings', async t => {
  const sample = receipts.slice(0, 5).map((r, i) => ({
    ...r, durationMs: 10000, kubernetes: [
      { jobs: 3, timedJobs: 3, jobMs: 11500, cleanedJobs: 3 },
      { jobs: 2, timedJobs: 1, jobMs: 0, cleanedJobs: 0 },
      { jobs: 1, timedJobs: 0, jobMs: null, cleanedJobs: 0 },
      { jobs: 1, timedJobs: 2, jobMs: 10, cleanedJobs: 2 },
    ][i],
  }))
  const p = await studio(t, [{ json: { receipts: sample } }], true, 'pt-BR')
  await p.goto(origin + '/#/usage')
  const clusters = p.locator('.job-usage')
  await clusters.first().waitFor()
  assert.equal(await clusters.count(), 4)
  assert.match(await p.locator('tbody').first().innerText(), /10 s.*Kubernetes · 3 Jobs.*Tempo acumulado 11,5 s.*Limpeza confirmada 3\/3/s)
  assert.match(await clusters.nth(1).innerText(), /0 ms.*1\/2 medidos.*0\/2/s)
  assert.match(await clusters.nth(2).innerText(), /1 Job\b.*Tempo sem medição.*0\/1/s)
  assert.match(await clusters.nth(3).innerText(), /Tempo sem medição.*Sem dados/s)
  assert.equal(await p.locator('.job-usage .accepted').count(), 1)
  await p.getByRole('button', { name: 'Fontes e cálculos' }).click()
  assert.match(await p.locator('#usage-guide').innerText(), /se sobrepõem/)
  await p.getByRole('button', { name: 'English' }).click()
  assert.match(await clusters.first().innerText(), /Cumulative time 11.5 s.*Cleanup confirmed 3\/3/s)
  await p.setViewportSize({ width: 320, height: 710 })
  await capture(p, 'job-time-mobile')
})

test('test designer tokens appear before execution and stay separate from all other calls', async t => {
  const task = 'studio-example-114'
  const designs = [
    { task, turn: 1, state: 'ready', model: 'design-example', inputTokens: 3040, cachedInputTokens: 2050, outputTokens: 0 },
    { task, turn: 2, state: 'failed', model: 'design-example', outputTokens: 105, cachedInputTokens: 10 },
    { task: 'nested/example', turn: 1, state: 'interrupted', model: 'design-' + 'z'.repeat(48) },
    { task: 'project-' + 'x'.repeat(57), turn: 1, state: 'running' },
  ]
  const p = await studio(t, [
    { json: { receipts: [], designs } },
    { json: { receipts: [receipts[0]], designs, elicitation: [{ task, turn: 1, result: 'draft', inputTokens: 5, outputTokens: 2 }],
      learning: [{ task, state: 'saved', delivery: 'code', inputTokens: 40, outputTokens: 9 }] } },
    { json: { receipts: [], designs: [] } },
  ], true, 'pt-BR')
  await p.goto(origin + '/#/usage')
  const panel = p.getByRole('region', { name: 'Tokens do agente de testes' })
  await panel.waitFor()
  assert.equal(await p.locator('.tokens, .learning, .elicitation, #runs').count(), 0)
  assert.equal(await panel.locator('strong').innerText(), '3.145')
  assert.match(await panel.innerText(), /Total parcial.*fora dos totais de execução e aprendizado.*falha ou interrompidas.*Cache na entrada.*1 de 4/s)
  assert.deepEqual(await panel.locator('.context b').allTextContents(), ['3.040', '2.050', '105'])
  const summary = panel.locator('summary')
  await summary.press('Enter')
  assert.equal(await panel.locator('.turn').count(), 4)
  assert.match(await panel.locator('.turn').first().innerText(), /Chamada 1 · Proposta pronta.*Modelo solicitado · design-example.*Saída\s+0/s)
  assert.match(await panel.locator('.turn').nth(1).innerText(), /Chamada 2 · Falhou.*Entrada\s+Ausente.*Cache\s+Ausente.*Saída\s+105/s)
  assert.match(await panel.locator('.turn').nth(2).innerText(), /Interrompida/)
  assert.match(await panel.locator('.turn').last().innerText(), /Em andamento.*Modelo solicitado · Desconhecido/s)
  await p.keyboard.press('Tab')
  assert.equal(await panel.locator('a:focus').getAttribute('href'), '#/task/' + task)
  assert.equal(await panel.locator('a').nth(2).getAttribute('href'), '#/task/nested%2Fexample')
  for (const width of [320, 768, 1440]) {
    await p.setViewportSize({ width, height: 844 })
    await capture(p, 'usage-designs-pt-' + width)
  }
  await p.getByRole('button', { name: 'English' }).click()
  const english = p.getByRole('region', { name: 'Test designer tokens' })
  assert.match(await english.innerText(), /3,145.*Partial total.*unreported.*Call 1 · Proposal ready.*Failed.*Interrupted.*Running/s)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await p.locator('.learning summary').click()
  assert.equal(await p.locator('.tokens .total').innerText(), '1,480')
  assert.equal(await p.locator('.elicitation strong').innerText(), '7')
  assert.match(await p.locator('.learning .reading').innerText(), /Input\s+40.*Output\s+9/s)
  assert.equal(await english.locator('strong').innerText(), '3,145')
  await p.emulateMedia({ colorScheme: 'dark' })
  await capture(p, 'usage-designs-dark', true)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await english.waitFor({ state: 'detached' })
})

test('test designer counts keep explicit zeros, missing readings and the last valid snapshot', async t => {
  const pending = { task: 'unknown', turn: 1, state: 'interrupted', model: 'unknown', inputTokens: -1,
    outputTokens: false, cachedInputTokens: 1 }
  const p = await studio(t, [
    { json: { receipts: [], designs: [pending] } },
    { json: { receipts, designs: {} } },
    { json: { receipts: [], designs: [{ ...pending, state: 'ready', inputTokens: 0, outputTokens: 0 }] } },
    { json: { receipts: [] } },
  ])
  await p.goto(origin + '/#/usage')
  const panel = p.getByRole('region', { name: 'Test designer tokens' })
  await panel.locator('summary').press('Space')
  assert.equal(await panel.locator('strong').innerText(), 'Not reported')
  assert.equal(await panel.locator('a').count(), 0)
  assert.match(await panel.innerText(), /unreported.*Unknown task.*Requested model · Unknown/s)
  assert.deepEqual(await panel.locator('.context b').allTextContents(), ['Missing', 'Missing', 'Missing'])
  await p.getByRole('button', { name: 'Refresh' }).click()
  await p.getByRole('alert').waitFor()
  assert.equal(await panel.locator('strong').innerText(), 'Not reported')
  assert.equal(await p.locator('.tokens').count(), 0)
  await p.getByRole('button', { name: 'Try again' }).click()
  await panel.getByText('Call 1 · Proposal ready', { exact: false }).waitFor()
  assert.equal(await panel.locator('strong').innerText(), '0')
  assert.deepEqual(await panel.locator('.context b').allTextContents(), ['0', 'Missing', '0'])
  assert.equal(await panel.locator('.notice, .partial').count(), 0)
  await p.getByRole('button', { name: 'Refresh' }).click()
  await panel.waitFor({ state: 'detached' })
})

test('reconciliation isolates finished Kubernetes calls with missing samples and preserves reported zero', async t => {
  const sample = [
    [true, 'unreported', null, null, 'Failed'],
    [true, 'partial', 0, null, 'Succeeded'],
    [false, 'not-attempted', null, null, 'Failed'],
    [true, 'complete', 0, 0, 'Succeeded'],
    [true, 'unreported', null, null, 'Running'],
    [false, 'unreported', 0, 0, 'Failed'],
    [undefined, undefined, null, null, 'Failed'],
  ].map(([modelAttempted, usageStatus, inputTokens, outputTokens, phase], i) => ({
    ...receipts[i], phase, inputTokens, outputTokens,
    kubernetes: { jobs: 1, timedJobs: 0, cleanedJobs: 0, modelAttempted, usageStatus },
  }))
  const p = await studio(t, [{ json: { receipts: sample } }], true, 'pt-BR')
  await p.goto(origin + '/#/usage')
  const open = p.getByRole('button', { name: 'Conferir consumo (2)' })
  await open.waitFor()
  const rows = p.locator('.job-usage')
  assert.equal(await rows.count(), 7)
  assert.match(await rows.nth(2).innerText(), /Sem tentativa de chamada/)
  assert.match(await rows.nth(3).innerText(), /Entrada e saída informadas/)
  assert.equal(await rows.nth(5).locator('.model-usage').count(), 0)
  assert.equal(await rows.nth(6).locator('.model-usage').count(), 0)
  await open.click()
  assert.equal(await rows.count(), 2)
  assert.match(await rows.first().innerText(), /tokens ausentes/)
  assert.match(await rows.last().innerText(), /contagem parcial/)
  await p.getByRole('searchbox', { name: 'Buscar execuções' }).fill(sample[0].task)
  assert.equal(await rows.count(), 1)
  await p.getByRole('button', { name: 'English' }).click()
  assert.match(await rows.first().innerText(), /Call attempted · tokens missing/)
  await p.setViewportSize({ width: 320, height: 710 })
  await capture(p, 'reconcile-usage-mobile')
  await p.getByRole('button', { name: 'Clear filters' }).click()
  assert.equal(await rows.count(), 7)
})
