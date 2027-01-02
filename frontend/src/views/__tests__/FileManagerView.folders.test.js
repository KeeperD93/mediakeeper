/** Going through the folders in the new media manager: late answers, refusals, and what stays ticked. */
import { afterEach, beforeEach, describe, expect, it } from 'vitest'
import i18n from '@/i18n'
import {
  button,
  click,
  file,
  folder,
  held,
  line,
  lines,
  listing,
  messages,
  names,
  openFileManager,
  press,
  tickedNames,
} from './fileManagerPage'

const SHOW = [folder('/media/series/Show/Season 1', 1), folder('/media/series/Show/Season 2', 2)]
const SIBLINGS = [
  { name: 'Season 1', season: 1 },
  { name: 'Season 2', season: 2 },
]
const SEASONS = {
  Show: listing(SHOW),
  'Show/Season 1': listing([file('/media/series/Show/Season 1/a.mkv')], { siblings: SIBLINGS }),
  'Show/Season 2': listing([file('/media/series/Show/Season 2/b.mkv')], { siblings: SIBLINGS }),
}
const series = query => SEASONS[query.get('path')] ?? { error: 'directory_not_found' }

let page
beforeEach(() => (i18n.global.locale.value = 'en'))
afterEach(() => page?.close())

describe('new media manager — folders', () => {
  it('opens the place of the address, or the first one', async () => {
    page = await openFileManager({
      '/api/media/folder/downloads': listing([file('/media/downloads/x.mkv')]),
      '/api/media/folder/series': series,
    })
    expect(names()).toEqual(['x.mkv'])
    await page.go({ place: 'series', path: 'Show' })
    expect(names()).toEqual(['Season 1', 'Season 2'])
    // A place taken out of the list since: its folders are not looked for in another one.
    await page.go({ place: 'gone', path: 'Show/Season 1' })
    expect(names()).toEqual(['x.mkv'])
  })

  it('shows the last folder asked for, whichever answers first', async () => {
    const [slow, release] = held(SEASONS['Show/Season 1'])
    page = await openFileManager(
      {
        '/api/media/folder/series': query =>
          query.get('path').endsWith('1') ? slow() : series(query),
      },
      { place: 'series', path: 'Show/Season 1' },
    )
    await page.go({ place: 'series', path: 'Show/Season 2' })
    await release()
    expect(names()).toEqual(['b.mkv'])
  })

  it('goes to the folder beside this one and climbs back', async () => {
    page = await openFileManager(
      { '/api/media/folder/series': series },
      { place: 'series', path: 'Show/Season 1' },
    )
    await press('ArrowRight', { altKey: true })
    expect(names()).toEqual(['b.mkv'])
    await press('ArrowRight', { altKey: true })
    expect(names()).toEqual(['b.mkv'])
    await press('Backspace')
    expect(names()).toEqual(['Season 1', 'Season 2'])
    expect(page.router.currentRoute.value.query).toEqual({ place: 'series', path: 'Show' })
  })

  it('a key pressed in a field is not for the folders', async () => {
    page = await openFileManager(
      { '/api/media/folder/series': series },
      { place: 'series', path: 'Show/Season 1' },
    )
    const input = document.querySelector('.fm-filter input')
    input.focus()
    await press('Backspace')
    await press('ArrowRight', { altKey: true })
    expect(names()).toEqual(['a.mkv'])
  })

  it('says why a folder cannot be read, and tries again when asked', async () => {
    let answer = { error: 'permission_denied' }
    page = await openFileManager({ '/api/media/folder/downloads': () => answer })
    expect(document.querySelector('[role="alert"]').textContent).toContain(
      i18n.global.t('common.apiError.permission_denied'),
    )
    answer = listing([file('/media/downloads/x.mkv')])
    await click(button('Try again'))
    expect(document.querySelector('[role="alert"]')).toBeNull()
    expect(names()).toEqual(['x.mkv'])
  })

  it('shows the other places when one of them cannot be read', async () => {
    page = await openFileManager(
      {
        '/api/media/folder/downloads': listing([file('/media/downloads/x.mkv')]),
        '/api/media/folder/series': new Error('down'),
      },
      { all: '1' },
    )
    expect(names()).toEqual(['x.mkv'])
    expect(document.querySelector('[role="alert"]').textContent).toContain('Series')
  })

  it('opens a folder from the list of every place in its own place', async () => {
    page = await openFileManager(
      {
        '/api/media/folder/downloads': listing([]),
        '/api/media/folder/series': query =>
          query.get('path') ? series(query) : listing([folder('/media/series/Show')]),
      },
      { all: '1' },
    )
    await click(line('Show').querySelector('.fm-open'))
    expect(page.router.currentRoute.value.query).toEqual({ place: 'series', path: 'Show' })
  })

  it('keeps ticked what is still there when the folder is read again, and nothing elsewhere', async () => {
    let items = ['a', 'b', 'c'].map(one => file(`/media/downloads/${one}.mkv`))
    page = await openFileManager({
      '/api/media/folder/downloads': () => listing(items),
      '/api/media/folder/series': query => series(query),
    })
    await click(line('a.mkv'))
    await click(line('b.mkv'), { ctrlKey: true })
    items = items.slice(1)
    await click(button('Read the folder again'))
    expect(tickedNames()).toEqual(['b.mkv'])
    await page.go({ place: 'series', path: 'Show' })
    await page.go({ place: 'downloads' })
    expect(tickedNames()).toEqual([])
  })

  it('ticks only what is in sight: a filter hides the rest', async () => {
    page = await openFileManager({
      '/api/media/folder/downloads': listing(
        ['Été', 'Hiver'].map(one => file(`/media/downloads/${one}.mkv`)),
      ),
    })
    const input = document.querySelector('.fm-filter input')
    input.value = 'ete'
    input.dispatchEvent(new Event('input'))
    await click(button('Tick all'))
    expect(names()).toEqual(['Été.mkv'])
    input.value = ''
    input.dispatchEvent(new Event('input'))
    await click(document.body)
    expect(tickedNames()).toEqual(['Été.mkv'])
  })

  it('draws a part of a long list, and the rest when the keyboard goes there', async () => {
    page = await openFileManager({
      '/api/media/folder/downloads': listing(
        Array.from({ length: 500 }, (_, i) => file(`/media/downloads/${i}.mkv`)),
      ),
    })
    expect(lines().length).toBe(150)
    lines()[0].focus()
    await press('End')
    expect(lines().length).toBe(500)
    expect(document.activeElement).toBe(lines().at(-1))
  })
})

