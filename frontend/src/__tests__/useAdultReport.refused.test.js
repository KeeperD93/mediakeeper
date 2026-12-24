/**
 * "Report as adult" when the call never reaches the route, through the real API
 * client: nothing says the report went out, and one message at most says why.
 */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

// Partial: ``src/i18n.js``, behind the API client, needs createI18n.
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => async () => true }))

import { buildRateLimitMessage } from '@/composables/handle429'
import { useAdultReport } from '@/composables/portal/useAdultReport'
import { useToast } from '@/composables/useToast'
import { stayOnPage } from '@/utils/signInPage'

const ENDPOINT = '/api/portal/catalog/adult-report'
const FILM = { tmdb_id: 12345, media_type: 'movie', title: 'Test Movie' }
const MEMBER = { isAdmin: false, canUndo: false }
const { toasts, removeToast } = useToast()
let fakeLocation

function answerWith(status, body) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => new Response(JSON.stringify(body), { status })),
  )
}

beforeEach(() => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  fakeLocation = { pathname: '/portal/media/movie/12345', search: '', href: '' }
  vi.stubGlobal('location', fakeLocation)
})

afterEach(() => {
  toasts.value.map(toast => toast.id).forEach(removeToast)
  stayOnPage()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  sessionStorage.clear()
})

it('says once that there were too many calls, and leaves the button', async () => {
  answerWith(429, { error: 'Rate limit exceeded: 10 per 1 minute' })
  const { sending, report } = useAdultReport()

  expect(await report(FILM, MEMBER)).toBeNull()

  expect(fetch.mock.calls.map(([url]) => url)).toEqual([ENDPOINT])
  expect(toasts.value.map(toast => toast.message)).toEqual([buildRateLimitMessage(null)])
  expect(sending.value).toBe(false)
  expect(fakeLocation.href).toBe('')
})

it('stays silent once the session is over: the page is leaving for the sign-in', async () => {
  answerWith(401, {})
  const { sending, report } = useAdultReport()

  expect(await report(FILM, MEMBER)).toBeNull()

  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    ENDPOINT,
    '/api/portal/admin/requests/enter',
  ])
  expect(toasts.value).toEqual([])
  expect(sending.value).toBe(false)
  expect(fakeLocation.href).toBe(
    `/login?redirect=${encodeURIComponent('/portal/media/movie/12345')}`,
  )
})
