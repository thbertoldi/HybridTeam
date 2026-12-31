/* Check the authenticated handoff to the browser using only built Studio assets and synthetic responses. */
const assert = require('node:assert/strict')
const fs = require('node:fs/promises')
const path = require('node:path')
const { after, before, test } = require('node:test')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

const dist = path.resolve(process.env.HT_STUDIO_DIST || path.join(__dirname, '../ui/dist'))
const host = 'https://studio.test'
const name = 'studio-sample'
const execution = 'ht-' + 'a'.repeat(32)
const taskPath = '/api/tasks/' + name
const check = '1'.repeat(64)
const moduleName = 'test_sample'
// The UI preserves the bytes returned by the endpoint. Use a valid empty ZIP for the transport fixture.
const zip = Buffer.concat([Buffer.from('PK\x05\x06'), Buffer.alloc(18)])

function delivery() {
  const file = 'workspace/hybridteam_workspace/metrics.py'
  return {
    metadata: { uid:'fixture', name, generation:1, resourceVersion:'4' },
    spec: { requestedBy:'operator', request:'Preserve a reported zero', projectCheck:check },
    status: {
      phase:'Succeeded', classification:'engineering', observedGeneration:1, executionId:execution,
      plan:{ projectCheck:check, agent:'codex-patch-author', check:{module:moduleName},
        deliveryProtocol:'studio-delivery-v1', sourceFiles:[{path:file}] },
      run:{
        executionId:execution, codeChange:{changedFiles:[file]}, toolCalls:[],
        checks:[{ label:'Original · '+moduleName, passed:true, observed:'Assertion failed' },
          { label:'Candidate · '+moduleName, passed:true }],
        result:['Keep a reported zero.', '```diff', '--- a/'+file, '+++ b/'+file,
          '@@ -1 +1 @@', '-if count:', '+if count is not None:', '```'].join('\n'),
        delivery:{suitePassed:true,evidence:[{criterion:'C1',originalPassed:false,candidatePassed:true}]},
      },
    },
    deliveryReview:{ digest:'d'.repeat(64), criteria:[{id:'C1',text:'Count zero values.'}],
      profiles:['change'], inputs:[], items:[], proposals:[] },
  }
}

let browser
before(async () => { browser = await chromium.launch({ executablePath:process.env.CHROMIUM_EXECUTABLE_PATH }) })
after(async () => { await browser?.close() })

async function studio(t, locale='en-US', width=1366) {
  const page = await browser.newPage({ offline:true, serviceWorkers:'block', locale,
    viewport:{width,height:860}, acceptDownloads:true })
  page.setDefaultTimeout(8000)
  const issues = [], requests = [], downloads = []
  const state = { task:delivery(), response:{} }
  t.after(async () => {
    state.release?.()
    await page.close()
    assert.deepEqual(issues,[])
  })
  page.on('pageerror', e=>issues.push(e.message))
  page.on('download', event=>downloads.push(event))
  await page.context().route('**/*', async route => {
    const request=route.request(), url=new URL(request.url())
    const key=url.pathname
    if (url.origin===host && request.method()==='GET' && !url.search) {
      if (key==='/' || key.startsWith('/assets/'))
        return route.fulfill({path:path.join(dist,key==='/'?'index.html':key)})
      if (key==='/api/session') return route.fulfill({json:{ owner:'operator',display:'Operator',namespace:'example',
        projectName:'Example',codexPilot:true,projectWork:true,codexScope:{kind:'project',project:'sample/repo',key:'main'},
        codexDelivery:true,readTasks:true,editTasks:true }})
      if (key==='/api/catalog') return route.fulfill({json:[]})
      if (key===taskPath) return route.fulfill({json:state.task})
      if (key===taskPath+'/bundle') {
        requests.push(request)
        const response={ status:200,contentType:'application/zip',body:zip,
          headers:{'X-Execution-Id':execution,'Content-Disposition':'attachment; filename="alternate.zip"'},
          ...state.response }
        if (state.pause) await new Promise(resolve=>{ state.release=resolve })
        return route.fulfill(response)
      }
    }
    issues.push(request.method()+' '+key)
    return route.abort()
  })
  await page.goto(host+'/#/task/'+name)
  const pt = locale==='pt-BR'
  const button = page.getByRole('button',{name:pt?'Baixar ZIP':'Download ZIP',exact:true})
  const open = async () => {
    await page.getByRole('button',{name:pt?'Ver código':'View code',exact:true}).click()
    await page.locator('.desk-file').waitFor()
  }
  await open()
  await button.waitFor()
  assert.equal(requests.length,0)
  return { page, button, requests, downloads, state, open }
}

