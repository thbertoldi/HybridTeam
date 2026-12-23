/* Fixed Job entrypoint. A receipt travels back over the Pod log, without network credentials. */

const { createHash } = require('node:crypto')
const fs = require('node:fs')
const { buildDigest, request, collect } = require('./evidence-lab.cjs')
const { chromium } = require('./rehearse-source.cjs')

async function run() {
  const [build, trial, target, criterion, scenario, ...rest] = process.argv.slice(2)
  const source = require('./runner-source.json')
  const entrypoint = createHash('sha256').update(fs.readFileSync(__filename)).digest('hex')
  if (process.env.HT_STUDIO_DIST || process.env.HT_STATIC || !/^[a-f0-9]{40}$/.test(source.revision) ||
      source.entrypointSHA256 !== entrypoint || source.build !== build || build !== buildDigest() ||
      !/^[a-f0-9]{32}$/.test(trial) || rest.length)
    throw Error('Wrong Studio source, build or trial.')
  const check = request([target, criterion, scenario].join(' '))
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  try {
    const lab = { scope: 'feature', environment: trial, build, browser: 'Chromium ' + browser.version() }
    const content = await collect(lab, browser, check)
    const output = JSON.stringify({ source, content })
    for (let i = 0; i < output.length; i += 8192) console.log('HT1 ' + output.slice(i, i+8192))
    console.log('HT1-END')
  } finally {
    await browser.close()
  }
}
run().catch(() => { console.error('Capture failed.'); process.exitCode = 1 })
