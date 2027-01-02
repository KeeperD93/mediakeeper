/** The new names in the new media manager: proposed, typed, moved, left alone, and what is ticked. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import {
  button,
  click,
  file,
  held,
  line,
  listing,
  messages,
  names,
  NAMING,
  openFileManager,
  press,
  tickedNames,
} from './fileManagerPage'

const FOLDER = '/media/downloads'
const ROUTE = '/api/media/naming/propose'
const files = (...names) => names.map(name => file(`${FOLDER}/${name}`))
const TITLE = {
  is_series: true,
  searched: 'Show',
  others: [],
  is_sure: true,
  seasons: [],
  missing: [],
}
const SHOW = { id: 1, title: 'Show', year: '2005', poster: '' }
/** What tells where a title is put away, whoever chose it. */
const KNOWN = { original: 'その他', genre_ids: [16], language: 'ja' }

/** What the server proposes: for each file its name, then its state and why. */
const proposal = (lines, more = {}) => ({
  files: Object.entries(lines).map(([name, [proposed, state = 'sure', why = null]], i) => ({
    path: `${FOLDER}/${name}`,
    name: proposed,
    state,
    why,
    title: 0,
    season: 1,
    first: i + 1,
    last: i + 1,
  })),
  titles: [{ ...TITLE, found: SHOW }],
  is_silent: false,
  is_partial: false,
  ...more,
})
const ABC = {
  'a.mkv': ['Show - S01E01.mkv'],
  'b.mkv': ['Show - S01E02.mkv'],
  'c.mkv': ['Show - S01E03.mkv'],
}

const field = name => line(name).querySelector('.fm-new-input')
const newNames = () =>
  [...document.querySelectorAll('.fm-line')].map(one => one.querySelector('.fm-new-input').value)
const state = name => line(name).querySelector('.fm-state').textContent.trim()
async function write(name, text) {
  field(name).focus()
  field(name).value = text
  field(name).dispatchEvent(new Event('input'))
  await flushPromises()
}
/** The pause left for a word to be typed, then the answer. */
async function settle() {
  await vi.advanceTimersByTimeAsync(300)
  await flushPromises()
}

let page
let asked
async function open(answer, names = Object.keys(ABC), query) {
  asked = []
  page = await openFileManager(
    {
      '/api/media/folder/downloads': listing(files(...names)),
      '/api/media/folder/series': listing([]),
      [ROUTE]: (_, body) => {
        asked.push(body)
        return typeof answer === 'function' ? answer(body, asked.length) : answer
      },
    },
    query,
  )
  await settle()
}
const menuItem = label =>
  [...document.querySelectorAll('[role="menuitem"]')].find(one => one.textContent.includes(label))
async function choose(name, label) {
  await click(line(name).querySelector('.fm-line-more'))
  await click(menuItem(label))
}

beforeEach(() => {
  i18n.global.locale.value = 'en'
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
})
afterEach(() => {
  page?.close()
  vi.useRealTimers()
})

