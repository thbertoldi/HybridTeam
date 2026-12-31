/* Built Studio assets and synthetic API responses, with all other traffic blocked. */
const assert = require('node:assert/strict')
const path = require('node:path')
const { after, before, test } = require('node:test')
const { chromium } = require(require.resolve('playwright', {paths:[path.join(__dirname,'../../tests/rancher-ui')]}))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname,'../ui/dist'))
const host = 'https://studio.test'
const name = 'sample-task', taskPath = '/api/tasks/'+name, endpoint = taskPath+'/project-check'
const execution = 'ht-'+'a'.repeat(32), projectCheck = '1'.repeat(64), preview = '5'.repeat(64)
const baseCommit = 'b'.repeat(40), commit = 'c'.repeat(40)
const cluster = 'sample-cluster', namespace = 'test-namespace'
const files = ['workspace/hybridteam_workspace/metrics.py','workspace/hybridteam_workspace/metrics_support_for_all_reports.py']
const coverage = {C1:'C1',C2:null}
const snapshot = {execution,preview,baseCommit,commit,cluster,namespace,files,coverage,latest:null}
const completed = {commit,state:'completed',checks:{C1:true,C2:null},suitePassed:true,cleaned:true,created:1781050000,failure:null}
const running = {...completed,state:'running',checks:{},suitePassed:null,cleaned:null}

function delivery() {
  const kubernetes = {target:cluster,namespace}
  return {
    metadata:{name,uid:'fixture',generation:1,resourceVersion:'4'},
    spec:{requestedBy:'operator',request:'Preserve a reported zero',projectCheck},
    status:{
      phase:'Succeeded',classification:'engineering',observedGeneration:1,executionId:execution,
      plan:{projectCheck,baseCommit,kubernetes,agent:'codex-patch-author',check:{module:'test_counts',coverage},
        deliveryProtocol:'studio-delivery-v1',sourceFiles:[{path:files[0]}]},
      run:{executionId:execution,kubernetes,codeChange:{changedFiles:[files[0]]},
        checks:[{label:'Original · test_counts',passed:true,observed:'Assertion failed'},
          {label:'Candidate · test_counts',passed:true}],
        result:'Keep a reported zero.',
        delivery:{suitePassed:true,evidence:[{criterion:'C1',originalPassed:false,candidatePassed:true}]}},
    },
    deliveryReview:{digest:'d'.repeat(64),criteria:[{id:'C1',text:'Count zero values.'},{id:'C2',text:'Explain the result.'}],
      profiles:['change'],inputs:[],items:[],proposals:[]},
  }
}

let browser
before(async()=>{browser=await chromium.launch({executablePath:process.env.CHROMIUM_EXECUTABLE_PATH})})
after(async()=>{await browser?.close()})

async function studio(t, locale='en-US', width=1366) {
  const page = await browser.newPage({offline:true,serviceWorkers:'block',locale,viewport:{width,height:860}})
  page.setDefaultTimeout(6500)
  const issues=[], requests=[]
  const state = {task:delivery(), read:{json:snapshot}, write:{json:{...snapshot,latest:completed,preview:'6'.repeat(64)}}}
  t.after(async()=>{
    state.release?.()
    await page.close()
    assert.deepEqual(issues,[])
  })
  page.on('pageerror',e=>issues.push(e.message))
  await page.context().route('**/*',async route=>{
    const request=route.request(), url=new URL(request.url()), method=request.method(), key=url.pathname
    if (url.origin===host && !url.search) {
      if (key===endpoint && ['GET','POST'].includes(method)) {
        requests.push(request)
        if (state.pause===method) await new Promise(resolve=>{state.release=resolve})
        const response = method==='GET' ? state.read : state.write
        if (!response) return route.abort()
        return route.fulfill(response)
      }
      if (method==='GET') {
        if (key==='/' || key.startsWith('/assets/')) return route.fulfill({path:path.join(dist,key==='/'?'index.html':key)})
        if (key==='/api/session') return route.fulfill({json:{owner:'operator',display:'Operator',namespace:'sample',
          projectName:'Sample project',codexPilot:true,projectWork:true,codexScope:{kind:'project',project:'sample/repo',key:'main'},
          codexDelivery:true,readTasks:true,editTasks:true}})
        if (key==='/api/catalog') return route.fulfill({json:[]})
        if (key===taskPath) return route.fulfill({json:state.task})
      }
    }
    issues.push(method+' '+key)
    return route.abort()
  })
  await page.goto(host+'/#/task/'+name)
  const pt = locale==='pt-BR'
  const tab = page.getByRole('button',{name:pt?'Testes':'Tests',exact:true})
  await tab.click()
  const panel=page.locator('.project-recheck')
  const summary=panel.locator(':scope > summary')
  await summary.waitFor()
  assert.equal(await summary.innerText(),pt?'O que passa em main?':'What passes on main?')
  assert.ok(await panel.evaluate(el=>el.previousElementSibling?.classList.contains('review-test-source')))
  assert.equal(requests.length,0)
  const button=name=>panel.getByRole('button',{name,exact:true})
  const run=button(pt?'Testar em main':'Test on main')
  const refresh=button(pt?'Atualizar':'Refresh')
  return {page,tab,panel,summary,run,refresh,state,requests,methods:()=>requests.map(req=>req.method())}
}

