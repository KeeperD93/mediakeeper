/**
 * The numbers of a news item in its administration: what each row counts, the names that
 * unfold under it, and the smileys cut or kept in the form and its preview.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import { mountInFrench } from '@/__tests__/pollFixtures'

const apiGet = vi.fn()
const previewNews = vi.fn()
vi.mock('@/composables/useApi', async importOriginal => ({
  ...(await importOriginal()),
  useApi: () => ({ apiGet }),
}))
vi.mock('@/composables/portal/usePortalNews', () => ({ usePortalNews: () => ({ previewNews }) }))
vi.mock('@/composables/useAuth', () => ({ useAuth: () => ({ user: { value: null } }) }))

import AdminNewsForm from '../AdminNewsForm.vue'
import NewsRow from '../NewsRow.vue'

const DAY = 86_400_000
const inDays = days => new Date(Date.now() + days * DAY).toISOString()
const NOTHING = { seen: 0, opened: 0, opens: 0, reactions: {} }
const item = (changes = {}) => ({
  id: 7,
  title: 'Test news',
  content: '<p>First.</p><p>Second.</p>',
  type: 'announcement',
  pinned: false,
  reactions_enabled: true,
  counted_from_start: true,
  start_at: null,
  end_at: null,
  created_at: '2026-12-01T10:00:00Z',
  stats: { seen: 12, opened: 7, opens: 9, reactions: { love: 1, like: 3 } },
  ...changes,
})
const member = (name, changes = {}) => ({
  name,
  username: name?.toLowerCase() ?? null,
  seen_at: '2026-12-01T12:00:00Z',
  opens: 0,
  first_opened_at: null,
  last_opened_at: null,
  reaction: null,
  reacted_at: null,
  ...changes,
})

let wrapper
const row = changes => (wrapper = mountInFrench(NewsRow, { props: { item: item(changes) } }))
/** What the line says, one thing after the other. Null without a line. */
const numbers = () =>
  wrapper
    .findAll('.pt-news-numbers')
    .map(line => [...line.element.children].map(one => one.textContent.trim()))[0] ?? null
const button = text => wrapper.findAll('button').find(one => one.text().startsWith(text))
const press = async text => {
  await button(text).trigger('click')
  await flushPromises()
}

beforeEach(() => vi.clearAllMocks())
afterEach(() => wrapper?.unmount())

describe('NewsRow.vue — the numbers', () => {
  it('counts the members, every opening and each smiley', () => {
    row()
    expect(numbers()).toEqual([
      'Vue par 12 membres',
      'Ouverte 9 fois par 7 membres',
      "👍J'aime 3❤️J'adore 1",
      'Voir qui',
    ])
    expect(wrapper.get('.pt-news-smileys').attributes('aria-label')).toBe('4 réactions')
  })

  it.each([
    ['nobody saw it yet', { stats: NOTHING }, ['Pas encore vue', 'Jamais ouverte']],
    [
      'a short text, with nothing to open',
      { content: '<p>Short.</p>', stats: { ...NOTHING, seen: 1 } },
      ['Vue par 1 membre', 'Voir qui'],
    ],
    [
      'the reactions are cut',
      { content: '<p>Short.</p>', reactions_enabled: false, stats: { ...NOTHING, seen: 2 } },
      ['Vue par 2 membres', 'Réactions coupées', 'Voir qui'],
    ],
    [
      'the reactions are cut, with some already there',
      { content: '<p>Short.</p>', reactions_enabled: false },
      ['Vue par 12 membres', 'Ouverte 9 fois par 7 membres', "👍J'aime 3❤️J'adore 1", 'Réactions coupées', 'Voir qui'], // prettier-ignore
    ],
    [
      'it was out before the numbers, and nothing was counted since',
      { counted_from_start: false, stats: NOTHING },
      ['Aucune vue comptée', 'Aucune ouverture comptée'],
    ],
    [
      'it was out before the numbers, and only its readers are known',
      { counted_from_start: false, stats: { ...NOTHING, seen: 10 } },
      ['Vue par 10 membres', 'Aucune ouverture comptée', 'Voir qui'],
    ],
    ['it is still to come', { start_at: inDays(2), stats: NOTHING }, null],
    [
      'it was put off once seen',
      { content: '<p>Short.</p>', start_at: inDays(2), stats: { ...NOTHING, seen: 2 } },
      ['Vue par 2 membres', 'Voir qui'],
    ],
  ])('says what there is when %s', (_, changes, said) => {
    row(changes)
    expect(numbers()).toEqual(said)
  })

  it.each([
    [{ start_at: inDays(2) }, 'Planifiée'],
    [{ start_at: inDays(-3), end_at: inDays(-1) }, 'Expirée'],
    [{ start_at: inDays(-3), end_at: inDays(1) }, null],
  ])('wears where it stands: %o', (changes, badge) => {
    row(changes)
    const shown = wrapper.findAll('.pt-news-schedule').map(one => one.text())
    expect(shown).toEqual(badge ? [badge] : [])
  })
})

