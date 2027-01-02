/** What somebody does all day in the new media manager: type a name, go in and out of folders, use the keyboard. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import {
  button,
  click,
  file,
  folder,
  line,
  listing,
  messages,
  names,
  openFileManager,
  press,
  tickedNames,
} from './fileManagerPage'

const AT = '/media/downloads'
const ROUTE = '/api/media/naming/propose'
const NONE = { files: [], titles: [], is_silent: false, is_partial: false }
const field = name => line(name).querySelector('.fm-new-input')
const focused = () => document.activeElement.querySelector('.fm-name')?.title

/** Letter by letter, each after what the field shows then: a text put there at once hides what typing does. */
async function type(name, text) {
  field(name).focus()
  for (const letter of text) {
    field(name).value += letter
    field(name).dispatchEvent(new Event('input'))
    await flushPromises()
  }
}

let page
const open = async (answers, query) => {
  page = await openFileManager({ [ROUTE]: NONE, ...answers }, query)
  await vi.advanceTimersByTimeAsync(300)
  await flushPromises()
}
beforeEach(() => {
  i18n.global.locale.value = 'en'
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
})
afterEach(() => {
  page?.close()
  vi.useRealTimers()
})

describe('new media manager — a name that is typed', () => {
  const FILES = {
    '/api/media/folder/downloads': listing([file(`${AT}/a.mkv`), file(`${AT}/b.mkv`)]),
  }

  it('keeps its spaces, and ticks its file', async () => {
    await open(FILES)
    await type('a.mkv', 'The Great Film (1958)')
    expect(field('a.mkv').value).toBe('The Great Film (1958)')
    expect(tickedNames()).toEqual(['a.mkv'])
    expect(button('Rename here (1)')).toBeDefined()
    // A space left at the end is no part of the name.
    await type('a.mkv', ' ')
    expect(line('a.mkv').querySelector('.fm-state').textContent).toContain('Chosen by you')
    await press('Escape')
    expect([field('a.mkv').value, tickedNames()]).toEqual(['', []])
  })

  it('leaves ticked what somebody had ticked', async () => {
    await open(FILES)
    await click(line('b.mkv').querySelector('.fm-box'))
    await type('b.mkv', 'X')
    await press('Escape')
    expect(tickedNames()).toEqual(['b.mkv'])
  })
})

describe('new media manager — from a folder to another', () => {
  const SIBLINGS = [
    { name: 'backdrops', season: null },
    { name: 'Season 1', season: 1 },
    { name: 'Season 2', season: 2 },
  ]
  const TREE = {
    '': listing(Array.from({ length: 12 }, (_, i) => folder(`/media/series/Show ${i}`))),
    'Show 7': listing(SIBLINGS.map(one => folder(`/media/series/Show 7/${one.name}`, one.season))),
    'Show 7/Season 1': listing([file('/media/series/Show 7/Season 1/a.mkv')], {
      siblings: SIBLINGS,
    }),
    'Show 7/backdrops': listing([], { siblings: SIBLINGS }),
  }
  const series = query => TREE[query.get('path')] ?? { error: 'directory_not_found' }
  const SERIES = { '/api/media/folder/series': series }

  it('comes back to the folder it was in', async () => {
    await open(SERIES, { place: 'series', path: 'Show 7/Season 1' })
    await press('Backspace', {}, document.body)
    expect(focused()).toBe('Season 1')
    await press('Backspace')
    expect(focused()).toBe('Show 7')
    await press('Enter')
    await page.go({ place: 'series' })
    expect(focused()).toBe('Show 7')
  })

  it('opens a folder by a double click, and does nothing to what is under the mouse then', async () => {
    await open(SERIES, { place: 'series' })
    await click(line('Show 7').querySelector('.fm-open'), { detail: 1 })
    expect(names()).toEqual(['backdrops', 'Season 1', 'Season 2'])
    await click(line('Season 1').querySelector('.fm-open'), { detail: 2 })
    line('Season 1').dispatchEvent(new MouseEvent('dblclick', { bubbles: true, detail: 2 }))
    await flushPromises()
    expect(page.router.currentRoute.value.query.path).toBe('Show 7')
    await click(line('Season 1').querySelector('.fm-open'), { detail: 1 })
    await click(line('a.mkv'), { detail: 2 })
    expect(tickedNames()).toEqual([])
    await click(line('a.mkv'), { detail: 1 })
    expect(tickedNames()).toEqual(['a.mkv'])
  })

  it('goes from a season to the next, whatever is beside them', async () => {
    await open(SERIES, { place: 'series', path: 'Show 7/Season 1' })
    const shown = [...document.querySelectorAll('.fm-season')].map(one => one.textContent.trim())
    expect(shown).toEqual(['1', '2'])
    expect(button('First').disabled).toBe(true)
    await page.go({ place: 'series', path: 'Show 7/backdrops' })
    expect(document.querySelector('.fm-rank').textContent).toContain('1')
  })

  it('goes up from a folder that is no longer there, and says it once', async () => {
    await open(SERIES, { place: 'series', path: 'Show 7/Season 9/Extras' })
    expect(names()).toEqual(['backdrops', 'Season 1', 'Season 2'])
    expect(page.router.currentRoute.value.query).toEqual({ place: 'series', path: 'Show 7' })
    expect(messages()).toEqual(['"Extras" is no longer there: here is the folder it was in.'])
    expect(document.querySelector('[role="alert"]')).toBeNull()
  })

  it('opens together the folders and the files that are ticked', async () => {
    const asked = []
    await open({
      '/api/media/folder/downloads': query => {
        asked.push(query.getAll('open'))
        return listing([folder(`${AT}/A`), folder(`${AT}/B`), file(`${AT}/c.mkv`)])
      },
    })
    await click(button('Tick all'))
    await click(button('Open together'))
    expect(asked.at(-1)).toEqual(['A', 'B', 'c.mkv'])
  })
})

describe('new media manager — the keyboard', () => {
  it('writes at once in a window that was opened to write', async () => {
    await open({
      '/api/media/folder/downloads': listing([folder(`${AT}/Show`), file(`${AT}/a.mkv`)], {
        here: AT,
      }),
    })
    const written = () => document.activeElement.classList[0]
    await click(button('New folder'))
    expect(written()).toBe('fm-folder-name')
    await press('Escape')
    line('Show').focus()
    await press('F2')
    expect(written()).toBe('fm-folder-name')
    expect(document.activeElement.selectionEnd).toBe('Show'.length)
    await press('Escape')
    await click(document.querySelector('.fm-title'))
    expect(written()).toBe('fm-tw-input')
    await press('Escape')
    await click(document.querySelector('.fm-model'))
    expect(written()).toBe('fm-mw-input')
  })

  it('ticks with Shift and the arrows, one line more or one line less', async () => {
    await open({
      '/api/media/folder/downloads': listing('abcd'.split('').map(one => file(`${AT}/${one}.mkv`))),
    })
    const filter = document.querySelector('.fm-filter input')
    filter.focus()
    await press('ArrowDown')
    expect(focused()).toBe('a.mkv')
    await press('ArrowDown', { shiftKey: true })
    await press('ArrowDown', { shiftKey: true })
    expect(tickedNames()).toEqual(['a.mkv', 'b.mkv', 'c.mkv'])
    await press('ArrowUp', { shiftKey: true })
    expect(tickedNames()).toEqual(['a.mkv', 'b.mkv'])
  })
})
