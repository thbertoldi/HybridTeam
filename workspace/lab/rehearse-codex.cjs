/* Inspect the two saved example tasks. No Codex call, project mutation or owner verdict. */
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { chromium } = require(require.resolve('playwright', { paths: [path.join(__dirname, '../../tests/rancher-ui')] }))

async function main() {
  const [origin, loginFile, output] = process.argv.slice(2)
  assert.match(origin, /^http:\/\/127\.0\.0\.5:[0-9]+$/)
  const login = JSON.parse(fs.readFileSync(loginFile, 'utf8'))
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_EXECUTABLE_PATH })
  const issues = []
  try {
    for (const width of [1440, 390]) {
      const page = await browser.newPage({ viewport: { width, height: 960 }, serviceWorkers: 'block' })
      page.setDefaultTimeout(6000)
      page.on('pageerror', error => issues.push(error.message))
      page.on('response', response => {
        if (response.status() >= 400 && !(response.status() === 401 && response.url() === origin + '/api/session'))
          issues.push([response.status(), new URL(response.url()).pathname])
      })
      await page.route('**/*', route => {
        const req = route.request(), url = new URL(req.url())
        if (url.origin === origin && (req.method() === 'GET' ||
            (req.method() === 'POST' && url.pathname === '/api/login'))) return route.continue()
        issues.push([req.method(), url.pathname])
        return route.abort()
      })
      async function capture(name) {
        await page.evaluate(() => document.fonts.ready)
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, name)
        if (output) await page.screenshot({ path: path.join(output, name + '-' + width + '.png'), fullPage: true })
      }
      await page.goto(origin)
      await page.getByLabel('Username').fill(login.username)
      await page.getByLabel('Password').fill(login.password)
      await page.getByRole('button', { name: 'Sign in' }).click()
      await page.getByText('Local Codex batch', { exact: true }).waitFor()
      await page.locator('.profile-link').first().waitFor()
      await capture('batch')
      for (const [name, file] of [['cached-inputs', 'metrics.py'], ['file-provenance', 'delivery_inputs.py']]) {
        await page.locator('a[href="#/task/' + name + '"]').first().click()
        const btn = label => page.getByRole('button', { name: label })
        const diff = page.getByRole('region', { name: 'Proposed code changes' })
        await diff.waitFor()
        assert.equal(await btn('Save evaluation').count(), 0)
        await capture(name)
        await diff.focus()
        await page.keyboard.press('PageDown')
        await page.waitForFunction(() => document.querySelector('.ev-diff').scrollTop > 0)
        await btn('Regression passed').click()
        await page.getByText(/Assertion failed/).waitFor()
        await capture(name + '-checks')
        await btn(/^Inputs/).click()
        const source = page.locator('.input-row').filter({ has: page.getByText('workspace/hybridteam_workspace/' + file, { exact: true }) })
        await source.getByText('Sent to executor').waitFor()
        await capture(name + '-inputs')
        await btn('Sources').click()
        await page.getByText('Patch SHA-256', { exact: true }).waitFor()
        await page.locator('a[href="#/catalog/generate-evidence"]').first().click()
        await page.getByRole('heading', { name: 'Generate delivery evidence' }).first().waitFor()
        await page.goto(origin + '/#/studio')
      }
      await page.locator('.studio-title a[href="#/usage"]').click()
      await page.getByText(/runs reported cache usage/).waitFor()
      assert.equal(await page.locator('tbody tr').count(), 2)
      assert.equal(await page.getByText('No verdict', { exact: true }).count() >= 2, true)
      await capture('usage')
      await page.close()
    }
    assert.deepEqual(issues, [])
    console.log('Desktop and mobile review passed. Two tasks, two patches, no evaluation.')
  } catch (error) {
    if (issues.length) console.error(issues)
    throw error
  } finally {
    await browser.close()
  }
}

main().catch(error => { console.error(error.message); process.exitCode = 1 })
