/**
 * The move window acts on the files it was opened on, towards the destination
 * picked last, and replaces only what it showed.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { flushPromises } from '@vue/test-utils'
import fr from '@/locales/fr.json'
import * as state from '@/composables/mediaManagerState'
import { loadFiles } from '@/composables/mediaManagerNavigation'
import { _checkAndMove } from '@/composables/mediaManagerMove'
import { click, file, folder, hold, messages, mountMediaManager, row } from './mediaManagerPage'

const EPISODES = [1, 2, 3].map(n => file(`S01E0${n}.mkv`, '/media/dl'))

let answers
let page

beforeEach(async () => {
  answers = {
    'files/dl': EPISODES,
    'files/movies': [file('Test Movie.mkv', '/media/movies')],
    'files/series': [folder('Test Show', '/media/series')],
  }
  page = await mountMediaManager(answers)
})
afterEach(() => page.unmount())

const clickTickedAction = () =>
  click([...document.querySelectorAll('.mm-toolbar .mm-btn-accent')].at(-1))
// What a move ending behind the window does to the list.
async function reloadWithout(...names) {
  answers['files/dl'] = EPISODES.filter(f => !names.includes(f.name))
  await loadFiles()
  await flushPromises()
}

describe('MediaManagerView — moving', () => {
  const moved = () => page.asked.map(([route, body]) => [route, body.src_path, body.dest_folder])

  it('moves the file the window was opened on', async () => {
    await click(row('S01E02.mkv').querySelector('.mm-row-move'))
    await reloadWithout('S01E01.mkv')
    state.moveSelectedPath.value = '/media/movies'
    await flushPromises()

    await click('.mv-btn-primary')

    expect(moved()).toEqual([['move', '/media/dl/S01E02.mkv', '/media/movies']])
  })

  it('moves every ticked file, though a reload unticks the list', async () => {
    state.checked.value = new Set([1, 2])
    await flushPromises()
    await clickTickedAction()
    await reloadWithout('S01E01.mkv')
    state.moveSelectedPath.value = '/media/movies'
    await flushPromises()

    await click('.mv-btn-primary')

    expect(moved().map(([, src]) => src)).toEqual(['/media/dl/S01E02.mkv', '/media/dl/S01E03.mkv'])
  })

  it('says that the file is gone, by its name, when the server no longer finds it', async () => {
    answers.move = { error: 'source_not_found' }
    await click(row('S01E02.mkv').querySelector('.mm-row-move'))
    await reloadWithout('S01E02.mkv')
    state.moveSelectedPath.value = '/media/movies'
    await flushPromises()

    await click('.mv-btn-primary')

    expect(moved().map(([, src]) => src)).toEqual(['/media/dl/S01E02.mkv'])
    expect(messages()).toEqual([`S01E02.mkv : ${fr.mediaManager.errors.source_not_found}`])
  })

  it('asks about one move at a time, and overwrites only what was shown', async () => {
    answers['check-move-conflicts'] = ({ file_names }) => ({
      conflicts: file_names.map(name => ({ name })),
    })
    const conflicts = () =>
      [...document.querySelectorAll('.mm-overlay.show .mm-conflict-name')].map(c => c.textContent)
    await _checkAndMove([EPISODES[0]], '/media/movies')
    _checkAndMove([EPISODES[1]], '/media/movies')
    await flushPromises()
    expect(conflicts()).toEqual(['S01E01.mkv'])

    await click('.mm-overlay.show .mm-btn-warn-light')

    expect(conflicts()).toEqual([])
    await vi.waitFor(() => expect(conflicts()).toEqual(['S01E02.mkv']), 2000)
    expect(moved()).toEqual([['move-overwrite', '/media/dl/S01E01.mkv', '/media/movies']])
  })

  it('reads the conflicts again after the answer to the move before', async () => {
    const taken = new Set(['S01E01.mkv', 'S01E02.mkv'])
    answers['check-move-conflicts'] = ({ file_names }) => ({
      conflicts: file_names.filter(n => taken.has(n)).map(name => ({ name })),
    })
    await _checkAndMove([EPISODES[0]], '/media/movies')
    _checkAndMove([EPISODES[1]], '/media/movies')
    await flushPromises()

    taken.clear()
    await click('.mm-overlay.show .mm-btn-warn-light')

    await vi.waitFor(() => expect(moved()).toHaveLength(2), 2000)
    expect(moved().map(([route]) => route)).toEqual(['move-overwrite', 'move'])
  })

  it('keeps the folder picked while another one was being created', async () => {
    answers['files/movies'] = [folder('Drama', '/media/movies')]
    const release = hold(answers, 'create-folders', ({ folders: [f] }) => ({
      results: [{ success: true, path: `${f.parent_path}/${f.folder_name}` }],
    }))
    await click(row('S01E01.mkv').querySelector('.mm-row-move'))
    const name = document.querySelector('.mv-card-create-input')
    name.value = 'New folder'
    name.dispatchEvent(new Event('input'))
    await flushPromises()
    await click('.mv-card-create .mv-card-action')
    await click('.mv-btn-ghost')
    await click(row('S01E02.mkv').querySelector('.mm-row-move'))
    await click(document.querySelectorAll('.mv-cat-row')[1])
    await click(document.querySelector('[role="button"].mv-card .mv-card-action'))

    await release()
    await click('.mv-btn-primary')

    expect(moved()).toEqual([
      ['create-folders', undefined, undefined],
      ['move', '/media/dl/S01E02.mkv', '/media/movies/Drama'],
    ])
  })

  it('"Drop here" means the folder shown, at once', async () => {
    answers['files/movies'] = [folder('Drama', '/media/movies')]
    await click(row('S01E02.mkv').querySelector('.mm-row-move'))
    await click(document.querySelectorAll('.mv-cat-row')[1])
    await click('[role="button"].mv-card')

    document.querySelector('.mv-card-here').click()

    expect(state.moveSelectedPath.value).toBe('/media/movies/Drama')
    await flushPromises()
    expect(document.querySelector('.mv-card.selected').className).toContain('mv-card-here')
  })

  it('shows the folders of the tab opened last in the move window', async () => {
    const releaseMovies = hold(answers, 'files/movies', [folder('Movie Folder', '/media/movies')])
    await click(row('S01E02.mkv').querySelector('.mm-row-move'))
    const tabs = document.querySelectorAll('.mv-cat-row')

    await click(tabs[1])
    await click(tabs[2])
    await releaseMovies()

    expect(state.moveFolders.value.map(f => f.name)).toEqual(['Test Show'])
  })
})
