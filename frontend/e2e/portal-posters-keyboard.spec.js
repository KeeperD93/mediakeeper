// Posters without a mouse: Tab reaches each one, shows where the focus is and which title it
// is, and Enter opens its page. With a mouse nothing changes.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalListsHandlers,
} from './_fixtures/portal-auth-mocks.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'

const FILMS = Array.from({ length: 12 }, (_, index) => ({
  id: 1001 + index,
  tmdb_id: 1001 + index,
  media_type: 'movie',
  title: `Test Movie ${index + 1}`,
  year: '2024',
  poster_url: null,
  vote: 7.5,
}))

const answer = (pathname, body) => ({
  name: pathname,
  match: url => url.pathname === pathname,
  handler: jsonResponse(body),
})

async function open(page, address, pageHandlers) {
  await page.route(/youtube/, route => route.abort())
  await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, language: 'en' },
    pageHandlers: [
      ...pageHandlers,
      ...portalListsHandlers(),
      answer('/api/portal/trailers/resolve', null),
      answer('/api/portal/availability', { results: {} }),
      answer('/api/portal/requests/batch-status', { results: {} }),
    ],
  })
  await page.goto(address)
  await expect(page.locator('.mk-mediacard').first()).toBeVisible()
}

const openHome = page => open(page, '/portal', portalHomeHandlers({ instant: true }))
const openSearch = (page, items = FILMS) =>
  open(page, '/portal/search?q=test', [
    answer('/api/portal/catalog/search', { items, page: 1, has_more: false }),
  ])
const openCategory = page =>
  open(page, '/portal/category/movies', [
    answer('/api/portal/catalog/category/movies', { items: FILMS, page: 1, has_more: false }),
  ])

// Where the focus stands once the page has settled, null outside the posters.
const focusedPoster = page =>
  page.evaluate(async () => {
    const control = document.activeElement
    const card = control.closest('.mk-mediacard')
    if (!card) return null
    await Promise.all(card.getAnimations({ subtree: true }).map(one => one.finished))
    const poster = card.querySelector('.mk-poster')
    const { left, right, top, bottom } = poster.getBoundingClientRect()
    const underTheBar = document.querySelector('.pt-nav').getBoundingClientRect().bottom
    return {
      role: control.tagName === 'A' ? 'link' : 'button',
      name: control.getAttribute('aria-label') ?? control.textContent.trim(),
      outlined: getComputedStyle(poster).outlineStyle === 'solid',
      onScreen: left >= 0 && right <= innerWidth && top >= underTheBar && bottom <= innerHeight,
      buttons: getComputedStyle(card.querySelector('.mk-poster__panel')).opacity,
    }
  })

// The stops of the keyboard on these posters, as they must be.
const stopsOn = titles =>
  titles.flatMap(title => {
    const shown = { onScreen: true, buttons: '1' }
    return [
      { role: 'link', name: title, outlined: true, ...shown },
      { role: 'button', name: `REQUEST: ${title}`, outlined: false, ...shown },
      { role: 'button', name: `Add to a list: ${title}`, outlined: false, ...shown },
    ]
  })

async function walk(page, key, count) {
  const stops = []
  for (let index = 0; index < count; index++) {
    await page.keyboard.press(key)
    stops.push(await focusedPoster(page))
  }
  return stops
}

const panelOf = card => card.locator('.mk-poster__panel')

