/** Who fills a shared list: its owner takes them off, with their titles or not, and lets them back in. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount, RouterLinkStub } from '@vue/test-utils'
import { ref } from 'vue'

const h = vi.hoisted(() => ({
  confirm: vi.fn(),
  apiGet: vi.fn(),
  apiPost: vi.fn(),
  apiDelete: vi.fn(),
  apiFetch: vi.fn(),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => h.confirm }))
vi.mock('@/composables/useApi', async original => ({ ...(await original()), useApi: () => h }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ role: 'viewer' }) }),
}))

import i18n from '@/i18n'
import PortalLists from '@/views/portal/PortalLists.vue'

const t = i18n.global.t
const LIST = {
  id: 5,
  name: 'Test list',
  privacy: 'collaborative',
  owner_username: 'Alice',
  is_owner: true,
}
const BOB = { id: 71, user_id: 2, username: 'Bob', muted: false }
const SOMEBODY = { id: 72, user_id: null, username: null, muted: false }
let detail

async function open(list = LIST) {
  h.apiGet.mockImplementation(async url => {
    if (url.includes('/history')) return { items: [] }
    if (url.includes('/lists/5')) return detail
    return { items: [list] }
  })
  const page = mount(PortalLists, {
    global: {
      plugins: [i18n],
      mocks: { $t: t },
      stubs: { RouterLink: RouterLinkStub, TabStrip: true, teleport: true },
    },
  })
  await flushPromises()
  await page.findComponent({ name: 'ListRow' }).vm.$emit('toggle', 5)
  await flushPromises()
  return page
}
const named = (page, key, name) =>
  page.find(`[aria-label="${t(`portal.lists.contributor.${key}`, { name })}"]`)

beforeEach(() => {
  vi.clearAllMocks()
  h.apiPost.mockResolvedValue({ success: true })
  h.apiDelete.mockResolvedValue({ success: true })
  h.apiFetch.mockResolvedValue({ json: async () => ({ success: true }) })
  detail = { items: [], items_total: 0, contributors: [BOB, SOMEBODY], contributors_total: 2 }
})

describe('the owner of a shared list', () => {
  it.each([
    [[false], null],
    [[true, false], '/api/portal/lists/5/contributors/71'],
    [[true, true], '/api/portal/lists/5/contributors/71?with_titles=true'],
  ])('answers %j before somebody is taken off', async (answers, asked) => {
    for (const answer of answers) h.confirm.mockResolvedValueOnce(answer)
    const page = await open()

    await named(page, 'remove', 'Bob').trigger('click')
    await flushPromises()

    expect(h.apiDelete.mock.calls).toEqual(asked ? [[asked]] : [])
    expect(h.confirm.mock.calls[0][0].message).toContain('Bob')
  })

  it('takes off a private profile without ever reading its name', async () => {
    h.confirm.mockResolvedValue(true)
    const page = await open()
    await named(page, 'remove', t('portal.lists.someMember')).trigger('click')
    await flushPromises()
    expect(h.apiDelete.mock.calls[0][0]).toContain('/contributors/72')
  })

  it('lets back in whoever was taken off, and sees it at once', async () => {
    detail = { ...detail, contributors: [{ ...BOB, muted: true }] }
    const page = await open()
    expect(named(page, 'remove', 'Bob').exists()).toBe(false)
    detail = { ...detail, contributors: [BOB] }

    await named(page, 'restore', 'Bob').trigger('click')
    await flushPromises()

    expect(h.apiPost.mock.calls[0][0]).toBe('/api/portal/lists/5/contributors/71/restore')
    expect(named(page, 'remove', 'Bob').exists()).toBe(true)
  })

  it('no longer sees a title once it is out', async () => {
    const title = {
      id: 9,
      tmdb_id: 1,
      media_type: 'movie',
      title: 'Test Movie',
      can_remove: true,
      added_by: { username: 'Bob' },
    }
    detail = { ...detail, items: [title], items_total: 1 }
    const page = await open()
    expect(page.find('.ale-item').text()).toContain(t('portal.lists.addedBy', { name: 'Bob' }))
    detail = { ...detail, items: [], items_total: 0 }

    await page.find('.ale-item-remove').trigger('click')
    await flushPromises()

    expect(page.find('.ale-item').exists()).toBe(false)
  })
})

it('the others take nobody off, and only take out what the server says is theirs', async () => {
  const film = (id, can_remove) => ({
    id,
    tmdb_id: id,
    media_type: 'movie',
    title: `Test Movie ${id}`,
    can_remove,
  })
  detail = {
    ...detail,
    items: [film(1, false), film(2, true)],
    items_total: 2,
    contributors_total: 140,
  }
  const page = await open({ ...LIST, is_owner: false })

  expect(page.text()).toContain(t('portal.lists.ownedBy', { name: 'Alice' }))
  expect(named(page, 'remove', 'Bob').exists()).toBe(false)
  expect(page.findAll('.ale-item').map(row => row.find('.ale-item-remove').exists())).toEqual([
    false,
    true,
  ])
  expect(page.find('.ale-contrib-more').text()).toBe(
    t('portal.lists.contributor.more', { n: 138 }, 138),
  )
})
