/* Local UI exercise. The operator, task and Codex response exist only in this browser. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const execution = 'ht-' + 'a'.repeat(32), receipt = 'e'.repeat(64)
const profile = { agent: 'codex-delivery-guide', model: 'example', effort: 'high', scope: 'current' }
async function open(t, opts = {}) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const page = await browser.newPage({ offline: true, serviceWorkers: 'block', locale: opts.locale || 'en-US',
    reducedMotion: 'reduce', viewport: { width: opts.width || 1440, height: 810 } })
  page.setDefaultTimeout(5500)
  const errors = [], posts = [], reads = [], turns = []
  t.after(async () => { await browser.close(); assert.deepEqual(errors, []) })
  page.on('pageerror', error => errors.push(error.message))
  const session = {
    codexPilot: true, codexConversation: opts.disabled ? null : profile,
    codexFollowup: opts.designer ? { agent:'test-designer', profile:'known', model:'example', effort:'high' } : null,
    owner: 'operator', display: 'Operator', readTasks: true, editTasks: true, projectName: 'Local fixture',
  }
  const criteria = [{ id: 'C1', text: 'Count zero.' }, { id: 'C2', text: 'Exclude missing samples. '.repeat(18) + 'End.' }]
  const files = ['source/data.py', 'tests/data.py']
  const doc = { summary: 'Compare observed samples.', artifact: 'An empty value differs from zero.' }
  const run = { executionId: execution, result: 'Count samples.', checks: [], ...(opts.document
    ? { document: doc } : { codeChange: { changedFiles: files } }) }
  const task = {
    metadata: { uid: 'test', name: 'demo', generation: 1, resourceVersion: '1', annotations: {} },
    spec: { requestedBy: opts.foreign ? 'other' : 'operator', request: 'Keep zero counts' },
    status: { phase: 'Succeeded', observedGeneration: 1, executionId: execution,
      plan: { components: [], scopeSha256: opts.document || opts.retired ? 'different' : 'current' }, run },
    deliveryReview: { digest: receipt, inputs: [], items: [], proposals: [], criteria },
  }
  const sources = [
    ...criteria.map(c => ({ id: c.id, kind: 'criterion', criterion: c.id, title: c.id, text: c.text })),
    ...(opts.document ? [{ id: 'document', kind: 'document', criterion: '', title: 'Document', text: doc.artifact }] :
      files.map((f, i) => ({ id: 'p' + i, kind: 'patch', criterion: '', title: f, text: 'Change ' + i }))),
  ]
  await page.route('**/*', route => {
    const req = route.request(), url = new URL(req.url()), key = url.pathname
    if (url.origin === origin && req.method() === 'GET') {
      if (key === '/' || key.startsWith('/assets/'))
        return route.fulfill({ path: path.join(dist, key === '/' ? 'index.html' : key) })
      if (key === '/api/session') return route.fulfill({ json: session })
      if (key === '/api/catalog') return route.fulfill({ json: [] })
      if (key === '/api/tasks/demo') return route.fulfill({ json: task })
    }
    if (url.origin === origin && key === '/api/tasks/demo/conversation') {
      const extra = (task.deliveryReview.followups?.items || []).filter(r=>r.state==='completed')
        .map(r=>({kind:'additional', id:'check-'+r.id, title:r.title, text:'Observed states', criterion:r.criterion}))
      if (req.method() === 'POST') {
        const body = req.postDataJSON()
        posts.push(body)
        if (opts.invalid && posts.length === 1) return route.fulfill({ status: 422, json: {} })
        if (opts.changed && posts.length === 1) return route.fulfill({ status: 409, json: {} })
        const answer = { text: 'A <script> is text. ' + posts.length, limitation: 'Limited samples.',
          sources: [body.criterion || 'C1', opts.document ? 'document' : 'p1', ...extra.map(s=>s.id)] }
        turns.push({ requestId: body.requestId, state: 'completed', answer, created: new Date().toISOString(),
          question: body.question, criterion: body.criterion, usage: { inputTokens: 40, outputTokens: 7, cachedInputTokens: 0 } })
        if (opts.lost) return route.abort()
      } else reads.push(key)
      const result = { ...profile, execution, receipt: opts.stale && posts.length ? 'f'.repeat(64) : receipt,
        sources:[...sources,...extra], ...(extra.length ? {testsDigest:'a'.repeat(64)} : {}),
        turns, preview: String(turns.length).repeat(64) }
      return route.fulfill({ json: result })
    }
    errors.push(req.method() + ' ' + req.url())
    return route.abort()
  })
  await page.goto(origin + '/#/task/demo')
  await page.locator('.desk-hero').waitFor()
  const start = page.locator('.discuss-delivery'), panel = page.locator('.delivery-chat')
  assert.deepEqual([posts,reads], [[],[]])
  if (!opts.disabled && !opts.foreign && !opts.retired) {
    await start.press('Enter')
    await panel.locator('textarea').waitFor()
  }
  return { page, start, panel, input: panel.locator('textarea'), posts, reads, turns, task, sources, session }
}

