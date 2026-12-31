/* Studio project work using generated fixtures. Only built assets and in-memory requests are available. */
const assert = require('node:assert/strict')
const { before, after, test } = require('node:test')
const path = require('node:path')
const { chromium } = require(require.resolve('playwright', { paths:[path.join(__dirname, '../../tests/rancher-ui')] }))
const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const origin = 'https://studio.test'
const project = 'example/HybridTeam'
const baseCommit = 'c'.repeat(40)
const integration = { site:'github', project, ref:'main',
  catalogRevision:{ name:'github-hybridteam', uid:'pin', version:'1.0.0', generation:2 } }
const connection = { ...integration, id:'github', enabled:1 }
const activities = [
  { id:'issue', kind:'issue', source_key:'42', title:'Keep all reported counts', body:'Read metrics.py.' },
  { id:'commit', kind:'commit', source_key:baseCommit, title:'Report a zero count', body:'Report a zero count\n\nPreserve the source.' },
  { id:'pull', kind:'pull request', title:'Pull request' },
  { id:'public', site:'public-github', connection:'public', title:'Public copy' },
  { id:'wrong', site:'public-github', title:'Wrong site' },
  { id:'stale', connection:'stale', title:'Stale integration' },
  { id:'paused', sourceEnabled:false, title:'Paused source' },
  { id:'other', project:'another/project', title:'Another project' },
].map(e => ({ project, connection:'github', connection_name:'Project on GitHub', site:'github', source_key:'43',
  kind:'issue', sourceRevision:'e'.repeat(64), sourceEnabled:true, refs:[], ...e }))
const brief = { outcome:'Keep zero', context:'Read metrics.py', constraints:'Preserve existing behavior.',
  acceptance:'Count each reported zero.\nExplain the assumptions.' }
const reference = { digest:'9'.repeat(64), title:'Handling missing values', kind:'Case', revision:4, body:'Use known values.' }
const requirements = { source:'brief', preferredAgent:'codex-patch-author', requiredSkills:['revise-code'], materials:'' }
const agent = { name:'codex-patch-author', spec:{category:'Agent', displayName:'Code agent', version:'2.0.0'} }
const agents = [agent, ...Object.entries({
  'project-check-designer':'Project test designer', 'codex-test-designer':'Test designer',
  'codex-delivery-guide':'Delivery guide', 'codex-delivery-reviewer':'Delivery reviewer',
}).map(([name,displayName])=>({name,spec:{category:'Agent',displayName,version:'1.0.0'}}))]
const files = ['metrics', 'reports', 'schema', 'catalog', 'activity', 'criteria', 'evidence', 'summary'].map((name,i) =>
  ({ path:'workspace/hybridteam_workspace/'+name+'.py', reason:['mentioned','related'][i] || 'available', selected:!i }))
const input = { uid:'task-uid', revision:'2', files:[files[0].path], brief, referenceDigest:null, previous:null,
  profile:'8'.repeat(64), confirm:true }
const testSource = [
  'import unittest',
  'from hybridteam_workspace import metrics',
  '',
  'class Counts(unittest.TestCase):',
  '    def test_c1_zero(self):',
  '        self.assertEqual(0, metrics.count([0]))',
  '',
].join('\n')
const elicitor = {agent:'task-elicitor',profile:'sample',relatedIssueTool:'read-linked-issue',
  relatedIssuePermission:'allow-linked-issue-title',effort:'high',model:'sample-model'}

