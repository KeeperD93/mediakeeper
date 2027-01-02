/**
 * The two lists of the news tab: what is on show or to come, then the history. Each has its own
 * pages, and a list that could not be read never passes for an empty one.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { ref } from 'vue'
import { mountInFrench } from '@/__tests__/pollFixtures'

const apiGet = vi.fn()
const apiDelete = vi.fn()
const loading = ref(false)
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet, apiDelete, loading }),
}))
vi.mock('@/composables/useAuth', () => ({ useAuth: () => ({ user: { value: null } }) }))
vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => async () => true }))

import AdminNews from '../AdminNews.vue'

const item = id => ({
  id,
  title: `News ${id}`,
  content: '<p>Text.</p>',
  type: 'announcement',
  pinned: false,
  reactions_enabled: true,
  counted_from_start: true,
  start_at: null,
  end_at: null,
  created_at: '2026-12-01T10:00:00Z',
  stats: { seen: 0, opened: 0, opens: 0, reactions: {} },
})
let server
let page
const open = async () => {
  page = mountInFrench(AdminNews)
  await flushPromises()
}
/** Each list on screen: its title, what it holds, and what else it says. */
const lists = () =>
  page.findAll('section').map(one => ({
    title: one.get('h2').text(),
    items: one.findAll('.pt-news-title').map(title => title.text()),
  }))
const press = async (scope, text) => {
  await scope.findAll('button').find(one => one.text() === text).trigger('click') // prettier-ignore
  await flushPromises()
}

beforeEach(() => {
  vi.clearAllMocks()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  server = { false: [item(5), item(4)], true: [item(3), item(2), item(1)] }
  apiGet.mockImplementation(async url => {
    const query = new URL(url, 'http://test').searchParams
    const held = server[query.get('past')]
    if (!held) throw new Error('http_500')
    const from = Number(query.get('cursor') ?? 0)
    const items = held.slice(from, from + 2)
    const more = from + 2 < held.length
    return { items, has_more: more, next_cursor: more ? String(from + 2) : null }
  })
})
afterEach(() => page?.unmount())

describe('AdminNews.vue — what is on show, then the history', () => {
  it('sorts them apart, and turns the pages of one alone', async () => {
    await open()
    expect(lists()).toEqual([
      { title: 'En cours et à venir', items: ['News 5', 'News 4'] },
      { title: 'Historique', items: ['News 3', 'News 2'] },
    ])
    await press(page.findAll('section')[1], 'Charger plus')
    expect(lists().map(list => list.items)).toEqual([
      ['News 5', 'News 4'],
      ['News 3', 'News 2', 'News 1'],
    ])
  })

  it('says it when nothing is on show, and has no history without one', async () => {
    server = { false: [], true: [] }
    await open()
    expect(lists()).toEqual([{ title: 'En cours et à venir', items: [] }])
    expect(page.text()).toContain('Aucune actualité en cours')
  })

  it('never says that there is none while it is still reading', async () => {
    server = { false: [], true: [] }
    loading.value = true
    await open()
    expect(page.text()).not.toContain('Aucune actualité en cours')
    expect(page.text()).toContain('Chargement')
    loading.value = false
    await flushPromises()
    expect(page.text()).toContain('Aucune actualité en cours')
  })

  it.each([
    ['false', 0],
    ['true', 1],
  ])('offers to read again a list that failed (past=%s)', async (past, place) => {
    const held = server[past]
    server[past] = null
    await open()
    const section = () => page.findAll('section')[place]
    expect(section().get('[role="alert"]').text()).toContain('Réessayer')
    expect(page.text()).not.toContain('Aucune actualité en cours')

    server[past] = held
    await press(section(), 'Réessayer')
    expect(section().find('[role="alert"]').exists()).toBe(false)
    expect(lists()[place].items).toHaveLength(2)
  })

  it('reads both again after a deletion', async () => {
    apiDelete.mockImplementation(async () => server.true.shift())
    await open()
    await page.findAll('section')[1].get('.pt-icon-btn--danger').trigger('click')
    await flushPromises()
    expect(apiDelete).toHaveBeenCalledWith('/api/portal/news/3')
    expect(lists().map(list => list.items)).toEqual([
      ['News 5', 'News 4'],
      ['News 2', 'News 1'],
    ])
  })
})