test('a question and a follow-up keep context and evidence separate from the decision', async t => {
  const { page, start, panel, input, posts, reads } = await open(t)
  assert.equal(await panel.locator('.guide-send').isDisabled(), true)
  await panel.locator('.guide-details').click()
  assert.match(await panel.innerText(), /tests\/data.py/)
  await page.keyboard.press('Escape')
  await panel.locator('.guide-suggestion').first().click()
  assert.equal(posts.length, 0)
  await input.press('Enter')
  assert.equal(posts.length, 0)
  await input.press('Control+Enter')
  await panel.locator('.guide-response').waitFor()
  assert.deepEqual(posts[0], { confirm: true, preview: '0'.repeat(64), question: 'What changed in practice?',
    requestId: posts[0].requestId, execution, receipt, criterion: 'C1' })
  assert.match(await panel.innerText(), /<script>/)
  assert.equal(await panel.locator('script').count(), 0)
  await panel.getByRole('button', {name: 'tests/data.py'}).click()
  assert.equal(await page.locator('.desk-file select').inputValue(), '1')
  await panel.locator('select').selectOption('')
  await input.fill('And what did that miss?')
  await panel.locator('.guide-send').click()
  await panel.locator('.guide-response').nth(1).waitFor()
  assert.equal(posts[1].preview, '1'.repeat(64))
  assert.notEqual(posts[1].requestId, posts[0].requestId)
  assert.equal(posts[1].criterion, '')
  await page.keyboard.press('Escape')
  await panel.waitFor({ state: 'hidden' })
  await start.press('Enter')
  await panel.locator('.guide-response').nth(1).waitFor()
  assert.equal(await panel.locator('select').inputValue(), '')
  assert.deepEqual([reads.length,posts.length],[2,2])
  await panel.locator('.guide-details').click()
  await panel.locator('.guide-inspection summary').last().click()
  assert.match(await panel.innerText(), /Cached input included 0/)
})

test('inspecting the task and the catalog protects the question and its focus', async t => {
  const { page, start, panel, input, posts } = await open(t)
  await panel.locator('select').selectOption('C2')
  await input.fill('What is missing?')
  assert.equal(await panel.locator('.guide-suggestion').count(), 0)
  await panel.locator('.guide-details').click()
  const catalog = panel.getByRole('link', {name: 'Agent in catalog (new tab)'})
  assert.equal(await catalog.getAttribute('target'), '_blank')
  assert.match(await catalog.getAttribute('rel'), /noopener/)
  await page.keyboard.press('Escape')
  await page.getByRole('button', {name:'Request', exact:true}).click()
  await panel.waitFor({state:'hidden'})
  await page.getByRole('button', {name:'Result', exact:true}).click()
  assert.match(await page.locator('.criterion-copy').innerText(), /End\./)
  await start.click()
  await input.waitFor()
  assert.equal(await input.inputValue(), 'What is missing?')
  assert.equal(await panel.locator('select').inputValue(), 'C2')
  assert.equal(posts.length, 0)
})

test('a citation returns to the same exchange with keyboard focus and scroll position', async t => {
  const { page, panel, input } = await open(t)
  for (let index = 0; index < 5; index++) {
    await input.fill('Question ' + index)
    await input.press('Control+Enter')
    await panel.locator('.guide-response').nth(index).waitFor()
  }
  const last = panel.locator('.guide-turn').last()
  await last.locator('.guide-jump').click()
  assert.equal(await last.locator('.guide-notes').evaluate(el => el === document.activeElement), true)
  const cited = last.locator('.guide-ref').first()
  await cited.focus()
  const top = () => panel.locator('.guide-thread').evaluate(el => el.scrollTop)
  const previous = await top()
  assert.ok(previous > 0)
  await cited.press('Enter')
  await panel.locator('.guide-inspection').waitFor()
  await page.keyboard.press('Escape')
  assert.equal(await cited.evaluate(el => el === document.activeElement), true)
  assert.equal(await top(), previous)
})