for (const [locale,width] of [['en-US',1366],['pt-BR',320]]) {
  test('View code downloads the ZIP for this execution on explicit keyboard action at '+width+'px',async t=>{
    const {page,button,requests,downloads}=await studio(t,locale,width)
    const descriptor=await button.getAttribute('aria-describedby')
    assert.match(await page.locator('#'+descriptor).innerText(),locale==='pt-BR'
      ? /Apenas o patch, o teste .* validar localmente/ : /Only the patch, test .* local verification/)
    assert.doesNotMatch(await page.locator('.project-bundle').innerText(),/aprov|approv|push|publish/i)
    assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth))
    assert.ok(await page.locator('.project-bundle').evaluate(el=>el.scrollWidth<=el.clientWidth))
    if (process.env.HT_PROJECT_BUNDLE_SHOTS)
      await page.locator('.desk-view').screenshot({path:path.join(process.env.HT_PROJECT_BUNDLE_SHOTS,'bundle-'+width+'.png')})
    const [download] = await Promise.all([page.waitForEvent('download'),button.press('Enter')])
    assert.equal(download.suggestedFilename(),name+'-delivery.zip')
    assert.deepEqual(await fs.readFile(await download.path()),zip)
    await download.delete()
    assert.equal(downloads.length,1)
    assert.equal(requests.length,1)
    assert.equal(requests[0].headers()['x-hybridteam-workspace'],'1')
    assert.equal(requests[0].headers().accept,'application/zip')
    assert.equal(requests[0].postData(),null)
  })
}

test('wrong or missing execution, an invalid response and denied access never initiate a download',async t=>{
  const {page,button,requests,downloads,state}=await studio(t)
  const alert=page.locator('.project-bundle [role=alert]')
  const invalid=[
    {headers:{'X-Execution-Id':'another-run'}}, {headers:{}}, {contentType:'application/zipx'},
    {contentType:'application/json',body:'{"detail":"private diagnostic"}'}, {body:Buffer.alloc(0)},
    {status:409}, {status:403},
  ]
  for (const response of invalid) {
    state.response=response
    await button.click()
    await alert.waitFor()
    assert.match(await alert.innerText(),response.status===403 ? /do not have access/ : /Could not verify/)
    assert.doesNotMatch(await alert.innerText(),/private diagnostic/)
  }
  assert.equal(requests.length,invalid.length)
  assert.equal(downloads.length,0)
  state.response={status:401}
  await button.click()
  await page.locator('.login-form').waitFor()
  assert.equal(downloads.length,0)
})

test('no bundle is offered for other project checks, legacy plans, unmatched runs or failed deliveries',async t=>{
  const {page,state,open,requests}=await studio(t)
  for (const change of [
    task=>{task.spec.projectCheck='2'.repeat(64)},
    task=>{delete task.status.plan.projectCheck},
    task=>{task.status.run.executionId='earlier'},
    task=>{task.deliveryReview.unavailable=true},
    task=>{task.status.phase='Failed'},
  ]) {
    state.task=delivery()
    change(state.task)
    await page.reload()
    await open()
    assert.equal(await page.locator('.project-bundle').count(),0)
  }
  assert.equal(requests.length,0)
})

test('in-flight requests cannot duplicate or save a previous execution after a task update',async t=>{
  const {page,button,state,requests,downloads}=await studio(t)
  state.pause=true
  const request=page.waitForRequest('**/bundle')
  await button.click()
  const pending=await request
  assert.ok(await button.isDisabled())
  await button.evaluate(el=>el.click())
  assert.equal(requests.length,1)
  const cancelled=page.waitForEvent('requestfailed', {predicate:item=>item===pending})
  state.task.status.executionId=state.task.status.run.executionId='updated'
  state.task.status.run.result='Updated result'
  await page.getByText('Updated result',{exact:true}).waitFor()
  await cancelled
  state.release()
  assert.equal(downloads.length,0)
  assert.equal(requests.length,1)
})