describe('NewsAudience.vue — the names', () => {
  const answer = (items, changes = {}) => ({
    total: items.length,
    items,
    stats: item().stats,
    ...changes,
  })
  const names = () => wrapper.findAll('.nau-name').map(one => one.text())

  it('names who saw it, then who opened it or reacted, with their dates', async () => {
    apiGet.mockResolvedValueOnce(answer([member('Alice'), member(null)]))
    row()
    await press('Voir qui')
    expect(apiGet).toHaveBeenLastCalledWith('/api/portal/news/7/audience?show=seen&page=1')
    expect(names()).toEqual(['Alice', 'Compte supprimé'])
    expect(wrapper.findAll('.nau-username').map(one => one.text())).toEqual(['@alice'])
    expect(button('Vue (12)').attributes('aria-pressed')).toBe('true')

    apiGet.mockResolvedValueOnce(
      answer([
        member('Bob', {
          opens: 3,
          first_opened_at: '2026-12-01T12:00:00Z',
          last_opened_at: '2026-12-04T12:00:00Z',
          reaction: 'love',
          reacted_at: '2026-12-02T12:00:00Z',
        }),
        member('Carol', {
          opens: 1,
          first_opened_at: '2026-12-01T12:00:00Z',
          last_opened_at: '2026-12-01T12:00:00Z',
        }),
      ]),
    )
    await press('Ouverte (7)')
    expect(apiGet).toHaveBeenLastCalledWith('/api/portal/news/7/audience?show=opened&page=1')
    const said = wrapper.findAll('.nau-did').map(one => one.text().replace(/\s+/g, ' '))
    expect(said[0]).toMatch(
      /Ouverte 3 fois, du 1 déc\. 2026.* au 4 déc\. 2026.*J'adore, le 2 déc\. 2026/,
    )
    expect(said[1]).toMatch(/Ouverte une fois, le 1 déc\. 2026/)

    apiGet.mockResolvedValueOnce(answer([]))
    await press('Réactions (4)')
    expect(wrapper.text()).toContain("Personne n'a réagi.")
  })

  const BEFORE = "Parue avant la mise à jour qui compte les vues et les ouvertures : celles d'avant ne sont pas toutes connues." // prettier-ignore
  it.each([
    [false, 'Aucune ouverture comptée', true],
    [true, "Personne ne l'a ouverte.", false],
  ])('says whether all of it was counted (%s)', async (counted, none, saysWhy) => {
    apiGet.mockResolvedValueOnce(answer([member('Alice')])).mockResolvedValueOnce(answer([]))
    row({ counted_from_start: counted, stats: { ...NOTHING, seen: 1 } })
    await press('Voir qui')
    expect(wrapper.text().includes(BEFORE)).toBe(saysWhy)
    await press('Ouverte')
    expect(wrapper.text()).toContain(none)
  })

  it('gives the row the numbers of now', async () => {
    const stats = { ...item().stats, seen: 13 }
    apiGet.mockResolvedValueOnce(answer([member('Alice')], { stats }))
    row()
    await press('Voir qui')
    expect(wrapper.emitted('counted')).toEqual([[stats]])
  })

  it('reads on a page at a time, and again the one that failed', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    apiGet.mockResolvedValueOnce(answer([member('Alice')], { total: 51 }))
    row()
    await press('Voir qui')
    apiGet.mockRejectedValueOnce(new Error('http_500'))
    await press('Charger plus')
    expect(names()).toEqual(['Alice'])
    expect(wrapper.get('[role="alert"]').text()).toContain('Réessayer')

    apiGet.mockResolvedValueOnce(answer([member('Bob')], { total: 51 }))
    await press('Réessayer')
    expect(apiGet).toHaveBeenLastCalledWith('/api/portal/news/7/audience?show=seen&page=2')
    expect(names()).toEqual(['Alice', 'Bob'])
    expect(button('Charger plus')).toBeUndefined()
  })

  it('offers nothing more of the list it just left', async () => {
    apiGet.mockResolvedValueOnce(answer([member('Alice')], { total: 51 }))
    row()
    await press('Voir qui')
    expect(button('Charger plus')).toBeDefined()
    let read
    apiGet.mockImplementationOnce(() => new Promise(resolve => (read = resolve)))
    await press('Ouverte')
    expect(button('Charger plus')).toBeUndefined()
    read(answer([member('Bob')], { total: 51 }))
    await flushPromises()
    expect(button('Charger plus')).toBeDefined()
  })

  it('shows the list asked last, whichever answers last', async () => {
    let late
    apiGet.mockImplementationOnce(() => new Promise(resolve => (late = resolve)))
    row()
    await press('Voir qui')
    apiGet.mockResolvedValueOnce(answer([member('Bob')]))
    await press('Ouverte')
    late(answer([member('Alice')]))
    await flushPromises()
    expect(names()).toEqual(['Bob'])
  })
})

