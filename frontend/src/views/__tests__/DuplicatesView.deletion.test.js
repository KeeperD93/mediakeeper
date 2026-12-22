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
const source = (name, size) => ({ path: `/media/${name}`, name, size_bytes: size, height: 1080 })
const title = (n, ...sources) => ({ id: `m${n}`, title: `Test Movie ${n}`, sources })

let library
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
const listed = () => [...document.querySelectorAll('.doub-filename')].map(el => el.textContent)

async function openPage() {
  const global = { plugins: [i18n] }
  mounted = [MkConfirmDialog, DuplicatesView].map(component =>
    mount(component, { global, attachTo: document.body }),
  )
  await flushPromises()
}

beforeEach(() => {
  i18n.global.locale.value = 'en'
  localStorage.setItem('mk_doublon_rules', JSON.stringify([{ field: 'keep_largest', value: '' }]))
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
      if (route === '') body = library
      else if (route === '/ignored') body = ignored()
      else if (route === '/delete') {
        deletions.push(sent.copies)
        body = { results: sent.copies.map(answer) }
      } else if (route === '/history/add') history.push(...sent.entries)
      else if (route === '/history/stats') body = { total_deleted: 0, total_bytes_freed: 0 }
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
      'Permanently delete 2 files and free 2.0 Go?',
    )
    await click(button('Cancel', find('.mk-confirm-panel')))
    expect(deletions).toEqual([])
    expect(listed()).toHaveLength(4)
  })

  it('once accepted, each copy goes with the version that stays', async () => {
    await openPage()

    await click(find('.doub-btn-accent'))
    await click(button('Delete', find('.mk-confirm-panel')))

    expect(deletions).toEqual([
      [
        { path: '/media/small1.mkv', kept: ['/media/big1.mkv'] },
        { path: '/media/small2.mkv', kept: ['/media/big2.mkv'] },
      ],
    ])
    expect(history.map(entry => entry.filename)).toEqual(['small1.mkv', 'small2.mkv'])
    expect(listed()).toEqual([])
    expect(toasts()).toEqual(['2 file(s) deleted by rules'])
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
      '1 file not deleted. No other version exists on the disk: run the detection again.',
      '1 file(s) deleted by rules',
    ])
  })

  it('an answer that never came stops the deletions there', async () => {
    library = Array.from({ length: 25 }, (_, n) =>
      title(n, source(`big${n}.mkv`, 9 * GB), source(`small${n}.mkv`, GB)),
    )
    answer = () => {
      throw new TypeError('Failed to fetch')
    }
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await openPage()

    await click(find('.doub-btn-accent'))
    await click(button('Delete', find('.mk-confirm-panel')))

    expect(deletions).toHaveLength(1)
    expect(listed()).toHaveLength(50)
    expect(toasts()).toEqual(['25 files not deleted. Try again in a moment.'])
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
    await click(button('Delete', find('.mk-confirm-panel')))
    expect(deletions.flat().map(copy => copy.path)).toEqual(['/media/small1.mkv'])
  })

  it('the rules button waits when no file matches', async () => {
    localStorage.setItem('mk_doublon_rules', JSON.stringify([]))
    await openPage()
    expect(find('.doub-btn-accent')).toBeNull()

    mounted.forEach(wrapper => wrapper.unmount())
    localStorage.setItem('mk_doublon_rules', JSON.stringify([{ field: 'keep_largest' }]))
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

    expect(deletions).toEqual([[{ path: '/media/b.mkv', kept: ['/media/a.mkv', '/media/c.mkv'] }]])
    expect(listed()).toEqual(['a.mkv', 'c.mkv'])
  })

  it('keeping one version vouches with that one only', async () => {
    library = [title(1, source('a.mkv', 3 * GB), source('b.mkv', 2 * GB), source('c.mkv', GB))]
    await openPage()

    await click([...document.querySelectorAll('.doub-keep-btn')][2])
    await click(find('.mk-confirm-btn-confirm'))

    expect(deletions).toEqual([
      [
        { path: '/media/a.mkv', kept: ['/media/c.mkv'] },
        { path: '/media/b.mkv', kept: ['/media/c.mkv'] },
      ],
    ])
    expect(listed()).toEqual([])
  })
})
