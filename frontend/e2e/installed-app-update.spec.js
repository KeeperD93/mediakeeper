// The installed app after an update: Android closes it, then opens it again where it was, which
// a browser does from the copy it kept of that page. That copy names files the server no longer
// has: a white screen. The service worker is the real one, in a real browser.

import http from 'node:http'
import { readFileSync } from 'node:fs'
import { resolve } from 'node:path'
import { cwd } from 'node:process'
import { test, expect } from '@playwright/test'

const WORKER = readFileSync(resolve(cwd(), 'public/sw.js'), 'utf-8')

let server
let version

test.beforeEach(async () => {
  version = 1
  server = http.createServer(({ url }, answer) => {
    const [type, body, more] = {
      '/sw.js': ['text/javascript', WORKER],
      '/manifest.json': ['application/json', '{}'],
      '/elsewhere': ['text/html', '<title>Another site</title>'],
    }[url] ?? [
      'text/html',
      `<script>navigator.serviceWorker.register('/sw.js')</script><main>Version ${version}</main>`,
      // As before rc.11: nothing says how long to keep it, and the browser keeps it for days.
      { 'last-modified': 'Wed, 11 Nov 2026 10:00:00 GMT' },
    ]
    answer.writeHead(200, { 'content-type': `${type}; charset=utf-8`, ...more })
    answer.end(body)
  })
  await new Promise(listening => server.listen(0, '127.0.0.1', listening))
})

test.afterEach(() => {
  server.closeAllConnections()
  server.close()
})

test('the installed app opens on the new version, where it was left too', async ({ page }) => {
  // The worker leaves « localhost » alone, for development.
  const app = `http://mk.localhost:${server.address().port}`
  await page.goto(`${app}/portal`)
  await page.evaluate(() => navigator.serviceWorker.ready.then(() => true))
  await page.goto(`${app}/portal/tickets`)
  await expect(page.locator('main')).toHaveText('Version 1')
  await page.goto(`${app}/elsewhere`)

  version = 2
  await page.goBack()

  await expect(page.locator('main')).toHaveText('Version 2')
})
