// The journeys a member takes most, replayed on every engine: Chromium, and those of
// Safari and Firefox. They ask what an engine can get wrong: does the page draw, does it
// react, does it fit the screen, does the code run to the end.

import { test as base, expect } from '@playwright/test'
import { jsonResponse } from './_fixtures/api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalSettingsHandlers,
  signInAnswer,
} from './_fixtures/portal-auth-mocks.js'
import { DIGEST, openDigest } from './_fixtures/portal-daily-digest.js'
import { portalHomeHandlers } from './_fixtures/portal-home.js'

const ENGLISH = { ...DEFAULT_VIEWER_PROFILE, language: 'en' }

const answer = (pathname, body, method) => ({
  name: pathname,
  match: (url, request) => url.pathname === pathname && (!method || request.method() === method),
  handler: jsonResponse(body),
})

const HOME = [
  ...portalHomeHandlers({ instant: true }),
  answer('/api/portal/trailers/resolve', null),
]

const FILM = {
  id: 12345,
  tmdb_id: 12345,
  media_type: 'movie',
  title: 'Test Movie',
  year: '2024',
  overview: 'A drama.',
  poster: 'data:image/gif;base64,R0lGODlhAQABAAAAACw=',
  backdrop: '',
  genres: ['Drama'],
  videos: [],
  cast: [],
  directors: [],
  recommendations: [],
}

const TITLE = [
  answer('/api/portal/catalog/detail/movie/12345', FILM),
  answer('/api/portal/trailers/resolve', null),
  answer('/api/portal/availability', { results: {} }),
  answer('/api/portal/requests/batch-status', { results: {} }),
]

/** Whatever the journey, the code raised no error and nothing sticks out sideways. */
const test = base.extend({
  page: async ({ page }, use) => {
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'en'))
    // The trailers come from another site.
    await page.route(/youtube/, route => route.abort())
    await use(page)
    expect(errors).toEqual([])
    const { content, screen } = await page.evaluate(() => ({
      content: document.documentElement.scrollWidth,
      screen: document.documentElement.clientWidth,
    }))
    expect(content).toBeLessThanOrEqual(screen)
  },
})

test('signs in and lands on the home', async ({ page }) => {
  let signedIn = false
  const { unexpected } = await mockAuthenticatedPortal(page, {
    profile: ENGLISH,
    pageHandlers: HOME,
    extraOverrides: [
      {
        name: 'signed-out',
        match: url => url.pathname === '/api/portal/auth/me' && !signedIn,
        handler: jsonResponse({ detail: 'Unauthenticated' }, 401),
      },
      {
        name: 'sign-in',
        match: url => url.pathname === '/api/auth/portal-login',
        handler: route => {
          signedIn = true
          return jsonResponse(signInAnswer(ENGLISH))(route)
        },
      },
    ],
  })
  await page.goto('/login?redirect=/portal')

  await page.locator('input[type="text"]').first().fill('Alice')
  await page.locator('input[type="password"]').fill('test-password')
  await page.locator('button.login-submit').click()

  await expect(page).toHaveURL(/\/portal$/)
  await expect(
    page
      .locator('.pt-hero')
      .getByText(/^Featured \d+$/)
      .first(),
  ).toBeVisible()
  expect(unexpected).toEqual([])
})

test('browses the home', async ({ page }) => {
  const { unexpected } = await mockAuthenticatedPortal(page, {
    profile: ENGLISH,
    pageHandlers: HOME,
  })
  await page.goto('/portal')

  await expect(page.getByRole('heading', { name: 'Top 20' })).toBeVisible()
  // A row further down only fills when it comes close to the screen.
  const oscars = page.getByText('Oscars & awards')
  await expect(oscars).toHaveCount(0)
  await page.getByRole('heading', { name: 'Platforms' }).scrollIntoViewIfNeeded()
  await expect(oscars).toBeVisible()
  expect(unexpected).toEqual([])
})

