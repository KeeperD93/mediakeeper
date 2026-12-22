/**
 * The page left, then opened again: nothing of the first visit acts from
 * elsewhere, nor on what the second one shows.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import * as state from '@/composables/mediaManagerState'
import { setCat, toggleMultiCat } from '@/composables/mediaManagerNavigation'
import { enter, file, folder, hold, listed, mountMediaManager, row, tick } from './mediaManagerPage'

const TABS = [
  { key: 'dl', label: 'Downloads', path: '/media/dl' },
  { key: 'series', label: 'Series', path: '/media/series' },
]

let answers
let page

beforeEach(() => {
  answers = {
    'files/dl': [file('A.mkv', '/media/dl'), file('B.mkv', '/media/dl')],
    'files/series': [folder('Test Show', '/media/series')],
    'files/series?subpath=Test Show': [file('S01E01.mkv', '/media/series/Test Show')],
  }
})
afterEach(() => page.unmount())

describe('MediaManagerView — left before its tabs were known', () => {
  let release

  beforeEach(async () => {
    release = hold(answers, 'categories', TABS)
    page = await mountMediaManager(answers)
    page.leave()
  })

  it('takes its shortcuts away', async () => {
    await release()
    await page.comeBack()
    await tick('A.mkv')
    page.leave()

    await page.press('Delete')

    expect(page.question()).toBeNull()
  })

  it('does not take the user back to the first tab once its answer comes', async () => {
    answers.categories = TABS
    await page.comeBack()
    setCat('series')
    await flushPromises()

    await release()

    expect(state.activeCat.value).toBe('series')
    expect(listed()).toEqual(['Test Show'])
  })
})

describe('MediaManagerView — opened again', () => {
  beforeEach(async () => {
    page = await mountMediaManager(answers)
  })

  it('shows the first tab at its root, not the folder left open elsewhere', async () => {
    setCat('series')
    await flushPromises()
    await enter('Test Show')
    page.leave()

    await page.comeBack()

    expect(state.activeCat.value).toBe('dl')
    expect(state.subPath.value).toBe('')
    expect(row('A.mkv')).toBeDefined()
  })

  it('shows the first tab alone, though every tab was shown when it was left', async () => {
    toggleMultiCat()
    await flushPromises()
    page.leave()

    await page.comeBack()

    expect(state.multiCatMode.value).toBe(false)
    expect(listed()).toEqual(['A.mkv', 'B.mkv'])
  })
})