test('PT document on a narrow display opens the full criterion and returns to the cited delivery', async t => {
  const { page, panel, input, posts } = await open(t, { locale: 'pt-BR', width: 320, document: true })
  await panel.getByRole('combobox', {name:'Foco da pergunta'}).selectOption('C2')
  await panel.getByRole('button', { name:'Ler critério' }).click()
  assert.match(await panel.innerText(), /End\./)
  await panel.getByRole('button', {name:'Voltar à conversa'}).click()
  await input.fill('E as lacunas?')
  await panel.getByRole('button', {name:'Enviar pergunta'}).click()
  await panel.locator('.guide-response').waitFor()
  assert.equal(posts[0].criterion, 'C2')
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0)
  await panel.getByRole('button', {name:'Documento'}).click()
  await panel.waitFor({state:'hidden'})
  assert.match(await page.locator('.desk-view').innerText(), /differs from zero/)
})

test('losing a response only checks status on demand and never repeats a paid call', async t => {
  const { panel, input, posts } = await open(t, {lost:true})
  await input.fill('Tell me more')
  await panel.locator('.guide-send').click()
  await panel.getByRole('button', {name:'Check status'}).click()
  await panel.locator('.guide-response').waitFor()
  assert.equal(posts.length, 1)
})

test('a large text preference on a small screen keeps the menu, history and form reachable', async t => {
  const { page, panel, input } = await open(t, { locale: 'pt-BR', width: 320, invalid:true })
  await page.setViewportSize({width:320,height:480})
  await page.evaluate(() => { document.documentElement.style.fontSize = '200%' })
  await input.fill('Pergunta '.repeat(20))
  await panel.locator('.guide-send').click()
  await panel.getByRole('alert').waitFor()
  const button = panel.locator('.guide-send')
  await button.scrollIntoViewIfNeeded()
  assert.equal(await button.evaluate(el => {
    const {x,y,width,height} = el.getBoundingClientRect()
    return el.contains(document.elementFromPoint(x + width / 2,y + height / 2))
  }),true)
  assert.ok(await panel.locator('.guide-thread').evaluate(el => el.clientHeight >= 140))
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth),0)
})

test('an invalid question can be edited and a stale answer never appears', async t => {
  const { panel, input, posts } = await open(t, {invalid:true,stale:true})
  await input.fill('Private fixture')
  await panel.locator('.guide-send').click()
  await panel.getByRole('alert').waitFor()
  assert.equal(await input.inputValue(), 'Private fixture')
  await input.fill('Edited')
  await panel.locator('.guide-send').click()
  await panel.getByRole('button', {name:'Check status'}).waitFor()
  assert.equal(await panel.locator('.guide-response').count(), 0)
  assert.equal(posts.length, 2)
})

test('no invitation for an inactive guide, another owner or a retired code scope', async t => {
  for (const config of [{disabled:true}, {foreign:true}, {retired:true}]) {
    const {start, reads} = await open(t, config)
    assert.equal(await start.count(), 0)
    assert.deepEqual(reads, [])
  }
})

