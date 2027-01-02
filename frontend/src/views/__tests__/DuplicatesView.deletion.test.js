/**
 * Duplicates page: no file is deleted without a question, the request names the
 * versions that stay, and a refusal says why and leaves the copy listed.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import { useToast } from '@/composables/useToast'
import DuplicatesView from '@/views/DuplicatesView.vue'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'

vi.mock('@/composables/useTabSync', async () => {
  const { ref } = await import('vue')
  return { useTabSync: (_ids, first) => ref(first) }
})

const GB = 1024 ** 3
const source = (name, size) => ({
  path: `/media/${name}`,
  name,
  size_bytes: size,
  height: 1080,
  audio: ['eng'],
  subtitles: [],
})
const title = (n, ...sources) => ({
  id: `m${n}`,
  title: `Test Movie ${n}`,
  copies: sources.length,
  sources,
})

let library
let rules
let ignored
let answer
let deletions
let history
let mounted

const find = selector => document.querySelector(selector)
const click = async element => {
  element.click()
  await flushPromises()
}
const button = (label, root = document) =>
  [...root.querySelectorAll('button')].find(b => b.textContent.trim() === label)
const toasts = () => useToast().toasts.value.map(toast => toast.message)
const texts = selector => [...document.querySelectorAll(selector)].map(el => el.textContent.trim())
const listed = () => texts('.doub-filename')
const asked = () => texts('.mk-confirm-items li')
const accept = () => click(find('.mk-confirm-btn-confirm'))
// What was sent, without what the screen adds to each path.
const sentPaths = () => deletions.map(copies => copies.map(c => [c.path, c.kept.map(k => k.path)]))

async function openPage() {
  const global = { plugins: [i18n] }
  mounted = [MkConfirmDialog, DuplicatesView].map(component =>
    mount(component, { global, attachTo: document.body }),
  )
  await flushPromises()
}

beforeEach(() => {
  i18n.global.locale.value = 'en'
  rules = () => [{ field: 'keep_largest', value: '' }]
  library = [1, 2].map(n => title(n, source(`big${n}.mkv`, 9 * GB), source(`small${n}.mkv`, GB)))
  ignored = () => []
  answer = () => ({ success: true })
  deletions = []
  history = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options) => {
      const route = String(url).replace('/api/duplicates', '')
      const sent = options?.body && JSON.parse(options.body)
      let body = []
      if (route.split('?')[0] === '') body = library
      else if (route === '/rules') body = { rules: rules() }
      else if (route === '/ignored') body = ignored()
      else if (route === '/delete') {
        deletions.push(sent.copies)
        body = { results: sent.copies.map(answer) }
        // The server writes its own history.
        for (const [i, copy] of sent.copies.entries())
          if (!body.results[i].error)
            history.push({
              title: copy.title,
              filename: copy.path.split('/').pop(),
              size_bytes: copy.size_bytes,
              action: 'deleted',
            })
      } else if (route.startsWith('/history?'))
        body = { items: history.map((entry, id) => ({ id, ...entry })).reverse(), has_more: false }
      // Off: what the page does of a file that goes for good.
      else if (route === '/trash/settings') body = { on: false, days: 30 }
      else if (route === '/trash') body = { items: [], silent: [], task: null }
      else if (route === '/history/stats')
        body = {
          total_deleted: history.length,
          total_bytes_freed: history.reduce((sum, entry) => sum + entry.size_bytes, 0),
        }
      return new Response(JSON.stringify(body))
    }),
  )
})
afterEach(() => {
  mounted.forEach(wrapper => wrapper.unmount())
  const { toasts: shown, removeToast } = useToast()
  shown.value.forEach(toast => removeToast(toast.id))
  localStorage.clear()
  vi.unstubAllGlobals()
})

describe('duplicates page — deletions', () => {
  it('applying the rules asks first, with the number of files and the space freed', async () => {
    await openPage()

    await click(find('.doub-btn-accent'))

    expect(find('.mk-confirm-message').textContent).toContain(
      'Permanently delete 2 files and free 2 GB?',
    )
    expect(asked()).toEqual(['media/small1.mkv', 'media/small2.mkv'])
    await click(button('Cancel', find('.mk-confirm-panel')))
    expect(deletions).toEqual([])
    expect(listed()).toHaveLength(4)
  })

  it('once accepted, each copy goes with the version that stays', async () => {
    await openPage()

    await click(find('.doub-btn-accent'))
    await click(button('Delete', find('.mk-confirm-panel')))

    expect(sentPaths()).toEqual([
      [
        ['/media/small1.mkv', ['/media/big1.mkv']],
        ['/media/small2.mkv', ['/media/big2.mkv']],
      ],
    ])
    // The server compares the files with what was on screen.
    expect(deletions[0][0]).toEqual({
      path: '/media/small1.mkv',
      size_bytes: GB,
      duration_s: 0,
      audio: ['eng'],
      title: 'Test Movie 1',
      kept: [{ path: '/media/big1.mkv', size_bytes: 9 * GB, duration_s: 0, audio: ['eng'] }],
      despite_difference: false,
      despite_languages: [],
      every_kept: true,
    })
    expect(history.map(entry => entry.filename)).toEqual(['small1.mkv', 'small2.mkv'])
    expect(listed()).toEqual([])
    expect(toasts()).toEqual(['2 files deleted by the rules'])
    // Without opening the page again.
    expect(texts('.hist-title')).toEqual(['Test Movie 2', 'Test Movie 1'])
    expect(texts('.doub-kpi .kpi-val').slice(2, 4)).toEqual(['2', '2 GB'])
  })

  it('a refused copy stays listed, with the reason, and out of the history', async () => {
    answer = copy =>
      copy.path === '/media/small1.mkv' ? { error: 'no_other_copy' } : { success: true }
    await openPage()

    await click(find('.doub-btn-accent'))
    await click(button('Delete', find('.mk-confirm-panel')))

    expect(listed()).toEqual(['big1.mkv', 'small1.mkv'])
    expect(history.map(entry => entry.filename)).toEqual(['small2.mkv'])
    expect(toasts()).toEqual([
      expect.stringMatching(/^1 file not deleted\. MediaKeeper could not check on the disk/),
      '1 file deleted by the rules',
    ])
  })

  it('without an answer, the list read again says what is left', async () => {
    library = Array.from({ length: 25 }, (_, n) =>
      title(n, source(`big${n}.mkv`, 9 * GB), source(`small${n}.mkv`, GB)),
    )
    answer = () => {
      library = library.slice(0, 5) // the server went on deleting
      throw new TypeError('Failed to fetch')
    }
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await openPage()

    await click(find('.doub-btn-accent'))
    await accept()

    expect(deletions).toHaveLength(1)
    expect(listed()).toHaveLength(10)
    expect(toasts()).toEqual([
      'The server did not answer in time, the deletion may go on. The list was read again: check what is left.',
    ])
  })

  it('the rules button waits when no file matches', async () => {
    rules = () => []
    await openPage()
    expect(find('.doub-btn-accent')).toBeNull()

    mounted.forEach(wrapper => wrapper.unmount())
    rules = () => [{ field: 'keep_largest', value: '' }]
    library = [title(1, source('only.mkv', GB))]
    await openPage()
    expect(find('.doub-btn-accent').disabled).toBe(true)
  })

  it('deleting one copy vouches with every other version of the title', async () => {
    library = [title(1, source('a.mkv', 3 * GB), source('b.mkv', 2 * GB), source('c.mkv', GB))]
    await openPage()

    await click([...document.querySelectorAll('.doub-delete-btn')][1])
    expect(deletions).toEqual([])
    await click(button('Delete', find('.mk-confirm-panel')))

    expect(sentPaths()).toEqual([[['/media/b.mkv', ['/media/a.mkv', '/media/c.mkv']]]])
    expect(listed()).toEqual(['a.mkv', 'c.mkv'])
  })

  it('another programme does not vouch for a copy while one of the same does', async () => {
    const [first, again, other] = ['first', 'again', 'other'].map(n => source(`${n}.mkv`, GB))
    library = [title(1, first, again, { ...other, version: 1 })]
    library[0].differs_by = 'episodes'
    await openPage()

    // One of the two copies of an episode, then the only file of the other episode.
    for (const position of [0, 1]) {
      await click(document.querySelectorAll('.doub-delete-btn')[position])
      await accept()
    }

    expect(sentPaths()).toEqual([
      [['/media/first.mkv', ['/media/again.mkv']]],
      [['/media/other.mkv', ['/media/again.mkv']]],
    ])
    expect(deletions.map(([copy]) => copy.despite_difference)).toEqual([false, true])
  })

  it('keeping one version vouches with that one only', async () => {
    library = [title(1, source('a.mkv', 3 * GB), source('b.mkv', 2 * GB), source('c.mkv', GB))]
    await openPage()

    await click([...document.querySelectorAll('.doub-keep-btn')][2])
    expect(asked()).toEqual([
      'Keep: media/c.mkv · 1 GB',
      'Delete: media/a.mkv · 3 GB',
      'Delete: media/b.mkv · 2 GB',
    ])
    await click(button('Delete 2 versions', find('.mk-confirm-panel')))

    expect(sentPaths()).toEqual([
      [
        ['/media/a.mkv', ['/media/c.mkv']],
        ['/media/b.mkv', ['/media/c.mkv']],
      ],
    ])
    expect(listed()).toEqual([])
  })

  it.each(['en', 'fr'])('a file seen by two paths that the user wants gone (%s)', async lang => {
    i18n.global.locale.value = lang
    library = [
      title(1, source('a.mkv', 3 * GB), source('disk/b.mkv', GB), source('pool/b.mkv', GB)),
    ]
    // The other way to the file was said to stay, and would go with it.
    answer = ({ kept }) => (kept.length > 1 ? { error: 'same_file' } : { success: true })
    await openPage()

    await click(document.querySelectorAll('.doub-delete-btn')[1])
    await accept()
    expect(listed()).toHaveLength(3)
    // To ignore the title comes first, then the word of the button that does delete it.
    const advice = new RegExp(`(Ignore|Ignorez) .*${i18n.global.t('duplicates.keep')}`)
    expect(toasts()[0]).toMatch(advice)

    await click(find('.doub-keep-btn'))
    await accept()
    expect(sentPaths()[1]).toEqual([
      ['/media/disk/b.mkv', ['/media/a.mkv']],
      ['/media/pool/b.mkv', ['/media/a.mkv']],
    ])
  })

  it.each(['en', 'fr'])('a file seen by two paths that a rule keeps (%s)', async lang => {
    i18n.global.locale.value = lang
    const keep = i18n.global.t('duplicates.keep')
    library = [
      title(1, source('disk/a.mkv', 9 * GB), source('pool/a.mkv', 9 * GB), source('b.mkv', GB)),
    ]
    answer = ({ path }) => (path.includes('a.mkv') ? { error: 'same_file' } : { success: true })
    await openPage()

    // To "Keep" another version would delete the very file the rule, or the user, keeps.
    await click(find('.doub-btn-accent'))
    await accept()
    expect(toasts()[0]).toMatch(/Ignore|Ignorez/)
    expect(toasts()[0]).not.toContain(keep)

    await click(find('.doub-keep-btn'))
    await accept()
    expect(toasts().at(-1)).toMatch(/Ignore|Ignorez/)
    expect(toasts().at(-1)).not.toContain(keep)

    // Nor is there another one to keep, once the title holds this file alone.
    await click(find('.doub-delete-btn'))
    await accept()
    expect(toasts().at(-1)).not.toContain(keep)
  })

  it.each([
    ['en', 'no_other_copy'],
    ['en', 'copy_not_verified'],
    ['fr', 'no_other_copy'],
    ['fr', 'copy_not_verified'],
  ])(
    'a rule that cannot see every version it keeps leads to "Delete" (%s, %s)',
    async (lang, error) => {
      i18n.global.locale.value = lang
      const byHand = i18n.global.t('duplicates.deleteFile')
      library = [title(1, source('a.mkv', 9 * GB), source('b.mkv', GB))]
      answer = ({ every_kept }) => (every_kept ? { error } : { success: true })
      await openPage()

      await click(find('.doub-btn-accent'))
      await accept()
      expect(toasts()[0]).toContain(byHand)

      // And there it goes: by hand, one version seen on the disk is enough.
      await click(document.querySelectorAll('.doub-delete-btn')[1])
      await accept()
      expect(listed()).toEqual([])
    },
  )

  // The same name and the same size: one film by two paths, or a true copy moved or unplugged since.
  // The page cannot tell, and says what is sure.
  const alike = ['disk', 'pool'].map(folder => ({
    ...source(`${folder}/b.mkv`, GB),
    name: 'b.mkv',
  }))

  it('a file no longer there leaves the page, which says so without a word of failure', async () => {
    library = [title(1, source('a.mkv', 3 * GB), ...alike)]
    answer = ({ path }) => (path.includes('disk') ? { success: true } : { error: 'not_found' })
    await openPage()

    await click(find('.doub-keep-btn'))
    await accept()

    expect(toasts()).toEqual([
      '1 file was no longer in its place: its row was removed.',
      '1 version deleted',
    ])
    expect(listed()).toEqual([])
    // What MediaKeeper did not delete is not in its history.
    expect(history.map(entry => entry.filename)).toEqual(['b.mkv'])
  })

  it('a file refused stays on the page with the reason, even like one just deleted', async () => {
    library = [title(1, source('a.mkv', 3 * GB), ...alike)]
    answer = ({ path }) => (path.includes('disk') ? { success: true } : { error: 'item_busy' })
    await openPage()

    await click(find('.doub-keep-btn'))
    await accept()

    expect(toasts()).toEqual([
      expect.stringMatching(/^1 file not deleted\. Another operation is under way/),
      '1 version deleted',
    ])
    expect(listed()).toEqual(['a.mkv', 'b.mkv'])
  })

  it.each([
    ['of another name and size', () => [title(1, source('a.mkv', 3 * GB), source('c.mkv', GB))]],
    ['and nothing else to delete', () => [title(1, source('a.mkv', 3 * GB), alike[1])]],
  ])('a file no longer there %s is told the same way', async (_, titles) => {
    library = titles()
    answer = () => ({ error: 'not_found' })
    await openPage()

    await click(document.querySelectorAll('.doub-delete-btn')[1])
    await accept()

    expect(toasts()).toEqual(['1 file was no longer in its place: its row was removed.'])
    expect(listed()).toEqual([])
    expect(history).toEqual([])
  })

  it('files of different programmes: no rule, and a warning by hand', async () => {
    const episode = (name, episodes, version) => ({ ...source(name, GB), episodes, version })
    library = [
      {
        ...title(1, episode('e1.mkv', 'S01E01', 0), episode('e1-e2.mkv', 'S01E01-E02', 1)),
        differs_by: 'episodes',
      },
    ]
    await openPage()

    expect(find('.doub-btn-accent').disabled).toBe(true)
    expect(find('.doub-suggest-btn')).toBeNull()
    expect(find('.doub-card .doub-notice').textContent).toContain('duplicates.differs.episodes')
    expect(texts('.doub-tag-apart')).toEqual(['S01E01', 'S01E01-E02'])

    await click(document.querySelectorAll('.doub-delete-btn')[1])
    expect(find('.mk-confirm-message').textContent).toContain('do not hold the same episodes')
    expect(asked()).toEqual(['/media/e1-e2.mkv'])
    await accept()

    expect(deletions[0][0].despite_difference).toBe(true)
    expect(listed()).toEqual([])
  })

  it('a file of two titles goes only by hand, and from both', async () => {
    const both = { ...source('both.mkv', GB), shared: true }
    library = [
      title(1, source('a.mkv', 9 * GB), both),
      title(2, { ...both }, source('b.mkv', 9 * GB), source('c.mkv', 8 * GB)),
    ]
    await openPage()

    await click(find('.doub-btn-accent'))
    expect(asked()).toEqual(['media/c.mkv'])
    await click(find('.mk-confirm-btn-cancel'))

    await click(document.querySelectorAll('.doub-delete-btn')[1])
    expect(find('.mk-confirm-message').textContent).toContain('also listed under another title')
    await accept()
    expect(listed()).toEqual(['b.mkv', 'c.mkv'])
  })

  it('rules that could not be read say so, and are not open to change', async () => {
    let answers = false
    rules = () => {
      if (!answers) throw new TypeError('Failed to fetch')
      return [{ field: 'keep_largest', value: '' }]
    }
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await openPage()
    expect(find('.doub-btn-accent')).toBeNull()
    expect(texts('.doub-notice')).toHaveLength(2) // above the titles, and in the tab of the rules
    expect(find('.rules-list')).toBeNull()

    answers = true
    await click(find('.doub-notice button'))
    expect(find('.doub-notice')).toBeNull()
    expect(find('.rule-sel').value).toBe('keep_largest')
    expect(find('.doub-btn-accent').disabled).toBe(false)
  })

  it('the rules wait for the list of ignored titles', async () => {
    let answers = false
    ignored = () => {
      if (!answers) throw new TypeError('Failed to fetch')
      return [{ key: 'm2_3', title: 'Test Movie 2' }]
    }
    library[1].copies = 3 // one copy out of sight: still the title that was ignored
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await openPage()
    expect(find('.doub-btn-accent').disabled).toBe(true)
    expect(find('.doub-notice').textContent).toContain('duplicates.ignoredUnread')

    answers = true
    await click(find('.doub-notice button'))
    expect(find('.doub-notice')).toBeNull()
    await click(find('.doub-btn-accent'))
    expect(asked()).toEqual(['media/small1.mkv'])
  })
})