function makeTask(phase='AwaitingConfirmation') {
  return { metadata:{name:'test', uid:input.uid, generation:1, resourceVersion:phase==='Clarifying'?'1':'2',
    annotations:{'hybridteam.local/project-base':baseCommit}},
    spec:{request:'Read metrics.py', requestedBy:'owner'},
    status:{ observedGeneration:1, phase, classification:'engineering', suggestedRequirements:requirements,
      ...(phase==='Clarifying' ? {question:{text:'What should change?'}} : {brief:{...brief}}) } }
}
function design(body=input) {
  return { files:body.files, digest:'4'.repeat(64), attempt:(body.previous || 0)+1,
    brief:body.brief, referenceDigest:body.referenceDigest,
    coverage:{C1:'C1',C2:null}, summary:'Compare the original count to the expected zero.',
    test:'import unittest\n\nclass Counts(unittest.TestCase):\n    def test_c1_zero(self):\n        self.assertEqual(0, count())',
    usage:{inputTokens:1024,outputTokens:256,cachedInputTokens:0},
    ...(body.testSource ? {author:'operator',test:body.testSource,digest:'6'.repeat(64),usage:{}} : {}) }
}
function applyPlan(task, proposal) {
  Object.assign(task.spec,{brief:proposal.brief, projectCheck:proposal.digest, requirements, referenceDigest:proposal.referenceDigest})
  task.metadata.resourceVersion = '3'
  task.status.phase = 'Planned'
  task.status.plan = { ready:true, fingerprint:'f'.repeat(64), projectCheck:proposal.digest, baseCommit,
    deliveryProtocol:'studio-delivery-v1', agent:requirements.preferredAgent,
    origin:task.metadata.annotations['hybridteam.local/project-code']
      ? {kind:'project',key:baseCommit,project,revision:'d'.repeat(64)}
      : {kind:'issue',key:'42',project,revision:activities[0].sourceRevision},
    sourceFiles:proposal.files.map(path=>({path,sha256:'7'.repeat(64)})),
    check:{module:'test_project_4444444444444444',sha256:'5'.repeat(64),dependencies:[],coverage:proposal.coverage},
    ...(proposal.author ? {checkAuthor:proposal.author} : {}),
    components:[{ category:'Model',name:'model',version:'sample-model',settings:{requestedModel:'sample-model'} },
      { category:'Tool',name:'python-unittest',displayName:'Python unittest',version:'1.0.0' }],
    kubernetes:{target:'sample',namespace:'test-ns',image:'example-image',deadlineSeconds:600,checkDeadlineSeconds:60,
      destinationSha256:'b'.repeat(64),workerSha256:'a'.repeat(64)} }
}

let browser
before(async () => { browser = await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE_PATH}) })
after(async () => { await browser?.close() })