async function designer(t, options = {}) {
  const desk = await open(t, {designer:true, ...options})
  const { page, input, panel, turns, task, session, sources } = desk
  const calls = []
  const environment = {kind:options.document ? 'document' : 'code', runner:'unittest',
    files:options.document ? ['delivery_document.py'] : ['data.py','helper.py'], localOnly:options.document ? [] : ['helper.py']}
  const base = '/api/tasks/demo/followups'
  let saved
  await page.route('**/api/tasks/demo/followups**', route => {
    const request = route.request(), url = new URL(request.url())
    const listing = {execution,receipt}
    if (request.method() === 'GET') {
      if (url.pathname === base) {
        return route.fulfill({json:{ ...session.codexFollowup,...listing, environment, preview:'b'.repeat(64),
          turn:url.searchParams.get('turn'), context:{...turns[0], ...environment, sources, originals:{'data.py':'return 1'}} }})
      }
      if (!saved) return route.fulfill({status:404,json:{}})
      assert.equal(url.pathname,base+'/'+saved.id)
      return route.fulfill({json:{...listing,item:saved}})
    }
    const data = request.postDataJSON()
    calls.push(data)
    if (url.pathname===base) {
      if (options.conflict && calls.length===1) return route.fulfill({status:409,json:{}})
      saved = { ...session.codexFollowup, environment, answer:turns[0].answer, question:turns[0].question,
        id:data.requestId, turn:data.turn, state:options.abstain?'abstained':'proposed', created:new Date().toISOString(),
        criterion:data.criterion, goal:data.goal, usage:{inputTokens:8,outputTokens:3,cachedInputTokens:0},
        reason:options.abstain?'No evidence for that claim.':'', proposalDigest:'a'.repeat(64),
        proposal:options.abstain?null:{title:'Count a zero', expected:'Keep zero counts.',limitation:'One sample.',
          test:'test code <script> not markup'} }
    } else {
      assert.equal(url.pathname,base+'/'+saved.id+'/run')
      saved = { ...saved, state:'completed', observation:{
        original:options.document ? null : [{name:'Check.test_zero',state:'failed'}],
        candidate:[{name:'Check.test_zero',state:options.failed?'failed':'passed'}] } }
    }
    const digest = (saved.state==='completed' ? '4':'3').repeat(64)
    task.deliveryReview.followups = {digest,items:[{...saved,title:saved.proposal?.title}],previous:[]}
    if (options.lostDesign && calls.length===1) return route.abort()
    return route.fulfill({json:{...listing,digest,items:[saved]}})
  })
  await input.fill('What about zero?')
  await input.press('Control+Enter')
  await panel.locator('.guide-check').click()
  const modal = page.locator('.test-desk')
  await modal.locator('textarea').waitFor()
  return {...desk, modal, calls}
}

test('one conversation turn authorizes design and a separate immutable local run, then binds the decision', async t => {
  const {page,panel,modal,calls,turns,task} = await designer(t)
  assert.equal(calls.length,0)
  await modal.locator('select').selectOption('C2')
  await modal.locator('textarea').fill('  Zero is meaningful  ')
  await modal.getByText('What goes to the specialist?').click()
  assert.match(await modal.innerText(),/helper.py/)
  await modal.getByRole('button',{name:'Generate proposal'}).click()
  await modal.locator('.test-code summary').click()
  assert.equal(await modal.locator('script').count(),0)
  assert.match(await modal.innerText(), /test code <script>/)
  assert.deepEqual(calls,[{execution,receipt,turn:turns[0].requestId,criterion:'C2',goal:'Zero is meaningful',
    preview:'b'.repeat(64),confirm:true,requestId:calls[0].requestId}])
  await page.keyboard.press('Escape')
  await modal.waitFor({state:'hidden'})
  await panel.locator('.guide-check-link').click()
  await modal.getByRole('button',{name:'Authorize and run'}).click()
  await modal.locator('.test-breakdown summary').click()
  await modal.locator('table').waitFor()
  assert.deepEqual(calls[1],{execution,receipt,proposalDigest:'a'.repeat(64),confirm:true})
  assert.match(await modal.locator('table').innerText(),/Failed\s+Passed/)
  await modal.getByRole('button',{name:'Back to review'}).click()
  await page.locator('.desk-result .extra-row').getByText('Delivery passed').waitFor()
  await page.locator('.desk-result .extra-row').click()
  await modal.locator('.test-scores').waitFor()
  await page.keyboard.press('Escape')
  assert.equal(calls.length,2)
  const reviews=[]
  await page.route('**/api/tasks/demo/actions', route => {
    const data = route.request().postDataJSON()
    reviews.push(data)
    task.status.evaluation={verdict:data.verdict,comment:data.comment,followupDigest:data.followupDigest}
    task.deliveryReview.reviewedDigest=receipt
    return route.fulfill({json:task})
  })
  await page.getByRole('button',{name:'Review delivery'}).click()
  const decision = page.locator('.decision-window')
  assert.match(await decision.innerText(),/Count a zero/)
  await decision.getByRole('button',{name:'Request changes'}).click()
  await decision.locator('textarea').fill('Only one sample')
  await decision.locator('.extra-row').click()
  await modal.locator('.test-scores').waitFor()
  await page.keyboard.press('Escape')
  await decision.waitFor()
  assert.equal(await decision.locator('textarea').inputValue(),'Only one sample')
  await decision.getByRole('button',{name:'Save evaluation'}).click()
  await page.locator('#owner-evaluation').waitFor()
  assert.equal(reviews[0].evidenceDigest,receipt)
  assert.equal(reviews[0].followupDigest,'4'.repeat(64))
  assert.equal(await panel.locator('.guide-check').count(),0)
})

