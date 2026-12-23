/* Fixed Job entrypoint. A receipt travels back over the Pod log, without network credentials. */

const { buildDigest, request, collect } = require('./evidence-lab.cjs')
const { chromium } = require('./rehearse-source.cjs')

async function run() {
  const [build, trial, target, criterion, scenario, ...rest] = process.argv.slice(2)
  if (build !== buildDigest() || !/^[a-f0-9]{32}$/.test(trial) || rest.length)
    throw Error('Wrong Studio build or trial.')
  const check = request([target, criterion, scenario].join(' '))
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  try {
    const lab = { scope: 'feature', environment: trial, build, browser: 'Chromium ' + browser.version() }
    const content = await collect(lab, browser, check)
    const output = JSON.stringify(content)
    for (let i = 0; i < output.length; i += 8192) console.log('HT1 ' + output.slice(i, i+8192))
    console.log('HT1-END')
  } finally {
    await browser.close()
  }
}
run().catch(() => { console.error('Capture failed.'); process.exitCode = 1 })