async function studio(t, route='task/test', {locale='en-US', width=1366, session={}, prepare}={}) {
  const issues = [], posts = []
  const state = { task:makeTask(), calls:0, scope:{ project,baseCommit,files,agent:'project-check-designer',
    model:'sample-model',effort:'high',profile:input.profile,enabled:true,proposal:null,state:'idle',attempt:null } }
  prepare?.(state)
  const page = await browser.newPage({ offline:true, serviceWorkers:'block', locale, viewport:{width,height:910} })
  page.setDefaultTimeout(6000)
  page.on('pageerror',error=>issues.push(error.message))
  t.after(async () => {
    await page.close()
    assert.deepEqual(issues,[])
  })
  const reads = {
    '/api/session':{ codexPilot:true, projectWork:true, projectName:'Example', owner:'owner', display:'Owner',
      namespace:'example', readTasks:true, editTasks:true,
      codexScope:{project,kind:'project',key:'main'}, codexDelivery:true, codexRunEnabled:true,
      documentTasks:true,author:true,...session },
    '/api/catalog':agents, '/api/tasks':[], '/api/memory/references':[reference],
    '/api/connections':{integrations:[integration],connections:[connection,
      {...connection,id:'stale',catalogRevision:{...integration.catalogRevision,generation:1}},
      {...connection,id:'public',site:'public-github',catalogRevision:null}]},
  }
  await page.context().route('**/*', async route => {
    const req = route.request(), url = new URL(req.url()), key = url.pathname
    const json = data => route.fulfill({json:data})
    if (url.origin===origin && req.method()==='GET') {
      if (key==='/' || key.startsWith('/assets/')) return route.fulfill({path:path.join(dist,key==='/'?'index.html':key)})
      if (key==='/api/tasks/test') return json(state.task)
      if (key==='/api/tasks/test/scope') {
        state.calls++
        return json(state.scope)
      }
      if (key==='/api/activity') return json(activities.filter(item=>!url.search || item.id===url.searchParams.get('item')))
      if (reads[key]) return json(reads[key])
    }
    if (url.origin===origin && req.method()==='POST') {
      const body=req.postDataJSON()
      posts.push({key,body})
      if (key==='/api/tasks') {
        state.task=makeTask('Clarifying')
        if (posts.filter(post=>post.key===key).length>1) state.task.metadata.uid='another-task'
        Object.assign(state.scope,{state:'idle',proposal:null,attempt:null})
        state.task.spec.request=body.request
        if (body.projectCode) state.task.metadata.annotations['hybridteam.local/project-code']='true'
        if (body.source) Object.assign(state.task.metadata.annotations,{'hybridteam.local/source':body.source,
          'hybridteam.local/source-revision':body.sourceRevision,'hybridteam.local/connection':connection.id})
        if (!body.source && !body.projectCode) state.task.status.classification='document'
        return json(state.task)
      }
      if (key==='/api/tasks/test/actions') {
        if (body.action==='reply') {
          const annotations=state.task.metadata.annotations
          state.task=makeTask()
          state.task.metadata.annotations=annotations
          state.task.metadata.uid=body.uid
          state.task.status.brief.acceptance=''
        } else if (body.action==='plan') applyPlan(state.task,state.scope.proposal)
        else if (body.action==='run') state.task.status.phase='Running'
        else issues.push(body.action)
        return json(state.task)
      }
      if (key==='/api/tasks/test/scope') {
        if (body.previous!==state.scope.attempt) {
          issues.push('The submission was not bound to the last reviewed attempt.')
          return route.fulfill({status:409,json:{detail:'attempt changed'}})
        }
        if (state.failure) {
          const code=state.failure
          state.failure=0
          if (code===409) {
            state.task.metadata.resourceVersion='4'
            if (state.newAttempt) state.scope.attempt=state.newAttempt
          }
          if (code===502) Object.assign(state.scope,{state:'failed',failure:'invalid',attempt:(body.previous || 0)+1})
          return route.fulfill({status:code,json:{detail:state.detail || 'internal diagnostic'}})
        }
        const proposal=design(body)
        Object.assign(state.scope,{ state:'ready',proposal,attempt:proposal.attempt })
        if (state.lost) return route.abort()
        return json(proposal)
      }
    }
    issues.push(req.method()+' '+key)
    return route.abort()
  })
  await page.goto(origin+'/#/'+route)
  return { page, posts, state, button:name=>page.getByRole('button',{name,exact:true}) }
}
async function capture(page,selector,name) {
  const panel = page.locator(selector)
  await panel.waitFor()
  await page.evaluate(()=>document.fonts.ready)
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),name)
  assert.ok(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth),name)
  if (process.env.HT_PROJECT_WORK_SHOTS)
    await panel.screenshot({path:path.join(process.env.HT_PROJECT_WORK_SHOTS,name+'.png')})
}