describe('new media manager — names', () => {
  it('shows the names proposed, and ticks only what is certain', async () => {
    await open(
      proposal({
        'sure.mkv': ['Show - S01E01.mkv'],
        'lacks.mkv': ['Show - S01E25.mkv', 'check', 'not_on_tmdb'],
        'order.mkv': ['Show - S01E03.mkv', 'check', 'by_order'],
        'which.mkv': ['Show - S01E04.mkv', 'check', 'title_unsure'],
        'taken.mkv': ['Show - S01E05.mkv', 'check', 'name_taken'],
        'Show - S01E06.mkv': ['Show - S01E06.mkv', 'done'],
        'none.mkv': [null, 'unknown', 'title_unknown'],
      }),
      [
        'sure.mkv',
        'lacks.mkv',
        'order.mkv',
        'which.mkv',
        'taken.mkv',
        'Show - S01E06.mkv',
        'none.mkv',
      ],
    )
    expect(tickedNames()).toEqual(['sure.mkv'])
    expect(state('order.mkv')).toBe('Number guessed')
    expect(state('Show - S01E06.mkv')).toBe('Already right')
    expect(field('none.mkv').value).toBe('')
  })

  it('does not tick again what somebody unticked', async () => {
    await open(proposal(ABC))
    await click(line('a.mkv').querySelector('.fm-box'))
    expect(tickedNames()).toEqual(['b.mkv', 'c.mkv'])
    await write('c.mkv', 'Other')
    const input = document.querySelector('[aria-label="this text"]')
    input.value = 'Show'
    input.dispatchEvent(new Event('input'))
    await settle()
    expect(asked.at(-1)).toMatchObject({ find: 'Show' })
    expect(tickedNames()).toEqual(['b.mkv', 'c.mkv'])
  })

  it('a name typed wins over the one proposed, until Escape gives that one back', async () => {
    await open(proposal(ABC))
    await write('b.mkv', 'Mine')
    expect([newNames()[1], state('b.mkv')]).toEqual(['Mine', 'Chosen by you'])
    await press('Escape')
    expect([newNames()[1], state('b.mkv')]).toEqual(['Show - S01E02', 'Recognized'])
  })

  it('tells two lines that would bear one name, and no more once one of them changes', async () => {
    await open(proposal(ABC))
    await write('b.mkv', 'show - s01e01')
    expect([state('a.mkv'), state('b.mkv')]).toEqual(['Same name twice', 'Same name twice'])
    await write('b.mkv', 'Show - S01E02')
    expect([state('a.mkv'), state('b.mkv')]).toEqual(['Recognized', 'Recognized'])
  })

  it('a file left alone has no new name, and can be given one again', async () => {
    await open(proposal(ABC))
    await choose('a.mkv', 'Keep its current name')
    expect([newNames()[0], state('a.mkv')]).toEqual(['', 'Left alone'])
    await choose('a.mkv', 'Propose a name for it')
    expect(newNames()[0]).toBe('Show - S01E01')
  })

  it('a name dragged to another line moves those in between, and each keeps its extension', async () => {
    await open(proposal({ 'a.avi': ABC['a.mkv'], 'b.mkv': ABC['b.mkv'], 'c.mkv': ABC['c.mkv'] }), [
      'a.avi',
      'b.mkv',
      'c.mkv',
    ])
    const drag = (target, type) => {
      const event = new Event(type, { bubbles: true, cancelable: true })
      event.dataTransfer = { setData() {} }
      target.dispatchEvent(event)
    }
    drag(line('c.mkv').querySelector('.fm-grip'), 'dragstart')
    drag(line('a.avi'), 'dragover')
    drag(line('a.avi'), 'drop')
    await flushPromises()
    expect(newNames()).toEqual(['Show - S01E03', 'Show - S01E01', 'Show - S01E02'])
    expect(line('a.avi').querySelector('.fm-new-extension').textContent).toBe('.avi')
    expect(state('a.avi')).toBe('Name moved')
  })

  it('what is decided for a line is asked to the server', async () => {
    await open(proposal(ABC))
    await choose('b.mkv', 'Two episodes in this file')
    await choose('b.mkv', 'Skip a number before this one')
    await settle()
    expect(asked.at(-1).files).toEqual([
      { path: `${FOLDER}/a.mkv` },
      { path: `${FOLDER}/b.mkv`, holds_two: true, skips_one: true },
      { path: `${FOLDER}/c.mkv` },
    ])
  })

  it('a title is chosen for all, or for the ticked lines only', async () => {
    await open(
      proposal(ABC, {
        titles: [{ ...TITLE, found: SHOW, others: [{ ...SHOW, ...KNOWN, id: 2, title: 'Other' }] }],
      }),
    )
    await click(line('a.mkv').querySelector('.fm-box')) // b and c stay ticked
    await choose('b.mkv', 'Give another title')
    await click(document.querySelector('.fm-tw-one'))
    await settle()
    const other = { id: 2, is_series: true, title: 'Other', year: 2005, ...KNOWN }
    expect(asked.at(-1).files.map(one => one.title)).toEqual([undefined, other, other])

    await click(document.querySelector('.fm-title'))
    await click(document.querySelector('.fm-tw-one'))
    await settle()
    expect(asked.at(-1).title).toEqual(other)
  })

  it('copies a new name, and says so', async () => {
    const writeText = vi.fn()
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } })
    await open(proposal(ABC))
    await choose('a.mkv', 'Copy the new name')
    await flushPromises()
    expect(writeText).toHaveBeenCalledWith('Show - S01E01.mkv')
    expect(messages()).toEqual(['Copied!'])
  })

  it('asks before naming a very long list', async () => {
    await open(
      proposal({}),
      Array.from({ length: 301 }, (_, i) => `${i}.mkv`),
    )
    expect(asked).toEqual([])
    await click(button('Propose names'))
    await settle()
    expect(asked[0].files).toHaveLength(301)
  })

  it('goes on asking while the server has not finished', async () => {
    await open((_, call) => proposal(ABC, { is_partial: call < 3 }))
    // Once without the settings, which were not read yet, at most.
    expect(asked.length).toBeGreaterThanOrEqual(3)
    const calls = asked.length
    await settle()
    expect(asked).toHaveLength(calls)
  })

  it('counts the names to change among those that were looked for', async () => {
    const [waits, letGo] = held(proposal(ABC))
    const some = { ...ABC, 'a.mkv': ['a.mkv', 'done'], 'c.mkv': [null, 'waiting'] }
    let isAnswered = false
    await open(() => {
      if (isAnswered) return waits()
      isAnswered = true
      return proposal(some, { is_partial: true })
    })
    expect(document.querySelector('.fm-to-change').textContent).toContain('(1)')
    await letGo()
  })

  it('goes on for as long as its size may ask for, then gives up', async () => {
    const waits = [null, 'waiting']
    // Seasons and episodes are asked for first: several calls may bring no name.
    await open((_, call) =>
      proposal(call < 8 ? { ...ABC, 'b.mkv': waits, 'c.mkv': waits } : ABC, {
        is_partial: call < 8,
      }),
    )
    await settle()
    expect(newNames()).toEqual(['Show - S01E01', 'Show - S01E02', 'Show - S01E03'])
    page.close()
    await open(proposal({ ...ABC, 'c.mkv': waits }, { is_partial: true }))
    await settle()
    const calls = asked.length
    expect(calls).toBeLessThan(20)
    await settle()
    expect(asked).toHaveLength(calls)
    expect(state('c.mkv')).toBe('Unknown')
  })

  it('shows only the names that are to change, once asked to', async () => {
    const done = ['a.mkv', 'done'] // as it is already
    await open(proposal({ ...ABC, 'a.mkv': done }))
    await click(button('Only those to change (2)'))
    expect(names()).toEqual(['b.mkv', 'c.mkv'])
    // One that is renamed leaves the list, as one that is left alone.
    await choose('b.mkv', 'Keep its current name')
    expect(names()).toEqual(['c.mkv'])
    await click(button('Only those to change (1)'))
    expect(names()).toEqual(['a.mkv', 'b.mkv', 'c.mkv'])
    // Shorter all at once, the list still has a line the Tab key stops at.
    line('c.mkv').focus()
    await press('End', {}, line('c.mkv'))
    await click(button('Only those to change (1)'))
    expect(line('c.mkv').tabIndex).toBe(0)
  })

  it('leaves in the list the line that is being typed, were its name the present one for a while', async () => {
    await open(proposal({ ...ABC, 'a.mkv': ['a.mkv', 'done'] }))
    await click(button('Only those to change (2)'))
    const input = field('b.mkv')
    input.focus()
    for (const typed of ['b', 'b 2']) {
      input.value = typed
      input.dispatchEvent(new Event('input'))
      await flushPromises()
      expect(names()).toEqual(['b.mkv', 'c.mkv'])
      expect(document.activeElement).toBe(input)
    }
  })

  it('an answer for the folder just left is not shown in this one', async () => {
    const [slow, release] = held(proposal(ABC))
    await open(slow)
    await page.go({ place: 'series' })
    await release()
    await page.go({ place: 'downloads' })
    expect(newNames()).toEqual(['', '', ''])
  })

  it('keeps the last names when the server fails, and says so', async () => {
    let answer = proposal(ABC)
    await open(() => answer)
    answer = new Error('down')
    await choose('b.mkv', 'Two episodes in this file')
    await settle()
    expect(newNames()[0]).toBe('Show - S01E01')
    expect(document.querySelector('.fm-names-note').textContent).toContain('could not be updated')
  })
})

