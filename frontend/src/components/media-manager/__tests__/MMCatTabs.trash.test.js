// Before a media folder is removed from the settings: what its trash still holds is said, since nothing
// will show nor empty it afterwards.
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'
import MMCatTabs from '@/components/media-manager/MMCatTabs.vue'
import { CATS } from '@/composables/useMediaManager'

let trash
let removed
let mounted
const find = selector => document.querySelector(selector)

beforeEach(async () => {
  i18n.global.locale.value = 'en'
  removed = []
  CATS.value = ['films', 'series'].map(key => ({ key, label: key, path: `/media/${key}` }))
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, { method } = {}) => {
      if (method === 'DELETE') removed.push(String(url).split('/').pop())
      const body = url === '/api/duplicates/trash' ? trash() : { categories: CATS.value }
      return new Response(JSON.stringify(body))
    }),
  )
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  )
  const global = { plugins: [i18n] }
  mounted = [MkConfirmDialog, MMCatTabs].map(one => mount(one, { global, attachTo: document.body }))
  await flushPromises()
})
afterEach(() => {
  mounted.forEach(wrapper => wrapper.unmount())
  CATS.value = []
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

async function askToRemove(label) {
  const tab = [...document.querySelectorAll('.mm-tab')].find(
    one => one.textContent.trim() === label,
  )
  tab.dispatchEvent(new MouseEvent('contextmenu', { bubbles: true }))
  await flushPromises()
  find('.mm-cat-ctx-btn').click()
  await flushPromises()
}

it.each([
  ['films', [], 'Its trash still holds 2 files deleted from Duplicates'],
  ['series', [], ''],
  ['series', ['other'], ''],
  ['series', ['other', 'series'], 'The trash of this folder could not be read'],
])('the question about %s says what its trash holds', async (label, silent, said) => {
  trash = () => ({
    items: ['films', 'films', 'other'].map(key => ({ media_folder: `/media/${key}` })),
    silent: silent.map(key => ({ name: key, media_folder: `/media/${key}` })),
  })

  await askToRemove(label)

  const detail = find('.mk-confirm-detail')?.textContent ?? ''
  if (said) expect(detail).toContain(said)
  else expect(detail.trim()).toBe('')
  find('.mk-confirm-btn-confirm').click()
  await flushPromises()
  expect(removed).toEqual([label])
})

it('a trash that cannot be read is told of, and holds nothing back', async () => {
  vi.spyOn(console, 'error').mockImplementation(() => {})
  trash = () => {
    throw new TypeError('Failed to fetch')
  }

  await askToRemove('films')
  expect(find('.mk-confirm-detail').textContent).toContain('could not be read')
  find('.mk-confirm-btn-confirm').click()
  await flushPromises()

  expect(removed).toEqual(['films'])
})