test('only the pinned GitHub issue and commit can start project work, including direct links', async t => {
  const {page,posts,button} = await studio(t,'activity',{locale:'pt-BR',width:390,session:{elicitor}})
  const links = page.getByRole('link',{name:'Iniciar tarefa'})
  await links.first().waitFor()
  assert.deepEqual(await links.evaluateAll(all=>all.map(link=>link.getAttribute('href'))),
    ['#/studio?source=issue','#/studio?source=commit'])
  await capture(page,'.cx','atividades-390')
  for (const item of activities.slice(2)) {
    await page.goto(origin+'/#/studio?source='+item.id)
    await page.getByText(/Escolha uma issue ou um commit da conexão ativa/).waitFor()
    assert.ok(await button('Criar tarefa').isDisabled())
    assert.equal(posts.length,0)
  }
  await page.goto(origin+'/#/activity')
  await links.first().press('Enter')
  const request = page.locator('#task-request')
  await page.locator('.draft-label').waitFor()
  assert.match(await request.inputValue(),/Keep all reported counts/)
  await request.fill('Ajustar o cálculo em metrics.py.')
  await request.press('Control+Enter')
  await page.locator('#reply').waitFor()
  assert.equal(posts[0].body.source,'issue')
  assert.equal(posts[0].body.sourceRevision,activities[0].sourceRevision)
  assert.equal(posts[0].body.projectCode,undefined)
  await page.locator('#reply').fill('Contar zero')
  await page.locator('#linked-issue-scope').waitFor()
  await button('Continuar manualmente').click()
  await page.getByRole('checkbox',{name:/metrics.py/}).waitFor()
  assert.ok(await button('Gerar verificações').isDisabled())
  await page.getByLabel('Critérios de aceite').fill(brief.acceptance)
  await capture(page,'#project-scope','selecao-390')
  await button('Gerar verificações').press('Enter')
  await page.getByText('Conferir teste gerado').waitFor()
  await capture(page,'#project-scope','proposta-390')
  await button('Confirmar pedido e planejar').click()
  await page.locator('#codex-scope:focus').waitFor()
  await page.getByText('Teste deste plano',{exact:true}).click()
  await capture(page,'#codex-scope','plano-390')
  await page.locator('#codex-scope').getByText('Detalhes técnicos').click()
  await page.getByText('Issue importada',{exact:true}).waitFor()
  assert.equal(posts.length,4)
  assert.equal(posts.at(-1).body.projectCheck,design(posts[2].body).digest)
})

test('internal code and document drafts stay distinct, one reviewed design binds each plan and run', async t => {
  const {page,posts,state,button}=await studio(t,'studio',{session:{elicitor}})
  await button('New task').press('Enter')
  await capture(page,'.entry-points','entry-1366')
  await button(/Document or analysis/).click()
  const editor=page.locator('#task-request')
  await editor.fill('Write a short report')
  await button(/Internal code request/).click()
  assert.equal(await editor.inputValue(),'')
  await editor.fill('Refine metrics.py')
  await button(/Document or analysis/).click()
  assert.equal(await editor.inputValue(),'Write a short report')
  await button(/Internal code request/).press('Enter')
  assert.equal(await editor.inputValue(),'Refine metrics.py')
  await editor.press('Control+Enter')
  await page.locator('#reply').fill(brief.outcome)
  assert.deepEqual(posts[0].body,{key:posts[0].body.key,projectCode:true,request:'Refine metrics.py'})
  assert.equal(await page.locator('#linked-issue-scope').count(),0)
  await button('Continue manually').click()
  await page.getByLabel('Acceptance criteria').fill(brief.acceptance)
  const plan=button('Confirm brief & plan')
  const generate=button('Generate checks')
  const search = page.getByRole('searchbox',{name:'Find an authorized file'})
  await search.fill('criteria')
  await search.press('Enter')
  await page.getByRole('checkbox',{name:/criteria.py/}).press('Space')
  await search.fill('')
  await button('Show selected').click()
  assert.equal(await page.getByRole('checkbox').count(),2)
  await button('Show all').click()
  await page.getByText('Files for the model · 2').click()
  assert.match(await page.locator('.consent').innerText(),/metrics.py[\s\S]*criteria.py/)
  assert.ok(await plan.isDisabled())
  assert.equal(posts.length,2)
  await capture(page,'#project-scope','selection-1366')
  await generate.press('Enter')
  await page.getByText('Coverage by criterion').press('Enter')
  await page.getByText('C2 · Human review').waitFor()
  await page.getByText('Inspect generated test').press('Enter')
  await page.getByText(/1024 input.*256 output.*0 cached input/).waitFor()
  assert.equal(await page.locator('#project-scope textarea').count(),0)
  assert.deepEqual(posts.at(-1),{key:'/api/tasks/test/scope',body:{...input,files:[files[0].path,files[5].path]}})
  await capture(page,'#project-scope','checks-1366')
  assert.ok(await plan.isEnabled())
  const outcome = page.getByLabel('Outcome',{exact:true})
  await outcome.fill('Edited outcome')
  assert.ok(await plan.isDisabled())
  await button('Restore proposal inputs').click()
  assert.equal(await outcome.inputValue(),brief.outcome)
  await plan.click()
  await page.locator('#codex-scope:focus').waitFor()
  const run=button('Run on Kubernetes')
  await page.getByText(/Authorize this plan in/).waitFor()
  await page.locator('#codex-scope').getByText('Technical details').click()
  await page.getByText('Project revision',{exact:true}).waitFor()
  assert.doesNotMatch(await page.locator('#codex-scope').innerText(),/Imported issue|Import revision/)
  assert.deepEqual(posts.at(-1).body,{uid:input.uid,revision:'2',action:'plan',brief,requirements,
    projectCheck:state.scope.proposal.digest})
  await page.getByRole('checkbox',{name:/metrics.py/}).uncheck()
  assert.ok(await run.isDisabled())
  await button('Discard edits').click()
  assert.ok(await run.isEnabled())
  await page.reload()
  await page.getByText(/Authorize this plan in/).waitFor()
  assert.ok(await run.isEnabled())
  await run.click()
  await page.locator('#codex-running').waitFor()
  assert.deepEqual(posts.at(-1).body,{action:'run',uid:input.uid,revision:'3',planDigest:state.task.status.plan.fingerprint})
  assert.equal(posts.length,5)
  await page.goto(origin+'/#/studio')
  await button('New task').click()
  await button(/Internal code request/).click()
  await editor.fill('A second code request')
  await button('Start a task').click()
  await page.locator('#reply').fill(brief.outcome)
  await button('Continue manually').click()
  await page.getByLabel('Acceptance criteria').fill(brief.acceptance)
  await generate.click()
  await page.getByText('Inspect generated test').waitFor()
  assert.equal(posts.at(-1).body.uid,'another-task')
  await plan.click()
  await page.getByText(/Authorize this plan in/).waitFor()
  assert.ok(await run.isEnabled())
  assert.equal(posts.filter(p=>p.key.endsWith('/scope')).length,2)
})