test.describe('with a keyboard', () => {
  test.skip(({ isMobile }) => isMobile, 'a touch screen has no buttons on its posters')
  test.use({ reducedMotion: 'reduce' })

  // A strip of the seventh poster shows at the first width, more than half of it at the second.
  for (const width of [1280, 1366]) {
    test(`Tab shows each poster of a row in full, at ${width} px`, async ({ page }) => {
      await page.setViewportSize({ width, height: 768 })
      await openHome(page)
      const row = page.locator('.pt-carousel').filter({ hasText: 'Recommended' }).first()
      await row.locator('.pt-carousel-title').focus()
      const titles = Array.from({ length: 20 }, (_, index) => `Reco ${index + 1}`)
      expect(await walk(page, 'Tab', 60)).toEqual(stopsOn(titles))
    })
  }

  test('Shift+Tab goes back up without leaving a poster under the top bar', async ({ page }) => {
    await page.setViewportSize({ width: 768, height: 600 })
    await openSearch(page)
    const titles = FILMS.map(film => film.title)
    await page.getByRole('link', { name: titles.at(-1), exact: true }).focus()
    expect(await walk(page, 'Shift+Tab', 33)).toEqual(stopsOn(titles.slice(0, -1)).reverse())
  })

  for (const [where, openPage, name] of [
    ['a row of the home', openHome, 'Reco 2'],
    ['the Top 20', openHome, 'Top20 2'],
    ['the recently added', openHome, 'Recent 2'],
    ['the search', openSearch, 'Test Movie 2'],
    ['a category', openCategory, 'Test Movie 2'],
  ]) {
    test(`Enter opens the title from ${where}`, async ({ page }) => {
      await openPage(page)
      await page.getByRole('link', { name, exact: true }).press('Enter')
      await expect(page).toHaveURL(/\/portal\/media\/movie\/1002$/)
    })
  }

  test('a title without a TMDB number has no page to open', async ({ page }) => {
    const [known] = FILMS
    await openSearch(page, [known, { ...known, id: '9876', tmdb_id: null, title: 'Home video' }])
    await expect(page.locator('.mk-mediacard')).toHaveCount(2)
    await expect(page.locator('.mk-mediacard').getByRole('link')).toHaveText([known.title])
  })
})

test.describe('with a mouse', () => {
  test.skip(({ isMobile }) => isMobile, 'no mouse on a phone')

  for (const [how, close] of [
    ['its cross', page => page.getByRole('button', { name: 'Close' }).click()],
    ['a click beside it', page => page.mouse.click(8, 500)],
  ]) {
    test(`the buttons hide again once the lists are closed with ${how}`, async ({ page }) => {
      await openSearch(page)
      const card = page.locator('.mk-mediacard').nth(2)
      await expect(panelOf(card)).toHaveCSS('opacity', '0')
      await card.hover()
      await expect(panelOf(card)).toHaveCSS('opacity', '1')
      await card.getByTitle('Add to a list').click()
      await expect(page.getByRole('dialog')).toBeVisible()
      await close(page)
      await expect(page.getByRole('dialog')).toHaveCount(0)
      await page.mouse.move(5, 480)
      await expect(panelOf(card)).toHaveCSS('opacity', '0')
    })
  }

  test('a click on a poster still opens it, or brings it up on the banner', async ({ page }) => {
    await openHome(page)
    const artwork = { position: { x: 90, y: 60 } }
    await page.locator('.pt-eh-track .mk-mediacard').nth(1).click(artwork)
    await expect(page.locator('.pt-eh-item-title')).toHaveText('Recent 2')
    await expect(page).toHaveURL(/\/portal$/)
    await page.locator('.pt-top20-card').nth(1).click(artwork)
    await expect(page).toHaveURL(/\/portal\/media\/movie\/1002$/)
  })
})

test('on a touch screen, a poster is one link to its page', async ({ page, isMobile }) => {
  test.skip(!isMobile, 'for a touch screen')
  await openSearch(page)
  const card = page.locator('.mk-mediacard').nth(1)
  await expect(card.getByRole('button')).toHaveCount(0)
  await card.getByRole('link', { name: 'Test Movie 2', exact: true }).focus()
  await page.keyboard.press('Tab')
  await expect(page.getByRole('link', { name: 'Test Movie 3', exact: true })).toBeFocused()
  await card.tap()
  await expect(page).toHaveURL(/\/portal\/media\/movie\/1002$/)
})
