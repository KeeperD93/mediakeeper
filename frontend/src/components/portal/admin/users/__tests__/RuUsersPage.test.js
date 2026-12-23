/**
 * "Sync Emby IDs" on the users page: the links it would have to change wait in a window, and
 * only the ones the administrator picks there are changed.
 */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, shallowMount } from '@vue/test-utils'

const { api, showToast } = vi.hoisted(() => ({
  api: {
    fetchUsers: vi.fn(),
    fetchStats: vi.fn(),
    fetchTags: vi.fn(),
    syncEmbyIds: vi.fn(),
    linkEmbyAccounts: vi.fn(),
  },
  showToast: vi.fn(),
}))

vi.mock('@/i18n', () => ({ default: {}, getLocale: () => 'fr' }))
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: (key, params) => (params ? `${key}:${JSON.stringify(params)}` : key) }),
}))
vi.mock('@/composables/portal/usePortalAdminUsers', () => ({ usePortalAdminUsers: () => api }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => vi.fn() }))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))
vi.mock('@/composables/useApi', () => ({
  resolveScopedError: (scope, code) => `${scope}.${code}`,
}))

import RuEmbyChangesModal from '@/components/portal/admin/users/RuEmbyChangesModal.vue'
import RuUsersPage from '@/components/portal/admin/users/RuUsersPage.vue'

const TOASTS = 'requestsAdmin.users.toasts'
const ERRORS = 'requestsAdmin.users.errors'
const WAITING = [{ profile_id: 1, username: 'alice', emby_user_id: 'emby-a' }]
const CHOSEN = [{ profile_id: 1, emby_user_id: 'emby-a' }]
const SYNCED = {
  ok: true,
  updated: 2,
  already_linked: 3,
  unmatched: 1,
  emails_synced: 4,
  changes: WAITING,
}

const linksOf = count =>
  Array.from({ length: count }, (_, n) => ({ profile_id: n, emby_user_id: `emby-${n}` }))
const changesWindow = w => w.getComponent(RuEmbyChangesModal)
const syncButton = w => w.findAll('.ru-page-actions button')[0]

async function synced() {
  const w = shallowMount(RuUsersPage)
  await flushPromises()
  api.fetchUsers.mockClear()
  await syncButton(w).trigger('click')
  await flushPromises()
  return w
}

async function choose(w) {
  api.fetchUsers.mockClear()
  showToast.mockClear()
  changesWindow(w).vm.$emit('apply', CHOSEN)
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  api.fetchUsers.mockResolvedValue({ items: [], total: 0 })
  api.fetchStats.mockResolvedValue({})
  api.fetchTags.mockResolvedValue({ tags: [] })
  api.syncEmbyIds.mockResolvedValue(SYNCED)
})

describe('the sync', () => {
  it('says what it filled, reads the list again and shows what waits', async () => {
    const w = await synced()

    expect(showToast).toHaveBeenCalledExactlyOnceWith(
      `${TOASTS}.embyIdsSynced:{"updated":2,"already":3,"unmatched":1,"emails":4}`,
      'ok',
    )
    expect(api.fetchUsers).toHaveBeenCalledOnce()
    expect(changesWindow(w).props()).toEqual({ changes: WAITING, busy: false })
    expect(api.linkEmbyAccounts).not.toHaveBeenCalled()
  })

  it.each([
    ['leaves the word to the window when it concerns nobody else', { unmatched: 0 }, 0],
    ['says what it filled', { updated: 2, unmatched: 0 }, 1],
    ['says that somebody was not found', { unmatched: 1 }, 1],
    ['says that nothing had to change', { unmatched: 0, changes: [] }, 1],
  ])('%s', async (_, found, toasts) => {
    const answer = { ...SYNCED, updated: 0, ...found }
    api.syncEmbyIds.mockResolvedValue(answer)
    const w = await synced()

    expect(showToast).toHaveBeenCalledTimes(toasts)
    expect(changesWindow(w).props('changes')).toEqual(answer.changes)
  })

  it('cannot be run twice at once', async () => {
    let answer
    api.syncEmbyIds.mockReturnValue(new Promise(resolve => (answer = resolve)))
    const w = await synced()
    expect(syncButton(w).element.disabled).toBe(true)

    answer(SYNCED)
    await flushPromises()
    expect(syncButton(w).element.disabled).toBe(false)
  })

  it.each([
    [
      'an unreachable media server',
      () => api.syncEmbyIds.mockResolvedValue({ error: 'no_source' }),
    ],
    ['a failed request', () => api.syncEmbyIds.mockRejectedValue(new Error('no_source'))],
  ])('says %s, and nothing else', async (_, fails) => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    fails()
    const w = await synced()

    expect(showToast).toHaveBeenCalledExactlyOnceWith(`${ERRORS}.no_source`, 'err')
    expect(changesWindow(w).props()).toEqual({ changes: [], busy: false })
    console.error.mockRestore()
  })
})

