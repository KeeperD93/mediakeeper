/**
 * The question before a deletion shows at once, names what goes away, tells what
 * its folders hold, and "yes" deletes that and nothing else.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import fr from '@/locales/fr.json'
import { loadFiles, toggleMultiCat } from '@/composables/mediaManagerNavigation'
import {
  click,
  file,
  folder,
  hold,
  listed,
  messages,
  mountMediaManager,
  row,
  text,
  tick,
} from './mediaManagerPage'

const TEXTS = fr.mediaManager
const named = name => TEXTS.folderNamed.replace('{name}', name)

let answers
let page

beforeEach(async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  answers = {
    'files/dl': [folder('Extras', '/media/dl'), folder('Pack', '/media/dl')].concat(
      ['A.mkv', 'B.mkv'].map(name => file(name, '/media/dl')),
    ),
    'files/movies': [file('A.mkv', '/media/movies')],
  }
  page = await mountMediaManager(answers)
})
afterEach(() => {
  page.unmount()
  vi.restoreAllMocks()
})

const deleteRow = name => click(row(name).querySelector('.mm-row-del'))
const accept = () => click('.mk-confirm-btn-confirm')

describe('MediaManagerView — the question before a deletion', () => {
  it('names the file, and counts nothing', async () => {
    answers['folder-contents'] = vi.fn()

    await deleteRow('A.mkv')

    expect(page.question()).toEqual({
      message: text('confirmDelete', 0),
      items: ['A.mkv'],
      detail: null,
      acceptable: true,
    })
    expect(answers['folder-contents']).not.toHaveBeenCalled()
  })

  it('shows before the folders are counted, and waits for the count to be answered', async () => {
    const release = hold(answers, 'folder-contents', { files: 40, hidden: 0, complete: true })
    await tick('Extras')
    await tick('Pack')

    await page.press('Delete')

    expect(page.question()).toEqual({
      message: text('confirmDelete', 1, { count: 2 }),
      items: [named('Extras'), named('Pack')],
      detail: TEXTS.countingFiles,
      acceptable: false,
    })
    document.activeElement.blur()
    await page.press('Enter')
    expect(page.asked).toEqual([])

    await release()

    expect(page.question()).toMatchObject({
      detail: text('folderContents', 2, { count: 40 }),
      acceptable: true,
    })
    await accept()
    expect(page.asked).toEqual([
      ['delete-batch', { paths: ['/media/dl/Extras', '/media/dl/Pack'], expected_files: 40 }],
    ])
  })

  it('a count that ends after "no" shows in no other question', async () => {
    const release = hold(answers, 'folder-contents', { files: 40, hidden: 0, complete: true })
    await deleteRow('Pack')
    await click('.mk-confirm-btn-cancel')
    await deleteRow('A.mkv')

    await release()

    expect(page.question()).toMatchObject({ items: ['A.mkv'], detail: null })
  })

  it('tells two files of one name apart by their tab', async () => {
    toggleMultiCat()
    await vi.waitFor(() => expect(listed()).toHaveLength(5))
    listed().forEach(
      (name, i) => name === 'A.mkv' && document.querySelectorAll('.mm-file-row')[i].click(),
    )

    await page.press('Delete')

    expect(page.question().items).toEqual(['A.mkv (Downloads)', 'A.mkv (Movies)'])
  })

  it.each([
    ['none', { files: 0, hidden: 0 }, text('folderContents', 0)],
    ['videos only', { files: 3, hidden: 0 }, text('folderContents', 2, { count: 3 })],
    [
      'one the list leaves out',
      { files: 1, hidden: 1 },
      text('folderContentsHidden', 1, { count: 1 }),
    ],
    [
      'some the list leaves out',
      { files: 6, hidden: 4 },
      text('folderContentsHidden', 2, { count: 6, hidden: 4 }),
    ],
    ['a shortcut, which goes alone', { files: 0, hidden: 0, links: 1 }, text('folderLinks', 0)],
  ])('tells how many files go away with a folder: %s', async (_name, counted, contents) => {
    answers['folder-contents'] = vi.fn(() => ({ ...counted, complete: true }))

    await deleteRow('Pack')

    expect(answers['folder-contents']).toHaveBeenCalledWith({ paths: ['/media/dl/Pack'] })
    expect(page.question().detail).toBe(contents)
  })

  it('says that a part could not be read', async () => {
    answers['folder-contents'] = { files: 1, hidden: 0, complete: false }

    await deleteRow('Pack')

    expect(page.question().detail).toBe(
      `${text('folderContents', 1, { count: 1 })} ${TEXTS.folderContentsPartial}`,
    )
  })

  it('tells the shortcuts from the folders deleted with them', async () => {
    answers['folder-contents'] = { files: 3, hidden: 0, links: 1, complete: true }
    answers['files/dl'].push(folder('Show', '/media/dl'))
    await loadFiles()
    await tick('Pack')
    await tick('Show')

    await page.press('Delete')

    expect(page.question().detail).toBe(
      `${text('folderContents', 2, { count: 3 })} ${text('folderLinks', 0)}`,
    )
  })

  it('says that nothing could be checked, rather than nothing at all', async () => {
    answers['folder-contents'] = () => {
      throw new Error('http_500')
    }

    await deleteRow('Pack')

    expect(page.question()).toMatchObject({ detail: TEXTS.folderContentsUnknown, acceptable: true })
  })
})

describe('MediaManagerView — after a deletion', () => {
  it('says that nothing went away when the folder holds something else by now', async () => {
    answers['delete-batch'] = { error: 'contents_changed', results: [] }
    await deleteRow('Pack')

    await accept()

    expect(messages()).toEqual([TEXTS.errors.contents_changed])
  })

  it('goes by no number when the folder could not be counted', async () => {
    answers['folder-contents'] = () => {
      throw new Error('http_500')
    }
    await deleteRow('Pack')

    await accept()

    expect(page.asked).toEqual([['delete-batch', { paths: ['/media/dl/Pack'] }]])
  })

  it('says why some files stayed, once for each reason', async () => {
    answers['delete-batch'] = {
      results: [{ success: true }, { error: 'delete_failed' }, { error: 'delete_failed' }],
    }
    for (const name of ['A.mkv', 'B.mkv', 'Pack']) await tick(name)
    await page.press('Delete')

    await accept()

    expect(messages()).toEqual([
      TEXTS.errors.delete_failed,
      TEXTS.deletedPartial.replace('{ok}', 1).replace('{errors}', 2),
    ])
  })

  it('reads the folder again when no answer came: the files may be gone', async () => {
    answers['delete-batch'] = () => {
      answers['files/dl'] = [file('B.mkv', '/media/dl')]
      throw new Error('http_504')
    }
    await deleteRow('A.mkv')

    await accept()

    expect(messages()).toEqual([TEXTS.errors.no_answer])
    expect(listed()).toEqual(['B.mkv'])
  })
})