test('the Portuguese Studio distinguishes both test designers and preserves document creation at 320px', async t => {
  const {page,posts,button}=await studio(t,'studio',{locale:'pt-BR',width:320})
  await button('Nova tarefa').click()
  await page.getByText('Agente de testes iniciais',{exact:true}).waitFor()
  await page.getByText('Agente de testes adicionais',{exact:true}).waitFor()
  await page.getByText('Revisor da entrega',{exact:true}).waitFor()
  await page.getByText('Guia da entrega',{exact:true}).waitFor()
  await capture(page,'.entry-points','entrada-320')
  await capture(page,'.profile-panel','agentes-320')
  await button(/Documento ou análise/).click()
  await page.locator('#task-request').fill('Explicar os resultados da revisão')
  await button('Criar tarefa').click()
  await page.locator('#reply').waitFor()
  assert.equal(posts.length,1)
  assert.deepEqual(posts[0].body,{request:'Explicar os resultados da revisão',key:posts[0].body.key,source:null})
  assert.equal(await page.locator('#project-scope').count(),0)
})

test('changing a reviewed reference invalidates the checks and a newer design blocks an older plan', async t => {
  const {page,posts,button,state}=await studio(t,'task/test',{session:{proposeCases:true,localMemory:true}})
  const selection=page.getByLabel('Reviewed reference (optional)')
  await selection.selectOption(reference.digest)
  await page.getByText('Full reviewed reference · Handling missing values').waitFor()
  await button('Generate checks').click()
  await page.getByText('Inspect generated test').waitFor()
  assert.deepEqual(posts[0].body,{...input,referenceDigest:reference.digest})
  await selection.selectOption('')
  assert.ok(await button('Confirm brief & plan').isDisabled())
  await button('Restore proposal inputs').click()
  assert.equal(await selection.inputValue(),reference.digest)
  await button('Confirm brief & plan').click()
  await page.getByText(/Authorize this plan in/).waitFor()
  assert.equal(posts[1].body.referenceDigest,reference.digest)
  state.scope.proposal.digest='1'.repeat(64)
  await page.reload()
  await button('Review files and checks').waitFor()
  const run=button('Run on Kubernetes')
  assert.ok(await run.isDisabled())
  assert.equal(await button('Discard edits').count(),0)
  await button('Review files and checks').press('Enter')
  await page.locator('#project-scope:focus').waitFor()
  await button('Rebuild configuration').click()
  await page.getByText(/Authorize this plan in/).waitFor()
  assert.equal(posts[2].body.projectCheck,state.scope.proposal.digest)
  assert.ok(await run.isEnabled())
})

