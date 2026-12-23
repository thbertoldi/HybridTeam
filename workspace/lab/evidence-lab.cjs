/* Local, operator-invoked evidence collection. Requests select a fixed Studio exercise.
   No request supplies a URL, checkout, executable, path, credential or command. */
const { createHash, randomUUID } = require('node:crypto')
const fs = require('node:fs')
const os = require('node:os')
const path = require('node:path')
const readline = require('node:readline')
const { chromium, exercise } = require('./rehearse-source.cjs')

const hash = data => createHash('sha256').update(data).digest('hex')
const seconds = () => Math.floor(Date.now() / 1000)
const dist = path.resolve(process.env.HT_STUDIO_DIST || process.env.HT_STATIC || path.join(__dirname, '../ui/dist'))
const api = path.join(__dirname, '../hybridteam_workspace')

function buildDigest() {
  const files = [
    ['ui/index.html', path.join(dist, 'index.html')],
    ...fs.readdirSync(path.join(dist, 'assets')).sort().map(name => ['ui/assets/' + name, path.join(dist, 'assets', name)]),
    ...fs.readdirSync(api).filter(name => name.endsWith('.py')).sort().map(name => ['api/' + name, path.join(api, name)]),
    ...['source_fixture.py', 'rehearse-source.cjs', 'evidence-lab.cjs'].map(name => ['lab/' + name, path.join(__dirname, name)]),
  ]
  return hash(JSON.stringify(files.map(([name, file]) => [name, hash(fs.readFileSync(file))])))
}

function request(line) {
  const [target, criterion, scenario, ...rest] = line.trim().split(/\s+/)
  if (!/^[a-f0-9]{64}$/.test(target) || !/^C[1-9][0-9]{0,3}$/.test(criterion) ||
      !['source-changed', 'source-paused'].includes(scenario) || rest.length)
    throw Error('Expected a delivery target, criterion ID and source-changed or source-paused.')
  return { target, criterion, scenario }
}

async function collect(lab, browser, job, output) {
  const stage = fs.mkdtempSync(path.join(os.tmpdir(), 'ht-capture-'))
  const trial = randomUUID()
  try {
    if (buildDigest() !== lab.build) throw Error('Restart the lab after a build change.')
    const started = seconds()
    const observed = await exercise(browser, stage, job.scenario)
    if (buildDigest() !== lab.build) throw Error('Build changed during capture. Discarding this trial.')
    const before = fs.readFileSync(path.join(stage, '01-draft.png'))
    const after = fs.readFileSync(path.join(stage, '02-observed.png'))
    if (Math.max(before.length, after.length) > 1024 * 1024) throw Error('Capture exceeds the Studio limit.')
    const content = { kind: 'lab', ...job, ...lab, trial, started, finished: seconds(), ...observed,
      beforeSHA256: hash(before), afterSHA256: hash(after),
      before: before.toString('base64'), after: after.toString('base64') }
    if (!output) return content
    const file = path.join(output, job.criterion + '-' + trial + '.json')
    fs.writeFileSync(file, JSON.stringify(content) + '\n', { flag: 'wx', mode: 0o600 })
    console.log(JSON.stringify({ file, environment: lab.environment, trial, ...observed }))
  } finally {
    fs.rmSync(stage, { recursive: true, force: true })
  }
}

async function main() {
  const [scope, ...args] = process.argv.slice(2)
  if (scope !== 'feature' && scope !== 'persistent' || scope === 'persistent' && args.length)
    throw Error('Choose feature TARGET CRITERION SCENARIO or persistent with one request per input line.')
  const single = scope === 'feature' && request(args.join(' '))
  const build = buildDigest()
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  try {
    const lab = { scope, build, environment: randomUUID(), browser: 'Chromium ' + browser.version() }
    const output = fs.mkdtempSync(path.join(os.tmpdir(), 'ht-reports-'))
    if (single) return await collect(lab, browser, single, output)
    console.error('Studio lab ready. Enter TARGET CRITERION SCENARIO. Close stdin to stop.')
    const input = readline.createInterface({ input: process.stdin })
    try {
      for await (const line of input) {
        if (line.trim()) await collect(lab, browser, request(line), output)
      }
    } finally {
      input.close()
    }
  } finally {
    await browser.close()
  }
}

if (require.main === module) main().catch(error => {
  console.error(error.message)
  process.exitCode = 1
})
module.exports = { buildDigest, request, collect }
