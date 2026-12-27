/**
 * Whatever narrowed the list, « To do first » and « All » stay a click away and lead back to
 * the whole; nothing empty is ever offered.
 */
import { describe, expect, it } from 'vitest'
import { nextTick, reactive, ref } from 'vue'
import { useChangelogBrowser } from '@/composables/useChangelogBrowser'

const stats = Array.from({ length: 3 }, (_, n) => `Statistiques — correction ${n}`)
const VERSION = {
  admin: {
    Action: ['Connexion — se reconnecter une fois', 'Aide — à relire'],
    Added: ['Statistiques — nouveau tableau', 'Suivi — nouvelle page'],
    Fixed: [...stats, 'Doublons — un sondage'],
  },
  portal: { Fixed: ['Accueil — un détail'] },
}
const browse = (version = VERSION, sides) => {
  const current = ref(version)
  return { current, browser: reactive(useChangelogBrowser(current, sides)) }
}
const texts = browser => browser.groups.flatMap(group => group.lines.map(line => line.text))

describe('useChangelogBrowser', () => {
  it('opens on what the admin has to do, all of it', () => {
    const { browser } = browse()
    expect(browser.topic).toBe('todo')
    expect(browser.todo).toHaveLength(2)
    expect([browser.all, browser.total]).toEqual([8, 9])
  })

  it('opens on everything when there is nothing to do', () => {
    const { browser } = browse(VERSION, ['portal'])
    expect(browser.topic).toBe('all')
    expect(browser.sideCounts).toEqual([])
    expect([browser.total, texts(browser)]).toEqual([1, ['Un détail']])
  })

  it('keeps one kind, in the topic picked, then leads back to the whole', () => {
    const { browser } = browse()
    browser.toggleKind('fixed')
    expect([browser.topic, browser.shownCount, browser.isNarrowed]).toEqual(['all', 4, true])

    browser.pickTopic('stats')
    expect([browser.kind, browser.shownCount]).toEqual(['fixed', 3])
    // What there is to do is still offered, and a click on it drops the filter.
    expect(browser.todo).toHaveLength(2)
    browser.pickTopic('todo')
    expect([browser.topic, browser.kind]).toEqual(['todo', null])

    browser.toggleKind('fixed')
    browser.find('sondage')
    browser.pickTopic('all')
    expect([browser.kind, browser.search, browser.shownCount]).toEqual([null, '', 8])
  })

  it('drops a kind clicked twice', () => {
    const { browser } = browse()
    browser.toggleKind('added')
    browser.toggleKind('added')
    expect([browser.kind, browser.isNarrowed, browser.shownCount]).toEqual([null, false, 8])
  })

  it('finds words in the page or the text, without their accents', () => {
    const { browser } = browse()
    browser.find('  RELIRE ')
    expect(texts(browser)).toEqual(['À relire'])
    browser.find('doublons')
    expect(texts(browser)).toEqual(['Un sondage'])
    browser.find('introuvable')
    expect([browser.groups, browser.shownCount]).toEqual([[], 0])
  })

  it('counts each topic under the filter, and gathers the small ones', () => {
    const { browser } = browse()
    expect(browser.topics).toEqual([
      { id: 'stats', count: 4 },
      { id: 'others', count: 4 },
    ])
    browser.toggleKind('added')
    expect(browser.topics.map(topic => topic.count)).toEqual([1, 1])
    browser.pickTopic('others')
    expect(texts(browser)).toEqual(['Nouvelle page'])
  })

  it('offers a side, or a kind, only when it holds something', () => {
    const { browser } = browse()
    expect(browser.sideCounts).toEqual([
      { id: 'admin', count: 8 },
      { id: 'portal', count: 1 },
    ])
    expect(browser.kindCounts.map(kind => kind.id)).toEqual(['added', 'fixed'])
    browser.pickSide('portal')
    expect([browser.topic, browser.kindCounts]).toEqual(['all', [{ id: 'fixed', count: 1 }]])
  })

  it('starts over with another version, on the side that has lines', async () => {
    const { current, browser } = browse()
    browser.toggleKind('fixed')
    browser.find('sondage')
    current.value = { admin: null, portal: { Added: ['Accueil — neuf'] } }
    await nextTick()
    expect([browser.side, browser.topic, browser.kind, browser.search]).toEqual([
      'portal',
      'all',
      null,
      '',
    ])
    expect([browser.sideCounts, texts(browser)]).toEqual([[], ['Neuf']])
  })
})