test('scope conflicts preserve edits, and failure or a lost response never causes an automatic model retry', async t => {
  const {page,posts,state,button}=await studio(t)
  const generate=button('Generate checks'), plan=button('Confirm brief & plan')
  const outcome=page.getByLabel('Outcome',{exact:true})
  const second=page.getByRole('checkbox',{name:/reports.py/})
  await outcome.fill('Keep edited outcome')
  await second.check()
  state.failure=409
  await generate.click()
  await page.locator('#project-scope:not([aria-busy=true]) button.btn:enabled').waitFor()
  assert.equal(posts.length,1)
  assert.equal(await outcome.inputValue(),'Keep edited outcome')
  assert.ok(await second.isChecked())
  assert.ok(await plan.isDisabled())
  state.failure=502
  await generate.click()
  await page.getByText(/Retrying authorizes a new request/).waitFor()
  assert.match(await page.locator('#project-scope').innerText(),/did not meet the project requirements/)
  assert.equal(posts[1].body.revision,'4')
  assert.ok(await plan.isDisabled())
  assert.equal(posts.length,2)
  state.lost=true
  await generate.click()
  await page.getByText('Inspect generated test').waitFor()
  assert.equal(posts[2].body.previous,1)
  assert.ok(await plan.isEnabled())
  assert.equal(posts.length,3)
  state.lost=false
  await outcome.fill('Another edit')
  await generate.click()
  await page.getByText('Inspect generated test').waitFor()
  assert.equal(posts[3].body.previous,2)
  await outcome.fill('Permission changed')
  state.failure=403
  await generate.click()
  await page.getByText(/no longer have permission/).waitFor()
  assert.doesNotMatch(await page.locator('body').innerText(),/internal diagnostic/)
  assert.equal(await generate.count(),0)
  assert.ok(await plan.isDisabled())
  assert.equal(posts.length,5)
  assert.equal(posts[4].body.previous,3)
})

test('an in-flight design is recovered by GET only, with the saved plan independent of revision polling', async t => {
  const {page,posts,state,button}=await studio(t,'task/test',{prepare:state=>{state.scope.state='running'; state.scope.attempt=1}})
  await page.getByText(/preparing checks/).waitFor()
  assert.equal(await button('Generate checks').count(),0)
  assert.ok(await button('Confirm brief & plan').isDisabled())
  Object.assign(state.scope,{state:'ready',proposal:design()})
  await page.getByText('Inspect generated test').waitFor()
  assert.ok(await button('Confirm brief & plan').isEnabled())
  assert.equal(posts.length,0)
  assert.ok(state.calls>=2)
})

