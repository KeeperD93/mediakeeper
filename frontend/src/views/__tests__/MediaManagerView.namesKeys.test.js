/**
 * In the "New names" column the keyboard works on the names: the files on the
 * left, which the application ticks by itself, stay out of reach.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import {
  click,
  enter,
  file,
  fire,
  folder,
  messages,
  mountMediaManager,
  row,
  tick,
} from './mediaManagerPage'

const EPISODES = [1, 2, 3].map(n => file(`S01E0${n}.mkv`, '/media/dl/Test Show'))

let page

// Three names generated from a folder's episodes, then all of them lassoed.
beforeEach(async () => {
  page = await mountMediaManager({
    'files/dl': [folder('Test Show', '/media/dl')],
    'files/dl?subpath=Test Show': EPISODES,
    'tmdb/tv/1/season/1?language=fr-FR': [1, 2, 3].map(number => ({ number, name: 'Pilot' })),
  })
  state.searchType.value = 'tv'
  await enter('Test Show')
  state.selectedTmdb.value = { id: 1, title: 'Test Show', type: 'tv', year: '2020' }
  state.currentSeason.value = 1
  await flushPromises()
  await click('.mm-center-actions .mm-btn-full')
  const names = document.querySelector('.mm-file-list:has(.mm-new-row)')
  for (const type of ['mousedown', 'mousemove', 'mouseup']) await fire(names, type)
})
afterEach(() => page.unmount())

const highlighted = () => document.querySelectorAll('.mm-new-row.selected').length
const nameRows = () => [...document.querySelectorAll('.mm-new-row')]
const cross = nameRow => nameRow.querySelector('.mm-del-btn:not(.mm-copy-btn)')
// As a browser does: the button takes the focus, then the click.
async function press(button) {
  button.focus()
  await click(button)
}

describe('MediaManagerView — keys in the "New names" column', () => {
  it('starts with every episode ticked and every name highlighted', () => {
    expect(state.checked.value.size).toBe(3)
    expect(highlighted()).toBe(3)
  })

  it.each(['Delete', 'Backspace'])('%s removes the names, and asks nothing else', async key => {
    await page.press(key)

    expect(state.newNames.value).toEqual([])
    expect(page.question()).toBeNull()
    expect(page.asked).toEqual([])
    expect(state.checked.value.size).toBe(3)
    expect(state.subPath.value).toBe('Test Show')
  })

  it('Escape only lets go of the names', async () => {
    await page.press('Escape')

    expect(highlighted()).toBe(0)
    expect(state.newNames.value).toHaveLength(3)
    expect(state.subPath.value).toBe('Test Show')
  })

  it.each(['ArrowLeft', 'ArrowRight'])('%s keeps the tab and the names', async key => {
    state.activeCat.value = 'movies'

    await page.press(key)

    expect(state.activeCat.value).toBe('movies')
    expect(state.newNames.value).toHaveLength(3)
  })

  it('Delete on a button of the column asks nothing about the files either', async () => {
    document.querySelector('.mm-toolbar--between .mm-btn-sm').focus()

    await page.press('Delete')

    expect(page.question()).toBeNull()
  })

  it('Delete after the button that removes the names still means the names', async () => {
    const removeNames = document.querySelector('.mm-toolbar--between .mm-btn-danger')
    removeNames.focus()
    removeNames.click()
    await flushPromises()
    expect(state.newNames.value).toEqual([])

    await page.press('Delete')

    expect(page.question()).toBeNull()
  })
})

describe('MediaManagerView — Delete outside the column, names still proposed', () => {
  const refused = () => {
    expect(page.question()).toBeNull()
    expect(messages()).toContain(fr.mediaManager.deleteKeyBesideNames)
  }

  it('deletes no file after a click elsewhere on the page', async () => {
    document.activeElement.blur()

    await page.press('Delete')

    refused()
  })

  it('deletes no file from the button that generated the names', async () => {
    document.querySelector('.mm-center-actions .mm-btn-full').focus()

    await page.press('Delete')

    refused()
  })

  it('deletes no file from the menu of a name', async () => {
    await fire(nameRows()[0], 'contextmenu')
    document.querySelector('.mm-ctx-danger').focus()

    await page.press('Delete')

    refused()
  })

  it('deletes the ticked files again once the names are gone', async () => {
    await click([...document.querySelectorAll('.mm-toolbar--between .mm-btn-sm')].at(-1))
    document.activeElement.blur()

    await page.press('Delete')

    expect(page.question().items).toEqual(['S01E01.mkv', 'S01E02.mkv', 'S01E03.mkv'])
  })
})

describe('MediaManagerView — one name taken out', () => {
  it.each([
    ['its cross', () => press(cross(nameRows().at(-1)))],
    [
      'its menu',
      async () => {
        await fire(nameRows()[0], 'contextmenu')
        await press(document.querySelector('.mm-ctx-danger'))
      },
    ],
  ])('by %s leaves the keyboard on the names', async (_name, takeOut) => {
    await takeOut()
    expect(nameRows()).toHaveLength(2)

    await page.press('Delete')

    expect(state.newNames.value).toEqual([])
    expect(page.question()).toBeNull()
  })

  it('leaves the others highlighted, though they moved up', async () => {
    await page.press('Escape')
    nameRows().forEach((r, i) => {
      r.getBoundingClientRect = () => ({ top: i * 30, height: 28 })
    })
    // The second and third names are circled.
    const names = nameRows()[0].parentElement
    names.getBoundingClientRect = () => ({ top: 0, left: 0, width: 100, height: 100 })
    await fire(names, 'mousedown', { clientX: 5, clientY: 35 })
    await fire(names, 'mousemove', { clientX: 60, clientY: 80 })
    await fire(names, 'mouseup')
    const lit = () => nameRows().map(r => r.classList.contains('selected'))
    expect(lit()).toEqual([false, true, true])

    await press(cross(nameRows()[0]))

    expect(lit()).toEqual([true, true])
  })
})

describe('MediaManagerView — Delete while the menu of a file is open', () => {
  // Out of the names column, whose keys the page ignores anyway.
  beforeEach(() => document.activeElement.blur())

  it('means that file, not the ticked ones', async () => {
    state.newNames.value = []
    state.checked.value = new Set()
    await tick('S01E01.mkv')
    await fire(row('S01E03.mkv'), 'contextmenu')

    await page.press('Delete')

    expect(page.question().items).toEqual(['S01E03.mkv'])
    await click('.mk-confirm-btn-cancel')
    expect(page.question()).toBeNull()
  })

  it.each(['Escape', 'Backspace', 'ArrowRight'])('%s only closes that menu', async key => {
    state.newNames.value = []
    await fire(row('S01E03.mkv'), 'contextmenu')

    await page.press(key)

    expect(document.querySelector('.mm-ctx-menu')).toBeNull()
    expect(state.subPath.value).toBe('Test Show')
    expect(state.activeCat.value).toBe('dl')
  })
})
