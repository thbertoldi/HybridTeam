/* Read-only Studio fixtures. All inputs are synthetic and served offline. */
const assert = require('node:assert/strict')
const { execFileSync } = require('node:child_process')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const files = path.join(__dirname, '../../charts/hybridteam-catalog/files')

function candidate(plan, strong) {
  const pins = strong ? { 'review-change': '1.1', 'read-contract': '2', 'write-guide': '1' }
    : { 'review-change': '1.0', 'read-contract': '2' }
  function entry(name, revisions) {
    const versions = { [plan.agent]: '1', ...revisions }
    return { metadata: { name, uid: name, generation: 3 }, status: { approvedBy: 'reviewer' },
      spec: { version: '2', reference: name, components: Object.keys(versions), componentVersions: versions,
        settings: strong ? { componentRevisionDigest: 'sample' } : {} } }
  }
  const cases = [entry('api-review', pins)]
  if (!strong) for (const name of ['v1', 'v2']) cases.push(entry(name, { 'read-contract': '2', old: name, other: name }))
  return JSON.parse(execFileSync('python3', ['-B', '-c',
    'import json, sys; from adaptation import adapted_candidates; plan, cases = json.load(sys.stdin); ' +
    'print(json.dumps(next(adapted_candidates({(0, 1, "executor", ()): (plan, cases)}, [], "enabled"))["adaptation"]))',
  ], { cwd: files, encoding: 'utf8', input: JSON.stringify([plan, cases]) }))
}

function example() {
  const plan = { source: 'brief', ready: true, gaps: [], agent: 'engineering-executor', requiredCapabilities: ['code.review'],
    components: [{ name: 'review-change', version: '1.1' }, { name: 'read-contract', version: '2' },
      { name: 'write-guide', version: '1' }].map(c => ({ ...c, category: 'Skill', displayName: c.name, settings: {} })) }
  plan.adaptation = candidate(plan, false)
  plan.adaptation.catalogComparison = { effect: 'changed', agent: 'standard', added: ['read-contract'],
    removed: ['general-review'], promptChanged: true }
  return { metadata: { name: 'demo', uid: 'demo-uid', generation: 1, resourceVersion: '1' },
    spec: { request: 'Review the API.', requestedBy: 'owner', requirements: { source: 'brief' },
      brief: { outcome: 'Review the API.', context: 'v2', constraints: 'Read only.', acceptance: 'Explain the change.' } },
    status: { phase: 'Planned', observedGeneration: 1, classification: 'engineering', plan } }
}

for (const locale of ['pt-BR', 'en-US']) {
  test(locale + ' managed Case adaptation distinguishes revisions, alternatives and catalog comparison', async t => {
    const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
    t.after(() => browser.close())
    const pt = locale === 'pt-BR'
    const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale,
      viewport: { width: pt ? 390 : 1440, height: 960 } })
    page.setDefaultTimeout(5000)
    const session = { owner: 'viewer', display: 'Viewer', readTasks: true, editTasks: false,
      projectName: 'Engineering', namespace: 'engineering', rancher: 'https://rancher.test' }
    const task = example()
    const data = task.status.plan.adaptation
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => {
      const request = route.request()
      const url = new URL(request.url())
      if (url.origin === origin && request.method() === 'GET') {
        if (url.pathname === '/' || url.pathname.startsWith('/assets/'))
          return route.fulfill({ path: path.join(dist, url.pathname === '/' ? 'index.html' : url.pathname) })
        const responses = { '/api/session': session, '/api/catalog': [], '/api/tasks/demo': task }
        if (responses[url.pathname]) return route.fulfill({ json: responses[url.pathname] })
      }
      errors.push(request.method() + ' ' + url.pathname)
      return route.abort()
    })
    const panel = page.locator('.config .case-adaptation')
    const distance = panel.locator('.distance dd')
    async function read() {
      if (page.url().startsWith(origin)) await page.reload()
      else await page.goto(origin + '/#/task/demo')
      await page.locator('.config .agent-title').waitFor()
      await page.evaluate(() => document.fonts.ready)
      assert.deepEqual(errors, [])
      if (session.codexPilot) return
      assert.equal(await panel.count(), 1)
      assert.ok(await panel.evaluate(el => el.scrollWidth <= el.clientWidth))
      assert.equal(await panel.locator('button, input, select, textarea').count(), 0)
    }
    await read()
    assert.deepEqual(await distance.allTextContents(), ['3 / 4', '2'])
    assert.equal(await panel.getByRole('link', { name: 'api-review' }).getAttribute('href'), '#/catalog/api-review')
    const text = await panel.innerText()
    assert.match(text, pt ? /Só as versões/ : /Only component versions/)
    assert.match(text, /review-change · 1.0 → 1.1/)
    assert.match(text, /read-contract/)
    assert.match(text, /general-review/)
    assert.match(text, pt ? /read-contract\. Removidos/ : /read-contract\. Removed/)
    assert.match(text, pt ? /Nenhuma alternativa foi executada/ : /No alternative was run/)
    assert.match(text, pt ? /instruções do executor mudaram/ : /executor prompt changed/)
    assert.match(text, /code.review/)
    if (process.env.HT_ADAPTATION_SHOTS)
      await panel.screenshot({ path: path.join(process.env.HT_ADAPTATION_SHOTS, locale + '-adaptation.png') })

    Object.assign(data, candidate(task.status.plan, true))
    data.catalogComparison = { effect: 'unchanged' }
    await read()
    assert.deepEqual(await distance.allTextContents(), ['0 / 3', '0'])
    assert.match(await panel.innerText(), pt ? /UID e geração.*prioridade/ : /UID and generation.*priority/)
    assert.match(await panel.innerText(), pt ? /mesma configuração/ : /same configuration/)
    assert.doesNotMatch(await panel.innerText(), /→|Substituídos|Replaced/)
    data.fit.total = 0
    await read()
    assert.deepEqual(await distance.allTextContents(), ['—', '0'])
    assert.match(await panel.innerText(), pt ? /Sem revisões/ : /No component revisions/)
    delete data.fit
    delete data.case.matchBasis
    data.catalogComparison = { effect: 'unavailable' }
    await read()
    assert.equal(await distance.count(), 0)
    assert.doesNotMatch(await panel.innerText(), /UID|undefined|NaN/)
    assert.match(await panel.innerText(), pt ? /não encontrou/ : /could not identify/)
    data.case = null
    delete data.catalogComparison
    await read()
    assert.equal(await distance.count(), 0)
    assert.match(await panel.innerText(), pt ? /Nenhum caso/ : /No Case/)
    session.codexPilot = true
    task.status.plan = example().status.plan
    task.status.plan.agent = 'codex-document-author'
    task.status.classification = 'document'
    await read()
    assert.equal(await panel.count(), 0)
  })
}