test('after timeouts a supplied test is validated only on request, preserving edits through rejection and conflict', async t => {
  const {page,posts,state,button}=await studio(t,'task/test',{locale:'pt-BR',width:390,
    prepare:state=>Object.assign(state.scope,{state:'failed',failure:'timeout',attempt:2})})
  const scope=page.locator('#project-scope')
  const plan=button('Confirmar pedido e planejar'), validate=button('Validar teste')
  const editor=page.getByLabel('Módulo Python unittest')
  await scope.getByText(/atingiu o limite de tempo/).waitFor()
  assert.equal(await editor.count(),0)
  await button('Usar meu teste').press('Enter')
  await page.locator('#operator-test:focus').waitFor()
  assert.ok(await validate.isDisabled())
  assert.equal(await button('Gerar verificações').count(),0)
  assert.match(await scope.innerText(),/test_c1_.*test_c2_/)
  assert.match(await scope.innerText(),/não executa o teste nem chama o modelo/)
  await scope.getByText('Critérios e importações').press('Enter')
  await scope.getByText('from hybridteam_workspace import metrics',{exact:true}).waitFor()
  await editor.fill('import unavailable')
  await editor.press('Enter')
  assert.equal(posts.length,0)
  assert.ok(await plan.isDisabled())
  state.failure=422
  await validate.press('Enter')
  await scope.getByText(/Confira a estrutura do teste/).waitFor()
  assert.doesNotMatch(await scope.innerText(),/internal diagnostic|cobrança/)
  assert.deepEqual(posts[0].body,{...input,previous:2,testSource:'import unavailable\n',confirm:false})
  assert.equal(await editor.inputValue(),'import unavailable\n')
  assert.ok(await plan.isDisabled())
  await editor.fill(testSource)
  assert.ok(await editor.evaluate(el=>el.scrollWidth<=el.clientWidth))
  await capture(page,'#project-scope','teste-manual-390')
  state.failure=409
  state.newAttempt=7
  await validate.click()
  await scope.getByText(/valide o teste novamente/).waitFor()
  await page.locator('#project-scope:not([aria-busy=true]) #operator-test:enabled').waitFor()
  assert.equal(posts.length,2)
  assert.equal(await editor.inputValue(),testSource)
  assert.ok(await plan.isDisabled())
  assert.deepEqual(posts[1].body,{...input,previous:2,testSource,confirm:false})
  await validate.click()
  await scope.getByText('Conferir teste fornecido').press('Enter')
  assert.deepEqual(posts[2],{key:'/api/tasks/test/scope',body:{...input,revision:'4',previous:7,testSource,confirm:false}})
  assert.equal(await scope.locator('pre').textContent(),testSource)
  assert.match(await scope.innerText(),/Teste fornecido pelo responsável pela tarefa/)
  assert.doesNotMatch(await scope.innerText(),/Agente de testes|Tokens|sample-model|teste gerado/)
  await capture(page,'#project-scope','teste-validado-390')
  await plan.click()
  await page.locator('#codex-scope:focus').waitFor()
  await page.locator('#codex-scope').getByText('Teste do responsável · Python unittest').waitFor()
  assert.equal(posts.length,4)
  assert.deepEqual(posts[3].body,{uid:input.uid,revision:'4',action:'plan',brief,requirements,projectCheck:'6'.repeat(64)})
})

test('editing the proposed test blocks both plan and run until cancellation or validation and a matching plan', async t => {
  const {page,posts,state,button}=await studio(t,'task/test',{prepare:state=>{
    Object.assign(state.scope,{state:'ready',proposal:design(),attempt:1})
    applyPlan(state.task,state.scope.proposal)
  }})
  const scope=page.locator('#project-scope')
  const run=button('Run on Kubernetes'), rebuild=button('Rebuild configuration')
  const editor=page.getByLabel('Python unittest module'), edit=button('Edit test')
  await scope.getByText('Inspect generated test').waitFor()
  assert.ok(await run.isEnabled())
  await edit.press('Enter')
  assert.equal(await editor.inputValue(),design().test)
  assert.ok(await run.isDisabled())
  assert.ok(await rebuild.isDisabled())
  assert.equal(await button('Discard edits').count(),0)
  await editor.fill(testSource)
  await scope.getByRole('button',{name:'Cancel'}).press('Enter')
  assert.ok(await run.isEnabled())
  assert.equal(await editor.count(),0)
  assert.ok(await edit.evaluate(el=>el===document.activeElement))
  await edit.press('Enter')
  assert.equal(await editor.inputValue(),design().test)
  await editor.fill(testSource)
  assert.equal(posts.length,0)
  state.lost=true
  await button('Validate test').click()
  await scope.getByText('Inspect supplied test').waitFor()
  assert.deepEqual(posts.map(p=>p.body),[{...input,revision:'3',previous:1,testSource,confirm:false}])
  assert.doesNotMatch(await scope.innerText(),/designer|tokens|generated test|sample-model|billed/i)
  assert.ok(await run.isDisabled())
  assert.ok(await rebuild.isEnabled())
  await rebuild.click()
  await page.locator('#codex-scope:focus').waitFor()
  await page.locator('#codex-scope').getByText('Owner’s test · Python unittest').waitFor()
  assert.equal(posts[1].body.projectCheck,'6'.repeat(64))
  assert.equal(posts[1].body.testSource,undefined)
  assert.ok(await run.isEnabled())
  await page.reload()
  await scope.getByText('Inspect supplied test').waitFor()
  await edit.click()
  assert.equal(await editor.inputValue(),testSource)
  assert.ok(await run.isDisabled())
  assert.equal(posts.length,2)
})

