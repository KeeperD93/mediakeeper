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
  showToast: vi.fn(),
}))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => h.confirm }))
vi.mock('@/composables/useApi', async original => ({ ...(await original()), useApi: () => h }))
vi.mock('@/composables/portal/usePortalAuth', () => ({
  usePortalAuth: () => ({ profile: ref({ role: 'viewer' }) }),
}))

vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast: h.showToast }) }))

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

const told = () => h.showToast.mock.calls.map(([, type]) => type)

beforeEach(() => {
  vi.clearAllMocks()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  h.apiPost.mockResolvedValue({ success: true })
  h.apiDelete.mockResolvedValue({ success: true })
  h.apiFetch.mockResolvedValue({ json: async () => ({ success: true }) })
  detail = { items: [], items_total: 0, contributors: [BOB, SOMEBODY], contributors_total: 2 }
})

describe('the owner of a shared list', () => {
  it.each([
    [false, false, null],
    [false, true, null],
    [true, false, '/api/portal/lists/5/contributors/71'],
    [true, true, '/api/portal/lists/5/contributors/71?with_titles=true'],
  ])('answers %s, with the titles: %s, to one question', async (answer, ticked, asked) => {
    h.confirm.mockImplementation(async ({ option }) => {
      expect(option.checked).toBe(false) // their titles stay unless asked for
      option.checked = ticked
      return answer
    })
    const page = await open()

    await named(page, 'remove', 'Bob').trigger('click')
    await flushPromises()

    expect(h.apiDelete.mock.calls).toEqual(asked ? [[asked]] : [])
    expect(h.confirm).toHaveBeenCalledOnce()
    expect(h.confirm.mock.calls[0][0].message).toContain('Bob')
  })

  it('takes off a private profile without ever reading its name', async () => {
    h.confirm.mockResolvedValue(true)
    const page = await open()
    await named(page, 'remove', t('portal.lists.numberedMember', { n: 72 })).trigger('click')
    await flushPromises()
    expect(h.apiDelete.mock.calls[0][0]).toContain('/contributors/72')
  })

  it.each([0, 1, 3])('reads that %i titles are hidden by their own setting', async hidden => {
    detail = { ...detail, items_hidden: hidden }
    const lines = (await open()).findAll('.ale-hidden').map(line => line.text())
    expect(lines).toEqual(hidden ? [t('portal.lists.itemsHidden', { n: hidden }, hidden)] : [])
    if (hidden) expect(lines[0]).toContain(`${hidden} title${hidden > 1 ? 's' : ''} hidden`)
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

it('two private profiles do not bear the same name before their owner', async () => {
  detail = { ...detail, contributors: [SOMEBODY, { ...SOMEBODY, id: 73 }] }
  const page = await open()
  const called = n => t('portal.lists.numberedMember', { n })
  expect([72, 73].map(n => named(page, 'remove', called(n)).exists())).toEqual([true, true])
})

it.each([
  [false, []],
  [true, [['/api/portal/lists/5/contributors/me']]],
])('leaving a list, answered %s', async (answer, asked) => {
  h.confirm.mockResolvedValue(answer)
  detail = { ...detail, takes_part: true }
  const page = await open({ ...LIST, is_owner: false })

  await page.find('.ale-leave').trigger('click')
  await flushPromises()

  expect(h.apiDelete.mock.calls).toEqual(asked)
  expect(h.confirm.mock.calls[0][0].message).toContain('Test list')
})

it('there is nothing to leave for whoever takes no part', async () => {
  const page = await open({ ...LIST, is_owner: false })
  expect(page.find('.ale-leave').exists()).toBe(false)
})

it('taking a title out of a long list leaves it as long as it was', async () => {
  const asked = url => Number(new URL(url, 'http://app.test').searchParams.get('page_size'))
  const films = n =>
    Array.from({ length: n }, (_, i) => ({
      id: i + 1,
      tmdb_id: i + 1,
      media_type: 'movie',
      title: `Test Movie ${i + 1}`,
      can_remove: true,
    }))
  detail = { ...detail, items: films(50), items_total: 120 }
  const page = await open()
  await page.find('.ale .pmlm').trigger('click') // the second page
  await flushPromises()
  h.apiGet.mockImplementation(async url => {
    if (url.includes('/history')) return { items: [] }
    if (!url.includes('/lists/5')) return { items: [LIST] }
    return { ...detail, items: films(asked(url)), items_total: 119 }
  })

  await page.find('.ale-item-remove').trigger('click')
  await flushPromises()

  expect(page.findAll('.ale-item')).toHaveLength(100)
})

it('leaving a list that closes behind them says one thing only', async () => {
  h.confirm.mockResolvedValue(true)
  detail = { ...detail, takes_part: true }
  const page = await open({ ...LIST, is_owner: false })
  h.apiGet.mockImplementation(async url => {
    if (url.includes('/lists/5')) throw new Error('not_found')
    return { items: [] }
  })

  await page.find('.ale-leave').trigger('click')
  await flushPromises()

  expect(page.findComponent({ name: 'ListExpansion' }).exists()).toBe(false)
  expect(told()).toEqual(['ok'])
})

it.each([
  [
    'takes a title out',
    page => page.findComponent({ name: 'ListExpansion' }).vm.$emit('remove-item', 1),
  ],
  ['leaves', page => page.find('.ale-leave').trigger('click')],
])('a list closed meanwhile goes from the screen of whoever %s', async (_, act) => {
  h.confirm.mockResolvedValue(true)
  h.apiDelete.mockRejectedValue(new Error('forbidden'))
  h.apiFetch.mockRejectedValue(new Error('forbidden'))
  detail = { ...detail, takes_part: true }
  const page = await open({ ...LIST, is_owner: false })
  h.apiGet.mockResolvedValue({ items: [] })

  await act(page)
  await flushPromises()

  expect(page.findComponent({ name: 'ListExpansion' }).exists()).toBe(false)
  expect(told()).toEqual(['err'])
})

it('somebody who left meanwhile goes from the screen, and it is said', async () => {
  h.confirm.mockResolvedValue(true)
  h.apiDelete.mockRejectedValue(new Error('contributor_gone'))
  const page = await open()
  detail = { ...detail, contributors: [SOMEBODY] }

  await named(page, 'remove', 'Bob').trigger('click')
  await flushPromises()

  expect(told()).toEqual(['err'])
  expect(named(page, 'remove', 'Bob').exists()).toBe(false)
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
