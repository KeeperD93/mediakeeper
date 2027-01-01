/**
 * Whatever the server answers, each media manager screen shows a sentence:
 * the code's own text, or the general one when the code has none.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { ref } from 'vue'
import i18n from '@/i18n'
import fr from '@/locales/fr.json'
import MMCatTabs from '@/components/media-manager/MMCatTabs.vue'
import { mediaManagerErrorMessage } from '@/composables/mediaManagerErrors'
import * as state from '@/composables/mediaManagerState'
import {
  addCategory,
  removeCategory,
  reorderCategories,
} from '@/composables/mediaManagerNavigation'
import { deleteFile } from '@/composables/mediaManagerDelete'
import { _execMoveFiles, dropOnCat } from '@/composables/mediaManagerMove'
import { createMoveFolder } from '@/composables/mediaManagerMoveModal'
import { execRenameFolder } from '@/composables/mediaManagerRenameFolder'
import { execFolderOrganize } from '@/composables/mediaManagerFolderModal'
import { execRename, startRename } from '@/composables/mediaManagerRename'
import { useMMFileListUI } from '@/composables/useMMFileListUI'
import { useToast } from '@/composables/useToast'

vi.mock('@/composables/useConfirm', () => ({ useConfirm: () => async () => true }))

const TEXTS = fr.mediaManager.errors
const FILE = { name: 'Test Movie.mkv', path: '/media/films/Test Movie.mkv', type: 'file' }

const { toasts, removeToast } = useToast()
const errorToasts = () => toasts.value.filter(toast => toast.type === 'err').map(t => t.message)

// The route under test answers with the failure, the reloads around it with nothing.
function answer(route, body, status = 200) {
  vi.stubGlobal(
    'fetch',
    vi.fn(async url => {
      const failing = String(url).startsWith(`/api/media/${route}`)
      return new Response(JSON.stringify(failing ? body : []), { status: failing ? status : 200 })
    }),
  )
}

beforeEach(() => {
  i18n.global.locale.value = 'fr'
  vi.spyOn(console, 'error').mockImplementation(() => {})
  toasts.value.forEach(toast => removeToast(toast.id))
  state.CATS.value = [{ key: 'films', label: 'Films', path: '/media/films' }]
  state.activeCat.value = 'films'
  state.filtered.value = [FILE]
  state.subPath.value = ''
})
afterEach(() => {
  vi.restoreAllMocks()
  vi.unstubAllGlobals()
})

describe('mediaManagerErrorMessage', () => {
  it('gives the text of a code in the language of the page', () => {
    expect(mediaManagerErrorMessage('source_not_found')).toBe(TEXTS.source_not_found)
    i18n.global.locale.value = 'en'
    expect(mediaManagerErrorMessage('source_not_found')).toBe(
      'This file or folder is no longer there: it was moved or deleted.',
    )
  })

  it('reads a code the whole application shares', () => {
    expect(mediaManagerErrorMessage('path_not_allowed')).toBe(fr.common.apiError.path_not_allowed)
  })

  it('leaves out the detail a code carries', () => {
    expect(mediaManagerErrorMessage('category_already_exists: Films')).toBe(
      TEXTS.category_already_exists,
    )
  })

  it.each([
    'a_code_added_later',
    'Unknown category: films',
    'Failed to fetch',
    'NetworkError when attempting to fetch resource.',
    'http_502',
    undefined,
  ])('never shows %s as it is', code => {
    expect(mediaManagerErrorMessage(code)).toBe(TEXTS.failed)
  })

  it('stays silent for a rate limit, whose own toast says it', () => {
    expect(mediaManagerErrorMessage('rate_limited_notified')).toBe('')
  })
})

describe('media manager — an answer lost on the way', () => {
  it.each([
    ['cut by the network', () => Promise.reject(new TypeError('Failed to fetch'))],
    ['the page of a proxy', async () => new Response('<html>504</html>', { status: 200 })],
    ['the refusal of a proxy', async () => new Response('<html>504</html>', { status: 504 })],
  ])('says once that the move may go on: %s', async (_name, lose) => {
    answer('move', {})
    const answered = fetch.getMockImplementation()
    fetch.mockImplementation(url => (String(url) === '/api/media/move' ? lose() : answered(url)))

    await _execMoveFiles([FILE, { ...FILE, name: 'Other.mkv' }], '/media/b')

    expect(errorToasts()).toEqual([TEXTS.no_answer])
  })
})

describe('media manager — a failure the server explains', () => {
  it.each([
    ['a move', 'move', { error: 'source_not_found' }, () => _execMoveFiles([FILE], '/media/b')],
    [
      'a move over an existing file',
      'move-overwrite',
      { detail: 'move_overwrite_failed' },
      () => _execMoveFiles([FILE], '/media/b', new Set([FILE.name])),
      500,
    ],
  ])('%s', async (_name, route, body, act, status) => {
    answer(route, body, status)
    await act()
    expect(errorToasts()).toEqual([`Test Movie.mkv : ${TEXTS[body.error ?? body.detail]}`])
  })

  it.each([
    [
      'a tab whose folder is unknown',
      'rootpath',
      { error: 'unknown_category' },
      fr.common.apiError.unknown_category,
      () => {
        state.dragSources.value = [FILE]
        return dropOnCat('series')
      },
    ],
    [
      'a deletion',
      'delete-batch',
      { results: [{ error: 'not_found' }] },
      TEXTS.not_found,
      () => deleteFile(FILE),
    ],
    [
      'a deletion the disk refuses',
      'delete-batch',
      { results: [{ error: 'delete_failed' }] },
      TEXTS.delete_failed,
      () => deleteFile(FILE),
    ],
    [
      'a new tab',
      'categories',
      { error: 'category_already_exists: Films' },
      TEXTS.category_already_exists,
      () => addCategory('Films', '/media/films'),
    ],
    [
      'a removed tab',
      'categories',
      { error: 'category_not_found' },
      TEXTS.category_not_found,
      () => removeCategory('films'),
    ],
    [
      'reordered tabs',
      'categories/order',
      { error: 'category_set_mismatch' },
      TEXTS.category_set_mismatch,
      () => reorderCategories(['films']),
    ],
    [
      'a folder created from the move window',
      'create-folders',
      { results: [{ error: 'create_folder_failed' }] },
      TEXTS.create_folder_failed,
      () => createMoveFolder('Test Folder'),
    ],
    [
      'a folder creation that breaks off',
      'create-folders',
      { detail: 'create_folders_failed' },
      TEXTS.create_folders_failed,
      () => createMoveFolder('Test Folder'),
      500,
    ],
    [
      'a renamed folder',
      'rename-folder',
      { error: 'destination_exists' },
      TEXTS.destination_exists,
      () => {
        state.renameFolderTarget.value = { cat: 'films', sub: 'Test Folder' }
        state.renameFolderValue.value = 'Other Folder'
        return execRenameFolder()
      },
    ],
    [
      'an organized folder',
      'rename-folder',
      { error: 'destination_exists_merge_failed', merge_error: 'partial_merge_failed' },
      TEXTS.destination_exists_merge_failed,
      () => {
        state.folderTarget.value = { cat: 'films', sub: 'Test Folder' }
        state.folderSeriesName.value = 'Other Folder'
        return execFolderOrganize()
      },
    ],
  ])('%s', async (_name, route, body, text, act, status) => {
    state.moveCat.value = 'films'
    answer(route, body, status)
    await act()
    expect(errorToasts()).toEqual([text])
  })

  it('a batch rename, in the list of errors', async () => {
    answer('rename-batch', [{ error: 'destination_exists' }])
    state.newNames.value = [{ path: FILE.path, oldName: FILE.name, name: 'Test Movie (2024).mkv' }]
    startRename()
    await execRename()
    expect(state.renameErrors.value.map(e => e.reason)).toEqual([TEXTS.destination_exists])
  })

  it('a rename from the right-click menu', async () => {
    answer('rename', { error: 'self_merge_refused' })
    let ui
    mount(
      {
        setup() {
          ui = useMMFileListUI({
            fileListRef: ref(null),
            filtered: state.filtered,
            checked: state.checked,
          })
          return () => null
        },
      },
      { global: { plugins: [i18n] } },
    )
    ui.inlineRename.value = { show: true, file: FILE, value: 'test movie.mkv' }
    await ui.submitInlineRename()
    expect(errorToasts()).toEqual([TEXTS.self_merge_refused])
  })

  it('the folder picker of a new tab', async () => {
    vi.stubGlobal(
      'ResizeObserver',
      class {
        observe() {}
        disconnect() {}
      },
    )
    answer('browse-dirs', { path: '/media', dirs: [], error: 'must_be_directory' })
    const wrapper = mount(MMCatTabs, { global: { plugins: [i18n] } })
    await wrapper.get('.mm-tabs-add').trigger('click')
    await flushPromises()
    expect(wrapper.get('.mm-browse-empty--error').text()).toBe(TEXTS.must_be_directory)
    wrapper.unmount()
  })
})
