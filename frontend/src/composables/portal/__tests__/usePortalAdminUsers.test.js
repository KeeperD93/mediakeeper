/**
 * The calls behind the Emby links of the users page: the addresses and the names the server
 * reads. It refuses a link sent under any other name, and ``_admin_emby_links_helpers.py``
 * sends it the same ones.
 */
import { beforeEach, expect, it, vi } from 'vitest'

const { apiGet, apiPost } = vi.hoisted(() => ({ apiGet: vi.fn(), apiPost: vi.fn() }))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet, apiPost }) }))

import { usePortalAdminUsers } from '@/composables/portal/usePortalAdminUsers'

const EMBY = '/api/portal/admin/users/emby'
const LINKS = [{ profile_id: 42, emby_user_id: 'emby-a' }]
const api = usePortalAdminUsers()

beforeEach(() => vi.clearAllMocks())

it('asks which Emby accounts the member shown can be linked to', async () => {
  await api.fetchEmbyAccounts(42)

  expect(apiGet).toHaveBeenCalledExactlyOnceWith(`${EMBY}/accounts?profile_id=42`)
})

it('names those a link is taken from', async () => {
  await api.linkEmbyAccounts(LINKS, [7, 9])

  expect(apiPost).toHaveBeenCalledExactlyOnceWith(`${EMBY}/links`, {
    links: LINKS,
    taken_from: [7, 9],
  })
})

it('takes a link from nobody unless told to', async () => {
  await api.linkEmbyAccounts(LINKS)

  expect(apiPost).toHaveBeenCalledExactlyOnceWith(`${EMBY}/links`, {
    links: LINKS,
    taken_from: [],
  })
})

it('runs the sync', async () => {
  await api.syncEmbyIds()

  expect(apiPost).toHaveBeenCalledExactlyOnceWith(`${EMBY}/sync-ids`, {})
})