describe('AdminNewsForm.vue — the reactions', () => {
  const open = changes => {
    wrapper = mountInFrench(AdminNewsForm, {
      props: { initial: changes && item(changes), editingId: changes ? 7 : null },
    })
  }
  const toggle = () => wrapper.get('[aria-label="Les membres peuvent réagir avec un smiley"]')

  beforeEach(() => {
    vi.stubGlobal('ResizeObserver', class { observe() {} disconnect() {} }) // prettier-ignore
    previewNews.mockResolvedValue({ content: '<p>Filtered</p>' })
  })
  afterEach(() => vi.unstubAllGlobals())

  it.each([
    ['a new item', undefined, true],
    ['an item that takes them', { reactions_enabled: true }, true],
    ['an item where they are cut', { reactions_enabled: false }, false],
  ])('starts as it should for %s, and sends what is chosen', async (_, changes, on) => {
    open(changes)
    await wrapper.get('input').setValue('Test news')
    expect(toggle().attributes('aria-checked')).toBe(String(on))
    await toggle().trigger('click')
    await press('Enregistrer')
    expect(wrapper.emitted('submit')[0][0].reactions_enabled).toBe(!on)
  })

  it('says that a news item over is still read, and what takes it away', () => {
    open({})
    const hint = wrapper.get('[id$="-end-hint"]')
    expect(wrapper.get(`[aria-describedby="${hint.element.id}"]`).element.id).toMatch(/-end$/)
    expect(hint.text()).toBe(
      'Une actualité terminée reste lisible dans « Actualités et sondages ». Pour que les membres ne la voient plus du tout, supprimez-la.',
    )
  })

  it('previews the smileys, which answer and send nothing', async () => {
    open({})
    await press('Aperçu')
    const bars = () => wrapper.findAll('.nre')
    expect(bars()).toHaveLength(2)
    await wrapper.get('[aria-label="Plus de réactions"]').trigger('click')
    await wrapper.get('[aria-label="J\'adore : aucune réaction"]').trigger('click')
    for (const bar of bars()) {
      expect(bar.get('[aria-pressed="true"]').attributes('aria-label')).toBe("J'adore : 1 réaction")
    }
    await bars()[1].get('[aria-pressed="true"]').trigger('click')
    expect(wrapper.findAll('.nre [aria-pressed="true"]')).toHaveLength(0)
    expect(apiGet).not.toHaveBeenCalled()

    await press('Retour')
    await toggle().trigger('click')
    await press('Aperçu')
    expect(bars()).toHaveLength(0)
  })
})