async function capture(page,panel,name) {
  await page.evaluate(()=>document.fonts.ready)
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
  assert.ok(await panel.evaluate(el=>el.scrollWidth<=el.clientWidth))
  if (!process.env.HT_PROJECT_RECHECK_SHOTS) return
  const original=page.viewportSize()
  await page.setViewportSize({...original,height:1720})
  await page.locator('.toggle-size').click()
  await panel.screenshot({path:path.join(process.env.HT_PROJECT_RECHECK_SHOTS,name+'.png')})
  await page.locator('.toggle-size').click()
  await page.setViewportSize(original)
}

async function checkButtonPosition(button) {
  const bounds=await button.evaluate(el=>{
    const viewport=el.closest('.desk-view').getBoundingClientRect(), action=el.getBoundingClientRect()
    return {top:action.top-viewport.top,bottom:viewport.bottom-action.bottom}
  })
  assert.ok(bounds.top>=-1 && bounds.bottom>=-1,JSON.stringify(bounds))
}

function confirmed(request, token) {
  const body=request.postDataJSON()
  assert.equal(request.headers()['x-hybridteam-workspace'],'1')
  assert.match(body.requestId,/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/)
  assert.deepEqual(body,{execution,preview:token,requestId:body.requestId,confirm:true})
  return body.requestId
}

for (const [locale,width] of [['pt-BR',320],['en-US',1366]]) {
  test('read-only preview, keyboard authorization and one Job per confirmation at '+width+'px',async t=>{
    const {page,panel,summary,run,refresh,state,requests,methods}=await studio(t,locale,width)
    const pt=locale==='pt-BR'
    await summary.press('Enter')
    await run.waitFor()
    if (width>1000) await checkButtonPosition(run)
    assert.deepEqual(methods(),['GET'])
    assert.equal(requests[0].postData(),null)
    assert.match(await panel.innerText(),/cccccccccc/)
    assert.doesNotMatch(await panel.innerText(),/ht-aaaa|5555555555/)
    const effect=await page.locator('#'+await run.getAttribute('aria-describedby')).innerText()
    assert.ok(effect.includes(cluster) && effect.includes(namespace))
    assert.match(effect,pt?/1 Job no Kubernetes · 0 chamadas ao modelo/:/1 Kubernetes Job · 0 model calls/)
    assert.match(effect,pt?/merge nem uma implantação/:/merge or deployment/)
    const filesSummary=panel.locator('.recheck-files summary')
    await filesSummary.press('Enter')
    for (const file of files) assert.ok((await panel.innerText()).includes(file))
    assert.ok((await panel.innerText()).includes(baseCommit.slice(0,10)))
    await capture(page,panel,'preview-'+width)
    await filesSummary.click()
    assert.deepEqual(methods(),['GET'])
    state.pause='POST'
    const pending=page.waitForRequest(r=>r.url()===host+endpoint && r.method()==='POST')
    await run.press('Enter')
    await pending
    assert.ok(await run.isDisabled())
    assert.ok(await refresh.isDisabled())
    await run.evaluate(el=>el.click())
    assert.deepEqual(methods(),['GET','POST'])
    const first=confirmed(requests[1],preview)
    state.pause=''
    state.release()
    await panel.getByText(pt?'C1 · Passou':'C1 · Passed').waitFor()
    if (width>1000) await checkButtonPosition(run)
    assert.match(await panel.innerText(),pt?/C2 · Sem teste automático/:/C2 · No automated test/)
    assert.match(await panel.innerText(),pt?/conjunto completo de testes passou/:/Full suite passed/)
    await capture(page,panel,'passed-'+width)
    state.write={json:{...snapshot,latest:{...completed,suitePassed:false,checks:{C1:false,C2:null}}}}
    await run.click()
    await panel.getByText(pt?'C1 · Falhou':'C1 · Failed').waitFor()
    assert.match(await panel.innerText(),pt?/conjunto completo de testes falhou/:/Full suite failed/)
    assert.notEqual(confirmed(requests[2],'6'.repeat(64)),first)
    assert.deepEqual(methods(),['GET','POST','POST'])
  })
}

