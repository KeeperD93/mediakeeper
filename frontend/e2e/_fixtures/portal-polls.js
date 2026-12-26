// Polls as the server describes them (`GET /api/portal/polls`), with fictional content, and
// the daily digest they are answered in, played by a small server that remembers the answer.

import { expect } from '@playwright/test'
import { jsonResponse } from './api-mocks.js'
import {
  DEFAULT_VIEWER_PROFILE,
  mockAuthenticatedPortal,
  portalListsHandlers,
} from './portal-auth-mocks.js'
import { DIGEST } from './portal-daily-digest.js'

const HOUR = 3600e3
const pad = n => String(n).padStart(2, '0')
/** A wall time without a zone, as the server sends the end on its own clock. */
const wallTime = date =>
  `${date.getUTCFullYear()}-${pad(date.getUTCMonth() + 1)}-${pad(date.getUTCDate())}T18:30:00`

/** Open for two more days, two answers, names on show, unless told otherwise. */
export function aPoll(changes = {}) {
  const end = new Date(Date.now() + 49 * HOUR)
  return {
    id: 7,
    question: 'Which movie?',
    description: null,
    options: ['Comedy', 'Drama'],
    free_text: false,
    multiple: false,
    anonymous: false,
    results_visible: true,
    names_visible: true,
    revision: 1,
    open: true,
    ends_at: end.toISOString(),
    ends_local: wallTime(end),
    voters: 3,
    votes: [2, 1],
    leading: [0],
    shows_names: true,
    ...changes,
  }
}

/** The same poll as a member reads it, not answered yet. */
export const asked = (changes = {}) =>
  aPoll({ answered: false, answer: null, reward: { xp: 100, at_end: false }, ...changes })

/** Nobody reads the names, administrators included. */
export const NAMELESS = Object.freeze({
  anonymous: true,
  names_visible: false,
  shows_names: false,
  reward: { xp: 100, at_end: true },
})

/**
 * Until the window stood still for longer than the choices need to be sent (`POLL_SETTLE_MS`),
 * counted from what it draws: on a busy machine, a frame may take its time.
 */
export const settled = page =>
  page.locator('.dd-full, .ddc').evaluate(
    content =>
      new Promise(resolve => {
        let still
        const observer = new ResizeObserver(() =>
          requestAnimationFrame(() =>
            requestAnimationFrame(() => {
              clearTimeout(still)
              still = setTimeout(() => {
                observer.disconnect()
                resolve()
              }, 600)
            }),
          ),
        )
        observer.observe(content)
      }),
  )

/**
 * Opens the daily digest in French with this poll in it, its choices ready to be tapped.
 * Returns what the page sent: `calls`, each address asked since, and `answers`, each one posted. `failing.status`: what
 * every call about the polls gets back while it is set.
 */
export async function openDigestWithPoll(
  page,
  poll,
  { compact = false, path = '/portal/lists' } = {},
) {
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.addInitScript(() => window.localStorage.setItem('mediakeeper_locale', 'fr'))
  const calls = []
  const answers = []
  const failing = { status: 0 }
  let own = null
  const shown = () => ({ ...poll, answer: poll.anonymous ? null : own })

  function answer(route, body) {
    answers.push(body)
    const { picks, text } = body
    const votes = poll.votes.map(
      (count, place) => count + picks.includes(place) - (own?.picks.includes(place) ?? 0),
    )
    const first = !own
    own = text ? { picks, text } : { picks }
    const most = Math.max(...votes)
    const leading = votes.flatMap((count, place) => (count === most ? [place] : []))
    poll = { ...poll, votes, leading, voters: poll.voters + first, answered: true }
    return jsonResponse({ ok: true, xp: first && !poll.reward?.at_end ? 100 : 0 })(route)
  }

  const tracker = await mockAuthenticatedPortal(page, {
    profile: { ...DEFAULT_VIEWER_PROFILE, language: 'fr' },
    pageHandlers: portalListsHandlers(),
    extraOverrides: [
      {
        name: 'portal-daily-digest-with-a-poll',
        match: url => url.pathname === '/api/portal/daily-digest',
        handler: route =>
          jsonResponse({
            member: DEFAULT_VIEWER_PROFILE.user_id,
            dismissed: false,
            compact,
            digest: { ...DIGEST, polls: [shown()] },
          })(route),
      },
      {
        name: 'portal-daily-digest-close',
        match: url => url.pathname === '/api/portal/daily-digest/dismiss',
        handler: jsonResponse({ success: true }),
      },
      {
        name: 'polls',
        match: url => url.pathname.startsWith('/api/portal/polls'),
        handler: (route, request) => {
          const { pathname, search } = new URL(request.url())
          calls.push(`${request.method()} ${pathname}${search}`)
          if (failing.status) return jsonResponse({}, failing.status)(route)
          if (pathname.endsWith('/answer')) return answer(route, request.postDataJSON())
          if (pathname.endsWith('/mine')) return jsonResponse({ here: true, answer: own })(route)
          if (pathname.endsWith('/answers')) {
            const items = poll.shows_names
              ? [{ name: 'Alice' }, { name: 'Bob' }]
              : [{ text: 'A western' }]
            return jsonResponse({ total: items.length, items })(route)
          }
          return jsonResponse({ items: [shown()], member: DEFAULT_VIEWER_PROFILE.user_id })(route)
        },
      },
    ],
  })
  await page.goto(path)
  await expect(page.getByRole('dialog', { name: "Quoi de neuf aujourd'hui ?" })).toBeVisible()
  const card = page.getByRole('article', { name: poll.question })
  await expect(card).toBeVisible()
  await settled(page)
  return { calls, answers, failing, tracker, card }
}
