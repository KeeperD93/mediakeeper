/**
 * In the "New names" column the keyboard works on the names: the files on the
 * left, which the application ticks by itself, stay out of reach.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import * as state from '@/composables/mediaManagerState'
import { file, folder, mountMediaManager } from './mediaManagerPage'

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
  document
    .querySelector('.mm-file-row')
    .dispatchEvent(new MouseEvent('click', { bubbles: true, detail: 2 }))
  await flushPromises()
  state.selectedTmdb.value = { id: 1, title: 'Test Show', type: 'tv', year: '2020' }
  state.currentSeason.value = 1
  await flushPromises()
  document.querySelector('.mm-center-actions .mm-btn-full').click()
  await flushPromises()
  const names = document.querySelector('.mm-file-list:has(.mm-new-row)')
  for (const type of ['mousedown', 'mousemove', 'mouseup']) {
    names.dispatchEvent(new MouseEvent(type, { bubbles: true }))
    await flushPromises()
  }
})
afterEach(() => page.unmount())

const highlighted = () => document.querySelectorAll('.mm-new-row.selected').length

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
