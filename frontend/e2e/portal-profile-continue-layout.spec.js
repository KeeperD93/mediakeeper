// « Reprendre la lecture » on My profile lines up with the rest of the page:
// its first card starts on the same margin as the section title, and its left
// arrow stays hidden until there really is something to go back to.
//
// Guards the scroll-snap trap: without `scroll-padding-left`, a mandatory snap
// pulls the track 4% to the left to align the first card on the scrollport
// edge — the card then touches the window and the left arrow shows at rest.

import { test, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import { DEFAULT_VIEWER_PROFILE, mockAuthenticatedPortal } from './_fixtures/portal-auth-mocks.js'

const CONTINUE = Array.from({ length: 10 }, (_, index) => ({
  id: index + 1,
  emby_item_id: `item-${index + 1}`,
  title: `Test Movie ${index + 1}`,
  // No image: a real one would need a server, and the layout does not depend
  // on it — the card's size comes from its width + 16/9 ratio.
  image_url: null,
  emby_url: null,
  progress_percent: 10 * (index + 1),
}))

async function openProfile(page) {
  await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, language: 'fr' },
    extraOverrides: [
      {
        name: 'portal-library-continue-items',
        match: url => url.pathname === '/api/portal/library/continue',
        handler: jsonResponse({ items: CONTINUE }),
      },
    ],
  })
  await page.goto('/portal/me')
  await expect(page.locator('.dp-cw-track .dp-cw-card').first()).toBeVisible()
}

test.describe('« Reprendre la lecture » row', () => {
  test('starts on the page margin, not against the window', async ({ page }) => {
    await openProfile(page)

    const track = page.locator('.dp-cw-track')
    expect(await track.evaluate(el => el.scrollLeft)).toBe(0)

    const cardLeft = await page
      .locator('.dp-cw-track .dp-cw-card')
      .first()
      .evaluate(el => el.getBoundingClientRect().left)
    // Where the heading's text really starts: the element itself spans the
    // full width and holds the margin in its padding.
    const titleLeft = await page.locator('.dp-cw-section .dp-section-title').evaluate(el => {
      const range = document.createRange()
      range.selectNodeContents(el)
      return range.getClientRects()[0].left
    })

    expect(cardLeft).toBeGreaterThan(8)
    expect(Math.abs(cardLeft - titleLeft)).toBeLessThan(2)
  })

  test('comes back to that margin after a scroll', async ({ page }) => {
    await openProfile(page)

    const track = page.locator('.dp-cw-track')
    await track.evaluate(el => {
      el.scrollLeft = el.clientWidth
      el.scrollLeft = 0
    })
    await expect.poll(() => track.evaluate(el => el.scrollLeft)).toBe(0)

    const cardLeft = await page
      .locator('.dp-cw-track .dp-cw-card')
      .first()
      .evaluate(el => el.getBoundingClientRect().left)
    expect(cardLeft).toBeGreaterThan(8)
  })

  test('keeps its left arrow hidden at rest', async ({ page, isMobile }) => {
    test.skip(isMobile, 'the arrows are for a pointer')
    await openProfile(page)

    // Ask the row where it stands now the snap has settled — what a first
    // image loading, or any resize, does in the real page.
    await page.locator('.dp-cw-track').dispatchEvent('scroll')

    await expect(page.locator('.dp-cw-section .pt-carousel-arrow--right')).toHaveClass(
      /pt-carousel-arrow--visible/,
    )
    await expect(page.locator('.dp-cw-section .pt-carousel-arrow--left')).not.toHaveClass(
      /pt-carousel-arrow--visible/,
    )
  })
})