test('a missing dependency blocks the model before billing, with no retry or diagnostic leak', async t => {
  const {page,posts,state,button}=await studio(t)
  const scope=page.locator('#project-scope')
  state.failure=422
  state.detail='Required import hybridteam_workspace.drivers is outside the authorized test environment.'
  await button('Generate checks').click()
  await scope.getByText(/No model request was made or charged/).waitFor()
  assert.match(await scope.innerText(),/hybridteam_workspace.drivers/)
  assert.doesNotMatch(await scope.innerText(),/outside the authorized test environment|may have been billed/)
  assert.ok(await button('Confirm brief & plan').isDisabled())
  assert.deepEqual(posts.map(p=>p.body),[input])
  await button('Use my test').click()
  await page.getByLabel('Python unittest module').fill(testSource)
  state.failure=422
  await button('Validate test').click()
  await scope.getByText(/does not allow the required import/).waitFor()
  assert.equal(await page.getByLabel('Python unittest module').inputValue(),testSource)
  assert.deepEqual(posts[1].body,{...input,testSource,confirm:false})
  assert.equal(posts.length,2)
})

for (const [width,locale] of [[320,'pt-BR'],[1366,'en-US']]) {
  test('a commit is a reference until the owner chooses a new request at '+width+'px', async t => {
    const pt=locale==='pt-BR'
    const {page,posts,button}=await studio(t,'studio?source=commit',{width,locale})
    const item=activities[1], editor=page.locator('#task-request')
    const insert=button(pt?'Usar mensagem do commit':'Use commit message')
    await insert.waitFor()
    assert.equal(await editor.inputValue(),'')
    assert.ok(await button(pt?'Criar tarefa':'Start a task').isDisabled())
    const origin=page.locator('section.source')
    await origin.getByText('Commit · GitHub',{exact:true}).waitFor()
    await origin.getByText(item.title,{exact:true}).waitFor()
    for (const id of [item.source_key,item.sourceRevision])
      assert.equal(await origin.getByText(id,{exact:true}).isVisible(),false)
    await origin.locator('summary').press('Enter')
    for (const id of [item.source_key,item.sourceRevision]) await origin.getByText(id,{exact:true}).waitFor()
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    await origin.locator('summary').press('Space')
    await insert.press('Enter')
    assert.equal(await editor.inputValue(),item.body)
    assert.equal(await insert.count(),0)
    const goal='Verify negative values in metrics.py.'
    await editor.fill(goal)
    await button(pt?'Atualizar origem':'Refresh source').click()
    await page.locator('section.source button:enabled').first().waitFor()
    assert.equal(await editor.inputValue(),goal)
    assert.equal(posts.length,0)
    await editor.press('Control+Enter')
    await page.locator('#reply').waitFor()
    assert.equal(posts.length,1)
    assert.deepEqual(posts[0].body, {key:posts[0].body.key,source:item.id,sourceRevision:item.sourceRevision,request:goal})
  })
}
