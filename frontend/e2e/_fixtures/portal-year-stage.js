// The stage of the year in review: how it opens, which scene is on, and what one draws wrong.

import { expect } from '@playwright/test'
import { DEFAULT_VIEWER_PROFILE, mockAuthenticatedPortal } from './portal-auth-mocks.js'
import { yearHandlers } from './portal-year-in-review.js'

export async function openYear(
  page,
  { language = 'fr', still = true, profile = {}, ...options } = {},
) {
  if (still) await page.emulateMedia({ reducedMotion: 'reduce' })
  const tracker = await mockAuthenticatedPortal(page, {
    profile: {
      ...DEFAULT_VIEWER_PROFILE,
      display_name: 'Alice',
      avatar_url: '/api/emby/user-image/1',
      tier: 'gold',
      language,
      ...profile,
    },
    pageHandlers: yearHandlers(options),
  })
  await page.goto('/portal/wrapped')
  await expect(page.locator('.yst-scene')).toBeVisible()
  return tracker
}
const onStage = page => page.locator('.yb-scene--now')
export async function expectScene(page, number, total = 11) {
  await expect(onStage(page)).toHaveAccessibleName(new RegExp(`^Scène ${number} sur ${total} `))
  await expect(page.locator('.yst-scene')).toHaveCount(1)
}

/** What a scene draws too small to be seen, blurred, out of its shape, out of the page or under a bar. */
export async function faults(page) {
  return page.locator('.yst-scene').evaluate(scene => {
    const found = []
    const boxOf = el => el.getBoundingClientRect()
    const tell = (el, what) => {
      const { width, height } = boxOf(el)
      found.push(
        `${el.className || el.tagName} ${what}: ${Math.round(width)}×${Math.round(height)}`,
      )
    }
    for (const el of scene.querySelectorAll(
      '.yp, .yp img, .srt-bar, .sh-cell, .sg-bubble, .mk-avatar, .sv-unknown, .sv-share, canvas',
    )) {
      if (Math.min(boxOf(el).width, boxOf(el).height) < 8) tell(el, 'too small')
    }
    // One stretched by a tenth still looks sharp.
    for (const el of scene.querySelectorAll('img')) {
      if (boxOf(el).height > el.naturalHeight * 1.1) tell(el, 'larger than its picture')
    }
    for (const el of scene.querySelectorAll('.yp')) {
      if (Math.abs(el.offsetWidth / el.offsetHeight - 2 / 3) > 0.02) tell(el, 'out of shape')
      const image = el.querySelector('img')
      if (image && !image.naturalWidth) tell(el, 'without its image')
    }
    // A column too short for its posters lays them one over the other.
    for (const column of scene.querySelectorAll('.so-wall > div')) {
      const [first, second] = column.children
      if (second.offsetTop < first.offsetTop + first.offsetHeight) tell(second, 'over another one')
    }
    // Whatever their number, the last row of trophies stands in the middle.
    const trophies = [...scene.querySelectorAll('.st li')]
    const row = trophies.filter(one => one.offsetTop === trophies.at(-1).offsetTop)
    const middle = row.length && (boxOf(row[0]).left + boxOf(row.at(-1)).right) / 2
    if (row.length && Math.abs(middle - window.innerWidth / 2) > 2) tell(row[0], 'aside')

    const body = scene.querySelector('.yst-body')
    // The cards of the months go past the edges of a phone on purpose, and the halo of a frame can.
    for (const el of body.querySelectorAll('*')) {
      if (el.closest('.sm, .sr-only, .sk-card, .pt-avf-layer')) continue
      const { left, right, width } = boxOf(el)
      if (width && (left < -1 || right > window.innerWidth + 1)) tell(el, 'out of the page')
    }
    for (const el of body.querySelectorAll('dt, dd, li, p, td, th, button')) {
      if (el.closest('.sr-only, .srt, .sf-card') || getComputedStyle(el).display === 'inline')
        continue
      if (el.scrollWidth > el.clientWidth + 1) tell(el, `cut (${el.textContent.trim()})`)
    }
    const bar = boxOf(document.querySelector('.yb')).bottom
    const next = document.querySelector('.yst-next')
    const { top, bottom, left, right } = boxOf(body)
    if (top < bar) tell(body, 'under the bar')
    if (bottom > (next ? boxOf(next).top : window.innerHeight)) tell(body, 'under the button')
    if (Math.abs((left + right) / 2 - window.innerWidth / 2) > 2) tell(body, 'aside')
    return found
  })
}
