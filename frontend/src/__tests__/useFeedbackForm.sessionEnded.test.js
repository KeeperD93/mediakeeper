/**
 * A report sent once the session is over, through the real API client: nothing
 * went out, so nothing says it did, and the typed text stays in the form while
 * the page leaves for the sign-in.
 */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

// Partial: ``src/i18n.js``, behind the API client, needs createI18n.
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key }),
}))
vi.mock('vue-router', () => ({ useRoute: () => ({ name: 'portal-home', query: {} }) }))

import { useFeedbackForm } from '@/composables/useFeedbackForm'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

const ENDPOINT = '/api/portal/feedback'
let fakeLocation

beforeEach(() => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  fakeLocation = { pathname: '/portal', search: '', href: '' }
  vi.stubGlobal('location', fakeLocation)
  vi.stubGlobal(
    'fetch',
    vi.fn(async () => ({ status: 401, ok: false, json: async () => ({}) })),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  sessionStorage.clear()
})

it('announces nothing and keeps the text when the session ended before the send', async () => {
  const form = useFeedbackForm({ endpoint: () => ENDPOINT, showLocation: () => false })
  const { toasts, showToast } = useToast()
  const onSent = vi.fn()
  form.onOpen()
  form.title.value = 'Sample title'
  form.description.value = 'Sample description'
  showToast('Before', TOAST_TYPE.OK)

  await form.submit(onSent)

  expect(fetch.mock.calls.map(([url]) => url)).toEqual([
    ENDPOINT,
    '/api/portal/admin/requests/enter',
  ])
  expect(onSent).not.toHaveBeenCalled()
  expect(form.description.value).toBe('Sample description')
  expect(form.busy.value).toBe(false)
  expect(fakeLocation.href).toBe(`/login?redirect=${encodeURIComponent('/portal')}`)

  // A screen with a failure text of its own stays silent too: the page is leaving.
  showToast('Could not save.', TOAST_TYPE.ERR)
  expect(toasts.value.map(toast => toast.message)).toEqual(['Before'])
})