test('the mobile document test distinguishes a failed assertion and survives loss of the design response', async t => {
  const {page,modal,calls} = await designer(t,{document:true,width:320,locale:'pt-BR',lostDesign:true,failed:true})
  await modal.getByRole('button',{name:'Gerar proposta'}).click()
  await modal.getByRole('button',{name:'Conferir estado'}).click()
  await modal.getByRole('button',{name:'Autorizar e executar'}).click()
  await modal.locator('.test-breakdown summary').click()
  await modal.locator('table').waitFor()
  assert.equal(await modal.locator('tbody td').count(),1)
  assert.match(await modal.innerText(),/Teste falhou/)
  assert.equal(await modal.evaluate(el=>el.scrollWidth-el.clientWidth),0)
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0)
  assert.equal(calls.length,2)
})

test('a specialist can decline without creating a runnable test', async t => {
  const {modal,calls} = await designer(t,{abstain:true})
  await modal.getByRole('button',{name:'Generate proposal'}).click()
  await modal.getByText('No evidence for that claim.').waitFor()
  assert.equal(await modal.getByRole('button',{name:'Authorize and run'}).count(),0)
  assert.equal(calls.length,1)
})

test('an unreserved request restores the draft without another model call', async t => {
  const {page,modal,panel,calls} = await designer(t,{conflict:true})
  await modal.locator('select').selectOption('C2')
  await modal.locator('textarea').fill('Check missing input')
  await page.keyboard.press('Escape')
  await modal.waitFor({state:'hidden'})
  await panel.locator('.guide-check').click()
  await modal.locator('textarea').waitFor()
  assert.equal(await modal.locator('textarea').inputValue(),'Check missing input')
  assert.equal(await modal.locator('select').inputValue(),'C2')
  await modal.getByRole('button',{name:'Generate proposal'}).click()
  await modal.getByRole('button',{name:'Check status'}).waitFor()
  await page.keyboard.press('Escape')
  await panel.locator('.guide-check').click()
  await modal.getByRole('button',{name:'Refresh preview'}).click()
  await modal.locator('textarea').waitFor()
  assert.equal(await modal.locator('textarea').inputValue(),'Check missing input')
  assert.equal(calls.length,1)
})

test('a new question cites the completed comparison without another test run', async t => {
  const {page,modal,panel,input,calls,posts} = await designer(t)
  await modal.getByRole('button',{name:'Generate proposal'}).click()
  await modal.getByRole('button',{name:'Authorize and run'}).click()
  await modal.locator('.test-scores').waitFor()
  assert.deepEqual(await modal.locator('.test-scores strong').allTextContents(),['0/1','1/1'])
  await modal.locator('.test-breakdown summary').click()
  await modal.locator('.test-code summary').click()
  assert.ok(await modal.locator('.test-table').evaluate(el=>el.clientHeight >= el.querySelector('table').offsetHeight))
  await page.keyboard.press('Escape')
  await panel.getByText(/additional test results/).waitFor()
  await panel.locator('.guide-details').click()
  await panel.getByText('Additional test · C1 · Count a zero').waitFor()
  await page.keyboard.press('Escape')
  await input.fill('What does the new test establish?')
  await input.press('Control+Enter')
  await panel.locator('.guide-ref').filter({hasText:'Additional test'}).click()
  await modal.locator('.test-scores').waitFor()
  assert.equal(posts[1].testsDigest,'a'.repeat(64))
  assert.equal(calls.length,2)
})

test('a question that lost its preview is restored for a fresh consent and never auto-sent', async t => {
  const {panel,input,posts,reads} = await open(t,{changed:true})
  await input.fill('What does it prove?')
  await panel.locator('.guide-send').click()
  await panel.locator('.guide-send:enabled').waitFor()
  assert.equal(await input.inputValue(),'What does it prove?')
  assert.match(await panel.locator('.guide-notice').innerText(),/Review the current sources/)
  assert.equal(posts.length,1)
  assert.equal(reads.length,2)
})