test('a 409 refreshes main without retrying, labels older results and blocks another Job while running',async t=>{
  const {page,panel,summary,run,refresh,state,requests,methods}=await studio(t,'pt-BR',390)
  await summary.click()
  await run.waitFor()
  const newer={...snapshot,commit:'d'.repeat(40),preview:'8'.repeat(64)}
  state.read={json:{...newer,latest:completed}}
  state.write={status:409,json:{detail:'private diagnostic'}}
  await run.click()
  await panel.getByText(/outra revisão de main/).waitFor()
  assert.match(await panel.innerText(),/dados do teste mudaram/)
  assert.match(await panel.innerText(),/dddddddddd[\s\S]*cccccccccc/)
  assert.doesNotMatch(await panel.innerText(),/private diagnostic/)
  assert.deepEqual(methods(),['GET','POST','GET'])
  confirmed(requests[1],preview)
  await capture(page,panel,'older-390')
  state.read={json:{...newer,latest:{...running,commit:newer.commit}}}
  await refresh.click()
  await panel.getByText(/Teste em execução/).waitFor()
  assert.ok(await run.isDisabled())
  assert.ok(await refresh.isEnabled())
  await run.evaluate(el=>el.click())
  assert.deepEqual(methods(),['GET','POST','GET','GET'])
  state.read={json:{...newer,latest:{...completed,commit:newer.commit}}}
  await refresh.click()
  await panel.getByText('C1 · Passou').waitFor()
  assert.doesNotMatch(await panel.innerText(),/outra revisão/)
  state.write={json:{...newer,latest:{...completed,commit:newer.commit}}}
  await run.click()
  await panel.locator('button.btn:enabled').waitFor()
  assert.deepEqual(methods(),['GET','POST','GET','GET','GET','POST'])
  confirmed(requests.at(-1),newer.preview)
})

test('a lost response is read back once and operational failures are distinct from failed assertions',async t=>{
  const {panel,summary,run,refresh,state,methods}=await studio(t)
  await summary.click()
  await run.waitFor()
  state.write=null
  state.read={json:{...snapshot,latest:running}}
  await run.click()
  await panel.getByText(/The Job may have started/).waitFor()
  assert.ok(await run.isDisabled())
  assert.deepEqual(methods(),['GET','POST','GET'])
  for (const [failure,expected] of [['cluster',/complete the Job/],['authorization',/confirm permission/],
    ['verification',/verify the test results/],[null,/Run interrupted/]]) {
    state.read={json:{...snapshot,latest:{...running,state:failure?'failed':'interrupted',failure,cleaned:false}}}
    await refresh.click()
    await panel.getByText(expected).waitFor()
    assert.match(await panel.innerText(),/Job cleanup unconfirmed/)
    assert.doesNotMatch(await panel.innerText(),/Full suite failed|C1 · Failed/)
  }
  assert.equal(methods().filter(method=>method==='POST').length,1)
})

test('the same main revision still requires a warning if the test environment changed',async t=>{
  const {page,panel,summary,run,state,methods}=await studio(t,'pt-BR',1440)
  await page.setViewportSize({width:1440,height:1000})
  state.read={json:{...snapshot,coverage:{C1:'C1',C2:'C2',C3:'C3'},
    latest:{...completed,environmentChanged:true,checks:{C1:true,C2:true,C3:true}}}}
  await summary.click()
  await panel.getByText('A execução anterior usou outro ambiente de testes.').waitFor()
  assert.doesNotMatch(await panel.innerText(),/outra revisão de main/)
  await checkButtonPosition(run)
  if (process.env.HT_PROJECT_RECHECK_SHOTS) await page.locator('.desk-view').screenshot({
    path:path.join(process.env.HT_PROJECT_RECHECK_SHOTS,'environment-1440.png')})
  state.write={json:{...snapshot,latest:{...completed,environmentChanged:false}}}
  await run.click()
  await panel.getByText('C2 · Sem teste automático').waitFor()
  assert.doesNotMatch(await panel.innerText(),/outro ambiente de testes/)
  await checkButtonPosition(run)
  assert.deepEqual(methods(),['GET','POST'])
})

test('permission loss and mismatched or incomplete previews cannot authorize a Job',async t=>{
  const {page,panel,summary,run,refresh,state,methods}=await studio(t)
  state.read={status:403,json:{detail:'private diagnostic'}}
  await summary.click()
  await panel.getByText(/do not have access/).waitFor()
  assert.equal(await run.count(),0)
  for (const change of [{execution:'old'},{preview:''},{commit:null},{latest:{...running,state:'unknown'}},
    {coverage:{}},{cluster:'unexpected'},{namespace:'unexpected'},{baseCommit:commit}]) {
    state.read={json:{...snapshot,...change}}
    const read=page.waitForResponse('**/project-check')
    await refresh.click()
    await read
    await panel.getByText(/Could not verify main/).waitFor()
    assert.equal(await run.count(),0)
    assert.doesNotMatch(await panel.innerText(),/private diagnostic/)
  }
  assert.ok(methods().every(method=>method==='GET'))
})

test('only a successful verified project delivery offers the main check in Tests',async t=>{
  const {page,tab,panel,requests,state}=await studio(t)
  await page.getByRole('button',{name:'View code',exact:true}).click()
  await page.locator('.project-bundle').waitFor()
  assert.equal(await panel.count(),0)
  for (const change of [
    task=>{task.spec.projectCheck='2'.repeat(64)}, task=>{delete task.status.plan.projectCheck},
    task=>{task.status.run.executionId='previous'}, task=>{task.deliveryReview.unavailable=true},
    task=>{task.status.phase='Failed'},
  ]) {
    state.task=delivery()
    change(state.task)
    await page.reload()
    await tab.click()
    await page.locator('.desk-view .desk-paper').waitFor()
    assert.equal(await panel.count(),0)
  }
  assert.equal(requests.length,0)
})
