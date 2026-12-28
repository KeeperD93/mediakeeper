// A newer version is out: the card at the bottom of the backoffice sidebar catches the eye
// until its notes are opened, then stays there, still. Every API call mocked.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'

const NOTES = 'https://github.com/KeeperD93/mediakeeper/releases/tag/v9.9.9'

const on = (pathname, body) => ({
  name: pathname,
  match: url => url.pathname === pathname,
  handler: jsonResponse(body),
})

async function openBackoffice(page) {
  await page.context().route(NOTES, route => route.fulfill({ body: 'notes' }))
  await mockApi(page, {
    overrides: [
      on('/api/auth/me', ADMIN_SIGN_IN_ANSWER),
      on('/api/portal/auth/me', ADMIN_SIGN_IN_ANSWER),
      on('/api/system/update-check', {
        enabled: true,
        locked: false,
        update_available: true,
        latest_version: '9.9.9',
        release_url: NOTES,
      }),
      {
        name: 'backoffice-shell',
        match: () => true,
        handler: jsonResponse({ items: [] }),
      },
    ],
  })
  await page.goto('/about')
  return page.locator('.sb-update')
}

// What moves on the card, its own glow included.
const moving = card =>
  card.evaluate(el =>
    el
      .getAnimations({ subtree: true })
      .filter(one => one.effect.getComputedTiming().iterations === Infinity)
      .map(one => one.animationName),
  )

test('moves above the version until its notes are opened', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'chromium-desktop', 'the sidebar is a drawer on a phone')
  const card = await openBackoffice(page)

  await expect(card).toContainText('v9.9.9 is available')
  // It slides in from below: its place is the one it has once it stopped.
  await card.evaluate(el => Promise.all(el.getAnimations().map(one => one.finished)))
  const version = await page.locator('.sb-version-link').boundingBox()
  const box = await card.boundingBox()
  expect(box.y + box.height).toBeLessThanOrEqual(version.y)
  expect(await moving(card)).toHaveLength(1)
  // Nothing cut: the words fit in the card, whatever the gleam does around them.
  const spills = await card
    .locator('.sb-update-text')
    .evaluate(el => el.scrollWidth - el.clientWidth)
  expect(spills).toBeLessThanOrEqual(0)

  const [notes] = await Promise.all([page.waitForEvent('popup'), card.click()])
  await notes.close()
  expect(await moving(card)).toEqual([])

  await page.reload()
  await expect(card).toBeVisible()
  expect(await moving(card)).toEqual([])
})

test('stays still for whoever asked for less motion', async ({ page }, testInfo) => {
  test.skip(testInfo.project.name !== 'chromium-desktop', 'the sidebar is a drawer on a phone')
  await page.emulateMedia({ reducedMotion: 'reduce' })
  const card = await openBackoffice(page)

  await expect(card).toBeVisible()
  expect(await moving(card)).toEqual([])
})
