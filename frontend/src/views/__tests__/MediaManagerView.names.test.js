/**
 * What "Rename all" shows is what it sends, each name for the file beside it,
 * whatever is generated, cancelled or moved meanwhile.
 */
import { describe, it, expect, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import * as state from '@/composables/mediaManagerState'
import { sortLeft } from '@/composables/mediaManagerNavigation'
import { click, file, fire, hold, listed, mountMediaManager, row, tick } from './mediaManagerPage'

const EPISODES = ['S01E01.mkv', 'S01E02.mkv', 'S01E03.mkv'].map(n => file(n, '/media/dl'))
const forFile = (oldName, name) => ({ name, ext: 'mkv', path: `/media/dl/${oldName}`, oldName })
// As "Add season" generates them, before any file is known.
const alone = name => ({ name, ext: 'mkv', path: '', oldName: '' })

let answers
let page

beforeEach(async () => {
  answers = {
    'files/dl': EPISODES,
    'rename-batch': ({ items: [{ old_path, new_name }] }) => [
      { success: true, new_path: old_path.replace(/[^/]+$/, new_name) },
    ],
  }
  page = await mountMediaManager(answers)
})
afterEach(() => page.unmount())

async function propose(...names) {
  state.newNames.value = names
  await flushPromises()
}
const proposed = () => [...document.querySelectorAll('.mm-new-name')].map(n => n.title)
const openWindow = () => click('.mm-center-actions .mm-btn-success')
const cancel = () => click('.mm-overlay.show .mm-btn-sm')
const shown = () =>
  [...document.querySelectorAll('.mm-overlay.show .mm-confirm-line')].map(line => [
    line.querySelector('.mm-line-old').textContent.trim(),
    line.querySelector('.mm-line-new').textContent.replace('→', '').trim(),
  ])
const accept = () => click('.mm-overlay.show .mm-btn-success')
const sent = () =>
  page.asked.map(([, { items }]) => [items[0].old_path.split('/').pop(), items[0].new_name])

describe('MediaManagerView — "Rename all"', () => {
  it('sends the names it showed, not those generated behind the window', async () => {
    await propose(forFile('S01E01.mkv', 'A.mkv'))
    await openWindow()

    await propose(forFile('S01E02.mkv', 'B.mkv'))
    expect(shown()).toEqual([['S01E01.mkv', 'A.mkv']])
    await accept()

    expect(sent()).toEqual([['S01E01.mkv', 'A.mkv']])
    expect(proposed()).toEqual(['B.mkv'])
  })

  it('gives a name without a file the first one no other name has', async () => {
    await propose(forFile('S01E01.mkv', 'A.mkv'), alone('B.mkv'), alone('C.mkv'), alone('D.mkv'))

    await openWindow()

    expect(shown()).toEqual([
      ['S01E01.mkv', 'A.mkv'],
      ['S01E02.mkv', 'B.mkv'],
      ['S01E03.mkv', 'C.mkv'],
    ])
  })

  it('gives it the extension of that file', async () => {
    answers['files/dl'] = [file('S01E01.avi', '/media/dl')]
    await click('.mm-toolbar [title="Actualiser"]')
    await propose(alone('A.mkv'))

    await openWindow()

    expect(shown()).toEqual([['S01E01.avi', 'A.avi']])
  })

  it('ties nothing for good before the user agrees', async () => {
    await propose(alone('A.mkv'), alone('B.mkv'), alone('C.mkv'))
    await openWindow()
    await cancel()
    sortLeft('name-desc')
    await flushPromises()

    await openWindow()

    expect(shown().map(([old]) => old)).toEqual(['S01E03.mkv', 'S01E02.mkv', 'S01E01.mkv'])
  })

  it('takes the ticked files only, each of them once', async () => {
    await tick('S01E01.mkv')
    await tick('S01E03.mkv')
    await propose(forFile('S01E01.mkv', 'A.mkv'), alone('B.mkv'), alone('C.mkv'))

    await openWindow()

    expect(shown()).toEqual([
      ['S01E01.mkv', 'A.mkv'],
      ['S01E03.mkv', 'B.mkv'],
    ])
  })
})

describe('MediaManagerView — a name dragged to another row', () => {
  it('goes to the file of that row', async () => {
    await propose(forFile('S01E01.mkv', 'A.mkv'), forFile('S01E02.mkv', 'B.mkv'))
    const names = document.querySelectorAll('.mm-new-row')

    await fire(names[1], 'dragstart')
    await fire(names[0], 'drop')

    expect(proposed()).toEqual(['B.mkv', 'A.mkv'])
    await openWindow()
    expect(shown()).toEqual([
      ['S01E01.mkv', 'B.mkv'],
      ['S01E02.mkv', 'A.mkv'],
    ])
  })
})

describe('MediaManagerView — several files renamed', () => {
  it('shows each new name at once: the old one may already be another file', async () => {
    // Each episode takes the place of the one before it.
    await propose(forFile('S01E01.mkv', 'S01E00.mkv'), forFile('S01E02.mkv', 'S01E01.mkv'))
    const rename = answers['rename-batch']
    const release = hold(answers, 'rename-batch', rename)
    const held = answers['rename-batch']
    answers['rename-batch'] = body =>
      (body.items[0].new_name === 'S01E00.mkv' ? rename : held)(body)
    await openWindow()

    await accept()

    expect(listed()).toEqual(['S01E00.mkv', 'S01E02.mkv', 'S01E03.mkv'])
    await click(row('S01E00.mkv').querySelector('.mm-row-del'))
    expect(page.question().items).toEqual(['S01E00.mkv'])
    await release()
  })
})