describe('the links that wait', () => {
  it('stay as they are when the window is closed', async () => {
    const w = await synced()
    changesWindow(w).vm.$emit('close')
    await flushPromises()

    expect(changesWindow(w).props('changes')).toEqual([])
    expect(api.linkEmbyAccounts).not.toHaveBeenCalled()
  })

  it('are changed once chosen, then the list is read again', async () => {
    let answer
    api.linkEmbyAccounts.mockReturnValue(new Promise(resolve => (answer = resolve)))
    const w = await synced()
    await choose(w)
    expect(changesWindow(w).props()).toEqual({ changes: WAITING, busy: true })

    answer({ ok: true, linked: 1, refused: [] })
    await flushPromises()

    expect(api.linkEmbyAccounts).toHaveBeenCalledExactlyOnceWith(CHOSEN)
    expect(showToast).toHaveBeenCalledExactlyOnceWith(
      `${TOASTS}.embyChangesDone:{"linked":1,"refused":0}`,
      'ok',
    )
    expect(changesWindow(w).props('changes')).toEqual([])
    expect(api.fetchUsers).toHaveBeenCalledOnce()
  })

  it('stop at the batch that finds no media server, and stay in the window', async () => {
    api.linkEmbyAccounts
      .mockResolvedValueOnce({ ok: true, linked: 100, refused: [] })
      .mockResolvedValueOnce({ error: 'no_source' })
    const w = await synced()
    showToast.mockClear()
    changesWindow(w).vm.$emit('apply', linksOf(250))
    await flushPromises()

    expect(api.linkEmbyAccounts).toHaveBeenCalledTimes(2)
    expect(showToast).toHaveBeenCalledExactlyOnceWith(`${ERRORS}.no_source`, 'err')
    expect(changesWindow(w).props()).toEqual({ changes: WAITING, busy: false })
  })

  it('are sent in batches, and counted together', async () => {
    const all = linksOf(501)
    api.linkEmbyAccounts.mockImplementation(async links => ({
      ok: true,
      linked: links.length,
      refused: [],
    }))
    const w = await synced()
    showToast.mockClear()
    changesWindow(w).vm.$emit('apply', all)
    await flushPromises()

    const sent = api.linkEmbyAccounts.mock.calls.map(([links]) => links)
    expect(sent.map(links => links.length)).toEqual([100, 100, 100, 100, 100, 1])
    expect(sent.flat()).toEqual(all)
    expect(showToast).toHaveBeenCalledExactlyOnceWith(
      `${TOASTS}.embyChangesDone:{"linked":501,"refused":0}`,
      'ok',
    )
  })

  it('are counted apart when one was refused meanwhile', async () => {
    api.linkEmbyAccounts.mockResolvedValue({ ok: true, linked: 0, refused: [{ profile_id: 1 }] })
    await choose(await synced())

    expect(showToast).toHaveBeenCalledExactlyOnceWith(
      `${TOASTS}.embyChangesPartly:{"linked":0,"refused":1}`,
      'warn',
    )
  })

  it('stay in the window when the request fails', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    api.linkEmbyAccounts.mockRejectedValue(new Error('no_source'))
    const w = await synced()
    await choose(w)

    expect(showToast).toHaveBeenCalledExactlyOnceWith(`${ERRORS}.no_source`, 'err')
    expect(changesWindow(w).props()).toEqual({ changes: WAITING, busy: false })
    console.error.mockRestore()
  })
})