describe('new media manager — places', () => {
  const PLACE_TABS = () =>
    [...document.querySelectorAll('.fm-tab')].map(one => one.textContent.trim())

  it('puts the tabs back when the server refuses their order', async () => {
    page = await openFileManager({
      '/api/media/folder/downloads': listing([]),
      '/api/media/categories/order': { error: 'category_set_mismatch' },
    })
    const first = document.querySelector('.fm-tab')
    first.focus()
    await press('ArrowRight', { altKey: true }, first)
    expect(page.sent).toEqual([
      ['PUT', '/api/media/categories/order', { keys: ['series', 'downloads'] }],
    ])
    expect(PLACE_TABS().slice(0, 2)).toEqual(['Downloads', 'Series'])
    expect(messages()).toHaveLength(1)
  })

  it('keeps its folder open when its tab changes rank', async () => {
    page = await openFileManager({
      '/api/media/folder/downloads': listing([file('/media/downloads/x.mkv')]),
      '/api/media/folder/series': series,
      '/api/media/categories/order': (_, { keys }) => ({
        categories: keys.map(key => ({ key, label: key })),
      }),
    })
    await press('ArrowRight', { altKey: true }, document.querySelector('.fm-tab'))
    expect(PLACE_TABS().slice(0, 2)).toEqual(['series', 'downloads'])
    expect(names()).toEqual(['x.mkv'])
  })

  it('adds a folder of the server under the name it has, or another one', async () => {
    page = await openFileManager({
      '/api/media/folder/downloads': listing([]),
      '/api/media/browse-dirs': query => ({
        dirs: query.get('path') === '/' ? [{ name: 'films', path: '/data/films' }] : [],
      }),
      'POST /api/media/categories': { error: 'category_already_exists: films' },
    })
    await click(button('Place'))
    const add = () => document.querySelector('.fm-window-actions .mk-btn--primary')
    expect(add().disabled).toBe(true)
    await click(button('films'))
    expect(document.querySelector('.fm-add-name').value).toBe('films')
    await click(button('Go up one folder'))
    expect(add().disabled).toBe(true)
    await click(button('films'))
    await press('Enter', {}, document.querySelector('.fm-add-name'))
    document.querySelector('.fm-add').dispatchEvent(new Event('submit', { cancelable: true }))
    await click(document.body)
    expect(page.sent).toEqual([
      ['POST', '/api/media/categories', { label: 'films', path: '/data/films' }],
    ])
    // Refused: the window stays, with what was chosen.
    expect(messages()).toHaveLength(1)
    expect(document.querySelector('.fm-window')).not.toBeNull()
    await press('Escape', {}, document.querySelector('.fm-add-name'))
    expect(document.querySelector('.fm-window')).toBeNull()
  })

  it('takes a place out of the list only once agreed', async () => {
    page = await openFileManager({
      '/api/media/folder/downloads': listing([]),
      '/api/media/folder/series': listing([]),
      'DELETE /api/media/categories/downloads': {
        ok: true,
        categories: [{ key: 'series', label: 'Series' }],
      },
      '/api/duplicates/trash': { items: [{ media_folder: '/media/downloads' }], silent: [] },
    })
    const open = async () => {
      document
        .querySelector('.fm-tab')
        .dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true }))
      await click(document.body)
      await click([...document.querySelectorAll('[role="menuitem"]')].at(-1))
    }
    await open()
    // Nothing will show its trash, nor empty it, afterwards.
    expect(document.querySelector('.mk-confirm-detail').textContent).toContain(
      'still holds 1 deleted file',
    )
    await click(button('Cancel'))
    expect(page.sent).toEqual([])
    await open()
    await click(button('Remove from the list'))
    expect(page.sent).toEqual([['DELETE', '/api/media/categories/downloads', undefined]])
    expect(document.querySelector('.fm-here').textContent).toBe('Series')
  })

  it.each([
    [{ success: true }, 'Emby is looking at the library again.'],
    [{ error: 'no_active_media_source' }, 'Emby could not be told: check its connection'],
  ])('has the media server look at the library again', async (answer, said) => {
    page = await openFileManager({
      '/api/media/folder/downloads': listing([]),
      'POST /api/emby/refresh': answer,
    })
    document
      .querySelector('.fm-tab')
      .dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true }))
    await click(document.body)
    await click(document.querySelector('[role="menuitem"]'))
    expect(page.sent).toEqual([['POST', '/api/emby/refresh', undefined]])
    expect(messages().at(-1)).toContain(said)
  })

  it('without any place, says what to do first', async () => {
    page = await openFileManager({ '/api/media/categories': [] })
    expect(document.body.textContent).toContain(i18n.global.t('fileManager.list.noPlaceHint'))
  })
})
