/**
 * The way to the portal from the admin menu. Refused there, an administrator still has the
 * dashboard: nothing sends them to the sign-in page, as if their session had ended.
 */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const openSignInPage = vi.hoisted(() => vi.fn())
vi.mock('@/utils/signInPage', () => ({ isLeavingForSignIn: () => false, openSignInPage }))

import { useAppSidebar } from '@/composables/useAppSidebar'
import { STORAGE_KEYS } from '@/constants/storage'

const asked = vi.fn()

beforeEach(() => {
  sessionStorage.clear()
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options = {}) => {
      asked(`${options.method || 'GET'} ${url}`)
      const refused = url.endsWith('/enter')
      return {
        ok: !refused,
        status: refused ? 401 : 200,
        json: async () => (refused ? { detail: 'login_blocked' } : { current_version: '1.2.3' }),
      }
    }),
  )
})
afterEach(() => vi.unstubAllGlobals())

it('keeps an administrator the portal is closed to where they are', async () => {
  let sidebar
  mount({
    setup() {
      sidebar = useAppSidebar()
      return () => null
    },
  })
  await flushPromises()

  await sidebar.provisionPortalEntry()

  expect(asked).toHaveBeenLastCalledWith('POST /api/portal/admin/requests/enter')
  expect(openSignInPage).not.toHaveBeenCalled()
  expect(sessionStorage.getItem(STORAGE_KEYS.SESSION_EXPIRED)).toBeNull()
})
