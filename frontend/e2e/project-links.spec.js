// The Discord, GitHub and wiki icons, on the sign-in screen and at the bottom of the
// backoffice sidebar: whole, in reach of a finger, and named for a screen reader.

import { test, expect } from '@playwright/test'
import { jsonResponse, mockApi } from './_fixtures/api-mocks.js'
import { ADMIN_SIGN_IN_ANSWER } from './_fixtures/portal-auth-mocks.js'

const REPOSITORY = 'https://github.com/KeeperD93/mediakeeper'
const PLACES = [
  ['Discord', 'https://discord.gg/A2hyNUUn6a'],
  ['GitHub', REPOSITORY],
  ['Wiki', `${REPOSITORY}/wiki`],
]
const TARGET = 44

const on = (pathname, body) => ({
  name: pathname,
  match: url => url.pathname === pathname,
  handler: jsonResponse(body),
})

async function openBackoffice(page, collapsed) {
  await page.addInitScript(
    value => localStorage.setItem('mk_sidebar_collapsed', value),
    String(collapsed),
  )
  await mockApi(page, {
    overrides: [
      on('/api/auth/me', ADMIN_SIGN_IN_ANSWER),
      on('/api/portal/auth/me', ADMIN_SIGN_IN_ANSWER),
      on('/api/system/update-check', { enabled: false }),
      { name: 'backoffice-shell', match: () => true, handler: jsonResponse({ items: [] }) },
    ],
  })
  await page.goto('/about')
  return page.locator('.mk-sidebar')
}

// A press near any side of its square lands on the icon. Its size is the one of its own
// page: a desktop draws the whole backoffice a tenth smaller.
async function expectWithinReach(links) {
  for (const [name, href] of PLACES) {
    const link = links.getByRole('link', { name, exact: true })
    await expect(link).toHaveAttribute('href', href)
    await link.scrollIntoViewIfNeeded()
    const { width, height, missed } = await link.evaluate(el => {
      const { left, top, right, bottom } = el.getBoundingClientRect()
      const [middleX, middleY] = [(left + right) / 2, (top + bottom) / 2]
      const sides = [
        [left + 1, middleY],
        [right - 1, middleY],
        [middleX, top + 1],
        [middleX, bottom - 1],
      ]
      return {
        width: el.offsetWidth,
        height: el.offsetHeight,
        missed: sides.filter(([x, y]) => !el.contains(document.elementFromPoint(x, y))),
      }
    })
    expect(Math.min(width, height)).toBeGreaterThanOrEqual(TARGET)
    expect(missed).toEqual([])
  }
}

for (const size of [
  { width: 320, height: 568 },
  { width: 1366, height: 768 },
]) {
  test(`the sign-in screen shows them at ${size.width} px`, async ({ page }) => {
    await page.setViewportSize(size)
    await mockApi(page)
    await page.goto('/login')
    await expect(page.locator('button.login-submit')).toBeVisible()
    await expectWithinReach(page.getByRole('main'))
    const wide = await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    expect(wide).toBeLessThanOrEqual(0)
  })
}

test.describe('the backoffice sidebar', () => {
  for (const collapsed of [false, true]) {
    test(`shows them ${collapsed ? 'collapsed' : 'open'}`, async ({ page, isMobile }) => {
      test.skip(isMobile, 'the sidebar is a drawer on a phone')
      await expectWithinReach(await openBackoffice(page, collapsed))
    })
  }

  test('sets them between the version and About', async ({ page, isMobile }) => {
    test.skip(isMobile, 'the sidebar is a drawer on a phone')
    const sidebar = await openBackoffice(page, false)
    const version = await sidebar.locator('.sb-version-link').boundingBox()
    const discord = await sidebar.getByRole('link', { name: 'Discord' }).boundingBox()
    const about = await sidebar.locator('.sb-about-link').boundingBox()
    expect(discord.y).toBeGreaterThanOrEqual(version.y + version.height)
    expect(about.y).toBeGreaterThanOrEqual(discord.y + discord.height)
  })

  test('shows them in the drawer of a phone', async ({ page, isMobile }) => {
    test.skip(!isMobile, 'for the drawer of a phone')
    const sidebar = await openBackoffice(page, false)
    await page.locator('.tb-burger').tap()
    await expect(sidebar).toHaveClass(/mobile-open/)
    await sidebar.evaluate(el => Promise.all(el.getAnimations().map(one => one.finished)))
    await expectWithinReach(sidebar)
  })
})
