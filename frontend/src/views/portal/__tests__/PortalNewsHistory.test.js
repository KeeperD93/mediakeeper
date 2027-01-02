/**
 * « News and polls »: what was announced can be read again a page at a time, a news item over
 * no longer takes a smiley, and a poll shows its numbers and nobody's name.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { aPoll, mountInFrench } from '@/__tests__/pollFixtures'

const apiGet = vi.fn()
const apiPost = vi.fn()
const apiPut = vi.fn()
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet, apiPost, apiPut }),
}))

import PortalNewsHistory from '../PortalNewsHistory.vue'

const NEWS = '/api/portal/news/history'
const POLLS = '/api/portal/polls/history'
const news = (id, changes = {}) => ({
  id,
  title: `Test news ${id}`,
  content: '<p>First.</p><p>Second.</p>',
  image_url: null,
  type: 'announcement',
  pinned: false,
  created_at: '2026-11-12T10:00:00Z',
  live: true,
  reactions: { counts: { like: 2 }, mine: null },
  ...changes,
})
const past = changes =>
  aPoll({ open: false, shows_names: false, ends_at: '2026-11-20T18:30:00Z', ...changes })

/** Who is signed in on this browser, as each page is told. */
let member
/** What each address answers, one page after the other. */
const answers = pages =>
  apiGet.mockImplementation(async url => {
    const [path] = url.split('?')
    const next = pages[path].shift()
    if (next instanceof Error) throw next
    return { items: next, next_cursor: pages[path].length ? 'next page' : null, member }
  })

let page
const open = async () => {
  page = mountInFrench(PortalNewsHistory)
  await flushPromises()
}
const button = text => page.findAll('button').find(one => one.text().includes(text))
const press = async text => {
  await button(text).trigger('click')
  await flushPromises()
}
const titles = () => page.findAll('.dd-more-title').map(one => one.text())

beforeEach(() => {
  vi.clearAllMocks()
  member = 42
  apiPost.mockResolvedValue({})
})
afterEach(() => page?.unmount())

describe('the news', () => {
  it('unfolds the whole text, and says so to the server', async () => {
    answers({ [NEWS]: [[news(3), news(2)]] })
    await open()
    expect(titles()).toEqual(['Test news 3', 'Test news 2'])
    expect(button('Test news 3').text()).toContain('12 nov. 2026')
    apiPost.mockClear()

    await press('Test news 2')
    expect(button('Test news 2').attributes('aria-expanded')).toBe('true')
    expect(page.get('.dd-more-body .news-text').element.innerHTML).toBe(news(2).content)
    expect(apiPost.mock.calls).toEqual([['/api/portal/news/2/opened', { member }]])
  })

  it('says which titles it shows, a page at a time, and nothing of the polls', async () => {
    answers({ [NEWS]: [[news(3), news(2)], [news(1)]], [POLLS]: [[past({ id: 9 })]] })
    await open()
    await press('Charger plus')
    await press('Sondages terminés')
    await press('Actualités')
    expect(apiPost.mock.calls).toEqual([
      ['/api/portal/news/seen', { member, news: [3, 2] }],
      ['/api/portal/news/seen', { member, news: [1] }],
    ])
  })

  it('takes a smiley while it is on show, and only counts them once over', async () => {
    answers({ [NEWS]: [[news(3), news(2, { live: false }), news(1, { reactions: null })]] })
    await open()
    await press('Test news 3')
    apiPut.mockResolvedValueOnce({ reactions: { counts: { like: 3 }, mine: 'like' } })
    await page.get('.nre button').trigger('click')
    await flushPromises()
    expect(apiPut).toHaveBeenCalledWith('/api/portal/news/3/reaction', { member, reaction: 'like' })
    expect(page.get('.nre button').attributes('aria-label')).toBe("J'aime : 3 réactions")

    await press('Test news 3')
    await press('Test news 2')
    expect(page.text()).toContain('Cette actualité est terminée.')
    expect(page.findAll('.nre-foot button')).toHaveLength(0)
    expect(page.get('.nre-foot .sr-only').text()).toBe("J'aime : 2 réactions")

    await press('Test news 1')
    expect(page.findAll('.nre-foot')).toHaveLength(1)
  })

  it('sends each item for whom it was read, whoever signed in meanwhile', async () => {
    answers({ [NEWS]: [[news(3)], [news(2)]] })
    await open()
    const [alice, bob] = [member, ++member]
    await press('Charger plus')
    await press('Test news 3')
    await press('Test news 2')
    expect(apiPost.mock.calls).toEqual([
      ['/api/portal/news/seen', { member: alice, news: [3] }],
      ['/api/portal/news/seen', { member: bob, news: [2] }],
      ['/api/portal/news/3/opened', { member: alice }],
      ['/api/portal/news/2/opened', { member: bob }],
    ])
  })

  it('reads on a page at a time, and again the one that failed', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    answers({ [NEWS]: [[news(3)], new Error('http_500'), [news(2)]] })
    await open()
    await press('Charger plus')
    expect(titles()).toEqual(['Test news 3'])
    await press('Réessayer')
    expect(titles()).toEqual(['Test news 3', 'Test news 2'])
    expect(apiGet.mock.calls.map(([url]) => url)).toEqual([
      `${NEWS}?limit=20`,
      `${NEWS}?limit=20&cursor=next%20page`,
      `${NEWS}?limit=20&cursor=next%20page`,
    ])
    expect(button('Charger plus')).toBeUndefined()
  })

  it('says it when there is none', async () => {
    answers({ [NEWS]: [[]], [POLLS]: [[]] })
    await open()
    expect(page.text()).toContain("Aucune actualité pour l'instant.")
    await press('Sondages terminés')
    expect(page.text()).toContain("Aucun résultat de sondage pour l'instant.")
  })
})

describe('the polls', () => {
  it('shows the numbers and nothing that unfolds, whatever the poll', async () => {
    answers({
      [NEWS]: [[news(1)]],
      [POLLS]: [
        [
          past({ id: 9, question: 'With another?', free_text: true, votes: [2, 0, 1], voters: 3 }),
          past({
            id: 8,
            question: 'Written?',
            options: [],
            free_text: true,
            votes: [4],
            voters: 4,
          }),
          past({ id: 7, question: 'Nameless?', anonymous: true, votes: [1, 1], voters: 2 }),
        ],
      ],
    })
    await open()
    await press('Sondages terminés')
    expect(button('Sondages terminés').attributes('aria-pressed')).toBe('true')
    expect(titles()).toEqual(['With another?', 'Written?', 'Nameless?'])

    for (const question of ['With another?', 'Written?', 'Nameless?']) await press(question)
    const bodies = page.findAll('.dd-more-body')
    expect(bodies[0].findAll('.ppl-row-votes').map(one => one.text())).toEqual([
      expect.stringContaining('2 votes'),
      expect.stringContaining('Aucun vote'),
      expect.stringContaining('1 vote'),
    ])
    expect(bodies[1].text()).toContain('4 réponses')
    expect(bodies[2].text()).toContain('anonyme')
    for (const body of bodies) expect(body.findAll('button')).toHaveLength(0)
    expect(apiGet).toHaveBeenCalledTimes(2)
  })

  it('keeps what was read from one side to the other', async () => {
    answers({ [NEWS]: [[news(1)]], [POLLS]: [[past()]] })
    await open()
    await press('Test news 1')
    await press('Sondages terminés')
    await press('Actualités')
    expect(page.find('.dd-more-body').exists()).toBe(true)
    expect(apiGet).toHaveBeenCalledTimes(2)
  })
})
