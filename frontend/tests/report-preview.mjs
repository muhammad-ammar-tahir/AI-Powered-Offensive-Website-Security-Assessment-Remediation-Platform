import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { chromium } from 'playwright'

const browser = await chromium.launch()
try {
  const page = await browser.newPage({ offline: true })
  const requests = []
  page.on('request', (request) => requests.push(request.resourceType()))
  await page.setContent(
    await readFile(new URL('../../docs/report-examples/preview.html', import.meta.url), 'utf8'),
  )
  assert.equal(await page.getByRole('main').count(), 1)
  assert.equal(await page.getByRole('complementary', { name: 'Coverage limits' }).count(), 1)
  assert.equal(await page.getByRole('heading', { level: 3 }).count(), 2)
  await page.getByRole('heading', { level: 1 }).evaluate((node) => {
    node.textContent = 'X'.repeat(300)
  })
  for (const width of [320, 665]) {
    await page.emulateMedia({ media: width === 320 ? 'screen' : 'print' })
    await page.setViewportSize({ width, height: 900 })
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width)
  }
  const pdf = await page.pdf({ format: 'A4', tagged: true })
  assert.equal(pdf.subarray(0, 4).toString(), '%PDF')
  assert.deepEqual(requests, [])
  console.log(
    'PASS Chromium',
    browser.version(),
    '320px, print, tagged PDF bytes',
    pdf.length,
    'requests',
    requests.length,
  )
} finally {
  await browser.close()
}