describe('new media manager — models', () => {
  const openModels = async () => {
    await open(proposal(ABC))
    await click(document.querySelector('.fm-model'))
  }
  const inputs = () => document.querySelectorAll('.fm-mw-input')
  const save = () => {
    document.querySelector('.fm-mw').dispatchEvent(new Event('submit', { cancelable: true }))
    return flushPromises()
  }

  it('are written in the words of the page, and kept in those of the server', async () => {
    i18n.global.locale.value = 'fr'
    await openModels()
    expect(inputs()[0].value).toBe('{titre} - S{saison}E{épisode} - {nom}')
    inputs()[0].value = '{Titre} {épisode} {inconnu}'
    inputs()[0].dispatchEvent(new Event('input'))
    await save()
    const [method, route, body] = page.sent.find(([, address]) => address === '/api/media/naming')
    expect([method, route]).toEqual(['PUT', '/api/media/naming'])
    expect(body.settings.series).toBe('{title} {episode} {inconnu}')
    expect(body.replaces).toEqual(NAMING)
  })

  it('a replacement left empty is not kept', async () => {
    await openModels()
    await click(button('Add a replacement'))
    await click(button('Add a replacement'))
    const [first] = document.querySelectorAll('.fm-rule-text')
    first.value = 'HDLight'
    first.dispatchEvent(new Event('input'))
    await save()
    const [, , body] = page.sent.find(([, address]) => address === '/api/media/naming')
    expect(body.settings.rules).toEqual([
      { find: 'HDLight', replace: '', is_expression: false, is_on: true },
    ])
  })

  it('say why they are refused, and stay open', async () => {
    await openModels()
    const { fetch } = globalThis
    vi.stubGlobal('fetch', (address, options) =>
      options?.method === 'PUT'
        ? new Response('{"detail":"naming_rule_not_safe"}', { status: 400 })
        : fetch(address, options),
    )
    await save()
    expect(messages()).toEqual([i18n.global.t('mediaManager.errors.naming_rule_not_safe')])
    expect(document.querySelector('.fm-mw')).not.toBeNull()
  })
})