test('opens a title and asks for it', async ({ page }) => {
  const { unexpected } = await mockAuthenticatedPortal(page, {
    profile: ENGLISH,
    pageHandlers: TITLE,
  })
  await page.goto('/portal/media/movie/12345')

  await expect(page.getByRole('heading', { name: 'Test Movie' })).toBeVisible()
  await page.locator('.vmd2-actions').getByRole('button', { name: 'Request' }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  expect(unexpected).toEqual([])
})

// The line of a list greys out once the title is in it, and the browser drops the focus.
test('puts a title in three lists from the keyboard', async ({ page }) => {
  const mine = { privacy: 'private', is_owner: true, can_add: true, item_count: 0 }
  const items = [1, 2, 3, 4, 5].map(id => ({ ...mine, id, name: `List ${id}` }))
  const filled = []
  await mockAuthenticatedPortal(page, {
    profile: ENGLISH,
    pageHandlers: [
      ...TITLE,
      answer('/api/portal/lists', { items }),
      answer('/api/portal/lists/public', { items: [] }),
      {
        name: 'add',
        match: url => /\/lists\/\d+\/items$/.test(url.pathname),
        handler: (route, request) => {
          filled.push(Number(new URL(request.url()).pathname.split('/').at(-2)))
          return jsonResponse({ success: true, duplicates: 0 })(route)
        },
      },
    ],
  })
  await page.goto('/portal/media/movie/12345')
  await page.getByTitle('Add to list').click()
  const line = id => page.getByRole('dialog').getByRole('button', { name: `List ${id}` })
  await line(2).focus()

  for (const id of [2, 3, 4]) {
    await expect(line(id)).toBeFocused()
    await page.keyboard.press('Enter')
    await expect(line(id)).toBeDisabled()
    await expect(line(id + 1)).toBeEnabled()
    await expect(page.locator('body')).toBeFocused()
    await page.keyboard.press('Tab')
  }

  await expect(line(5)).toBeFocused()
  expect(filled).toEqual([2, 3, 4])
})

test('changes tab in the settings', async ({ page }) => {
  const { unexpected } = await mockAuthenticatedPortal(page, {
    profile: ENGLISH,
    pageHandlers: portalSettingsHandlers({ profile: ENGLISH }),
  })
  await page.goto('/portal/settings')

  await page.getByRole('tab', { name: 'Preferences' }).click()
  await expect(page).toHaveURL(/#preferences$/)
  await expect(page.getByRole('heading', { name: 'Interface language' })).toBeVisible()
  // Nothing to save yet.
  await expect(page.locator('.pt-settings-savebar')).toHaveCount(0)
  expect(unexpected).toEqual([])
})

test('waits in the cinema room and talks', async ({ page }) => {
  const seat = (id, username, seat_index) => ({
    id,
    user_id: id,
    username,
    seat_index,
    status: 'accepted',
    is_currently_in_room: true,
    user_step: 0,
  })
  const room = {
    id: 1,
    title: 'Test Movie Night',
    kind: 'public',
    status: 'scheduled',
    scheduled_at: new Date(Date.now() + 10 * 60_000).toISOString(),
    max_participants: 5,
    current_step: 0,
    tmdb_ids: [{ tmdb_id: 12345, media_type: 'movie', title: 'Test Movie' }],
    invitations: [seat(ENGLISH.user_id, 'Alice', 0), seat(102, 'Bob', 1)],
  }
  const message = {
    id: 7,
    user_id: ENGLISH.user_id,
    username: 'Alice',
    content: 'Hello Bob',
    sent_at: new Date().toISOString(),
  }
  const ROOM = '/api/portal/events/rooms/1'
  const { unexpected } = await mockAuthenticatedPortal(page, {
    profile: ENGLISH,
    pageHandlers: [
      answer(`${ROOM}/enter`, { event: room }),
      answer(ROOM, room),
      answer(`${ROOM}/heartbeat`, { ok: true }),
      answer(`${ROOM}/leave`, { ok: true }),
      answer(`${ROOM}/marathon-progress`, { items: [] }),
      answer(`${ROOM}/messages`, message, 'POST'),
      answer(`${ROOM}/messages`, { items: [] }, 'GET'),
      answer('/api/portal/availability', { results: {} }),
      answer('/api/portal/trailers/random', { items: [] }),
    ],
  })
  await page.goto('/portal/rooms/1')

  await expect(page.locator('.pt-cr-countdown-value')).toHaveText(/09:\d\d/)
  await expect(page.locator('.pt-cr-stage').getByText('Bob').first()).toBeVisible()
  const chat = page.locator('.pt-erc')
  const field = chat.getByRole('textbox')
  if (!(await field.isVisible())) await chat.getByRole('button', { name: 'Open' }).click()
  await field.fill('Hello Bob')
  await field.press('Enter')
  await expect(chat.getByText('Hello Bob')).toBeVisible()
  expect(unexpected).toEqual([])
})

test('reads a formatted news item', async ({ page }) => {
  const words = 'Enough words to fill more than two lines on any screen. '.repeat(12)
  const content = `<h2>Hello</h2><p>${words}</p><ul><li><p>First line</p></li></ul>`
  await openDigest(page, true, { news: [{ ...DIGEST.news[0], content }] })
  const card = page.locator('.ddc-news')
  expect((await card.locator('.ddc-text').boundingBox()).height).toBeLessThan(60)

  await card.getByRole('button', { name: 'Lire la suite' }).click()

  await expect(card.getByText('First line')).toBeVisible()
  expect((await card.locator('.ddc-text').first().boundingBox()).height).toBeGreaterThan(60)
})

// One block for the closed card: only the measure of what is cut brings the button.
test('unfolds a news item made of a title and a list', async ({ page }) => {
  const content = `<h2>Hello</h2><ul>${'<li><p>A line</p></li>'.repeat(6)}</ul>`
  await openDigest(page, true, { news: [{ ...DIGEST.news[0], content }] })
  const card = page.locator('.ddc-news')

  await card.getByRole('button', { name: 'Lire la suite' }).click()

  expect((await card.locator('.ddc-text').boundingBox()).height).toBeGreaterThan(100)
})
