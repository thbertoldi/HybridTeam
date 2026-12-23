/* Run the CLI against a disposable browser fixture. No cluster, server or browser install required. */
const assert = require('node:assert/strict')
const { test } = require('node:test')
const { spawn } = require('node:child_process')
const { once } = require('node:events')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')

const target = 'a'.repeat(64)
const first = target + ' C1 source-changed\n'
const second = target + ' C2 source-paused\n'

async function run(t, args, { input = '', holdOpen = false, delay = 0 } = {}) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'ht-lab-test-'))
  t.after(() => fs.rmSync(root, { recursive: true, force: true }))
  const lab = path.join(root, 'lab')
  fs.mkdirSync(lab)
  fs.mkdirSync(path.join(root, 'hybridteam_workspace'))
  fs.mkdirSync(path.join(root, 'ui/dist/assets'), { recursive: true })
  fs.writeFileSync(path.join(root, 'ui/dist/index.html'), 'fixture')
  fs.writeFileSync(path.join(lab, 'source_fixture.py'), '')
  fs.copyFileSync(path.join(__dirname, 'evidence-lab.cjs'), path.join(lab, 'evidence-lab.cjs'))
  fs.writeFileSync(path.join(lab, 'rehearse-source.cjs'), `
    const fs = require('node:fs')
    const log = value => fs.appendFileSync(__dirname + '/events', value + ' ')
    exports.chromium = { launch: async () => {
      log('open')
      return { version: () => 'fixture', close: async () => log('close') }
    } }
    exports.exercise = async (browser, folder, scenario) => {
      log(scenario)
      if (Number(process.env.DELAY)) await new Promise(done => setTimeout(done, Number(process.env.DELAY)))
      for (const name of ['01-draft', '02-observed']) fs.writeFileSync(folder + '/' + name + '.png', 'fixture')
      return { sourceBefore: 'a'.repeat(64), sourceAfter: 'b'.repeat(64),
        httpStatus: 409, draftPreserved: true, submissions: 0 }
    }
  `)
  const child = spawn(process.execPath, [path.join(lab, 'evidence-lab.cjs'), ...args], {
    env: { TMPDIR: root, KUBECONFIG: '/dev/null', DELAY: String(delay) },
  })
  let stdout = '', stderr = ''
  child.stdout.on('data', data => { stdout += data })
  child.stderr.on('data', data => { stderr += data })
  const stopped = once(child, 'close')
  const timeout = setTimeout(() => child.kill('SIGKILL'), 5000)
  if (input) child.stdin.write(input)
  if (!holdOpen) child.stdin.end()
  const [code, signal] = await stopped.finally(() => clearTimeout(timeout))
  assert.equal(signal, null, 'Lab did not exit cleanly. ' + stderr)
  assert.equal(fs.readdirSync(root).some(name => name.startsWith('ht-capture-')), false)
  const log = path.join(lab, 'events')
  const events = fs.existsSync(log) ? fs.readFileSync(log, 'utf8').trim() : ''
  const reports = stdout.trim().split('\n').filter(Boolean).map(line => JSON.parse(fs.readFileSync(JSON.parse(line).file)))
  return { code, stderr, events, reports }
}

test('defaults allow a persistent session and EOF closes the idle browser', async t => {
  const result = await run(t, ['persistent'])
  assert.equal(result.code, 0)
  assert.match(result.stderr, /12 trials or 900 seconds/)
  assert.equal(result.events, 'open close')
  assert.equal(result.reports.length, 0)
})

test('the trial cap closes the browser with stdin open and drops excess buffered lines', async t => {
  const result = await run(t, ['persistent', '--max-trials', '2', '--lifetime-seconds', '3600'],
    { input: '\n' + first + second + first, holdOpen: true })
  assert.equal(result.code, 0)
  assert.match(result.stderr, /trial limit reached/)
  assert.equal(result.events, 'open source-changed source-paused close')
  assert.equal(result.reports.length, 2)
  const [a, b] = result.reports
  assert.equal(a.scope, 'persistent')
  assert.equal(a.environment, b.environment)
  assert.equal(a.build, b.build)
  assert.notEqual(a.trial, b.trial)
  assert.deepEqual(Object.keys(a).sort(), [
    'after', 'afterSHA256', 'before', 'beforeSHA256', 'browser', 'build', 'criterion', 'draftPreserved',
    'environment', 'finished', 'httpStatus', 'kind', 'scenario', 'scope', 'sourceAfter', 'sourceBefore',
    'started', 'submissions', 'target', 'trial',
  ])
})

test('an idle browser expires with the input pipe still open', async t => {
  const result = await run(t, ['persistent', '--lifetime-seconds', '1'], { holdOpen: true })
  assert.equal(result.code, 0)
  assert.match(result.stderr, /lifetime reached/)
  assert.equal(result.events, 'open close')
})

test('a trial admitted before expiry finishes and a buffered request does not start', async t => {
  const result = await run(t, ['persistent', '--lifetime-seconds', '1'],
    { input: first + second, holdOpen: true, delay: 1200 })
  assert.equal(result.code, 0)
  assert.match(result.stderr, /lifetime reached/)
  assert.equal(result.events, 'open source-changed close')
  assert.equal(result.reports.length, 1)
})

test('reject missing, repeated, unknown and out-of-range options before launch', async t => {
  for (const args of [
    ['--max-trials'], ['--max-trials', '0'], ['--max-trials', '51'], ['--lifetime-seconds', '3601'],
    ['--lifetime-seconds', '-1'], ['--lifetime-seconds', '1.5'], ['--unknown', '1'],
    ['--max-trials', '1', '--max-trials', '2'],
  ]) {
    const result = await run(t, ['persistent', ...args])
    assert.equal(result.code, 1)
    assert.equal(result.events, '')
  }
})

test('a request cannot override limits and a malformed line closes the browser', async t => {
  const result = await run(t, ['persistent'], { input: '--max-trials 50\n', holdOpen: true })
  assert.equal(result.code, 1)
  assert.equal(result.events, 'open close')
})

test('feature still runs exactly one trial in a dedicated browser', async t => {
  const result = await run(t, ['feature', target, 'C1', 'source-changed'], { holdOpen: true })
  assert.equal(result.code, 0)
  assert.equal(result.events, 'open source-changed close')
  assert.equal(result.reports[0].scope, 'feature')
})
