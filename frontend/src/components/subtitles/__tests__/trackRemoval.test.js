/**
 * Removing tracks: the server gets the tracks as shown, and the list is read
 * again before the next removal, since every track after a removed one takes
 * another number.
 */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import { QUEUED_PROMPT_GUARD_MS } from '@/composables/useConfirm'
import i18n from '@/i18n'
import { useToast } from '@/composables/useToast'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'
import SubItemOverlay from '@/components/subtitles/SubItemOverlay.vue'
import SubSearchTab from '@/components/subtitles/SubSearchTab.vue'
import SubSeriesOverlay from '@/components/subtitles/SubSeriesOverlay.vue'

const track = (type, language, title = '') => ({ type, language, title, codec: 'AAC' })
const MOVIE = [
  track('video', ''),
  track('audio', 'eng'),
  track('audio', 'ger'),
  track('audio', 'fre', 'Commentary'),
  track('subtitle', 'eng'),
]

let files
let removals
let refusal
let regions
let unreadable
let noAnswer
let mounted

const numbered = tracks => tracks.map((t, index) => ({ ...t, index }))
const held = id => files[id].tracks.map(t => `${t.type} ${t.language}`.trim())
const existing = id => ({
  streams: numbered(files[id].tracks).filter(t => t.type === 'subtitle'),
  audio_streams: numbered(files[id].tracks).filter(t => t.type === 'audio'),
  file_size: files[id].size,
  file_path: `/media/${id}.mkv`,
})

// The media server knows the files as they were when the page opened.
function search() {
  const items = Object.entries(files).map(([id, file]) => ({
    item_id: id,
    name: `Test Movie ${id}`,
    type: 'Movie',
    file_size: file.size,
    matching_streams: [
      ...numbered(file.tracks)
        .filter(t => t.type === 'audio')
        .map(t => ({ ...t, title: t.title || `${t.language} label`, track_title: t.title })),
      {
        index: 9,
        type: 'subtitle',
        language: 'fre',
        title: 'File',
        codec: 'srt',
        is_external: true,
      },
    ],
  }))
  return { items, total: items.length }
}

function remove({ item_id: id, file_size: size, streams }, accepted) {
  if (regions[id] && !accepted)
    return { item_id: id, error: 'remux_region_lost', regions: regions[id] }
  removals.push({ id, size, streams })
  if (refusal) return { item_id: id, error: refusal }
  files[id].tracks = files[id].tracks.filter((_, i) => !streams.some(s => s.index === i))
  files[id].size -= streams.length
  const backup = { file_name: `.${id}.rollback-${removals.length}.mkv`, kept_days: 30 }
  return { item_id: id, success: true, removed_count: streams.length, backup }
}

const all = selector => [...document.querySelectorAll(selector)]
const click = async element => {
  element.click()
  await flushPromises()
}
const accept = () => click(document.querySelector('.mk-confirm-btn-confirm'))
const toasts = () => useToast().toasts.value.map(toast => toast.message)
const rowOf = text => all('.ss-stream-row, .sd-sub-row').find(r => r.textContent.includes(text))
const show = (component, props = {}) => {
  const options = { props, global: { plugins: [i18n] }, attachTo: document.body }
  mounted.push(mount(component, options))
  return flushPromises()
}

async function openSearch() {
  await show(SubSearchTab)
  await click(all('.ss-mode-btn')[1])
  const input = document.querySelector('.sub-search-input')
  input.value = 'a'
  input.dispatchEvent(new Event('input'))
  await flushPromises()
  await click(document.querySelector('.sub-search-go'))
}

beforeEach(async () => {
  i18n.global.locale.value = 'en'
  files = { m1: { size: 1000, tracks: [...MOVIE] } }
  removals = []
  refusal = null
  regions = {}
  unreadable = false
  noAnswer = false
  mounted = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options) => {
      const route = String(url).replace('/api/subtitles/', '').split('?')[0]
      let body = {}
      if (route === 'search-streams') body = search()
      else if (route === 'batch-remove-streams')
        if (noAnswer) return new Response('<html>504</html>', { status: 504 })
        else {
          const { operations, accept_region_loss: accepted } = JSON.parse(options.body)
          body = { results: operations.map(one => remove(one, accepted)) }
        }
      else if (route.startsWith('existing/'))
        if (unreadable) throw new TypeError('Failed to fetch')
        else body = existing(route.replace('existing/', ''))
      return new Response(JSON.stringify(body))
    }),
  )
  await show(MkConfirmDialog)
})
afterEach(() => {
  mounted.forEach(wrapper => wrapper.unmount())
  const { toasts: shown, removeToast } = useToast()
  shown.value.forEach(toast => removeToast(toast.id))
  vi.unstubAllGlobals()
})

describe('track search', () => {
  it('one track then another: the second goes with its new number', async () => {
    await openSearch()

    await click(rowOf('ENG').querySelector('.ss-del-btn'))
    expect(removals).toEqual([])
    await accept()
    await click(rowOf('GER').querySelector('.ss-del-btn'))
    await accept()

    expect(removals).toEqual([
      {
        id: 'm1',
        size: 1000,
        streams: [{ index: 1, type: 'audio', language: 'eng', title: '' }],
      },
      { id: 'm1', size: 999, streams: [{ index: 1, type: 'audio', language: 'ger', title: '' }] },
    ])
    expect(held('m1')).toEqual(['video', 'audio fre', 'subtitle eng'])
    expect(all('.ss-stream-row')).toHaveLength(2)
    // Both copies stay named on screen.
    expect(all('.sub-backup-list li').map(li => li.textContent)).toEqual([
      '.m1.rollback-1.mkv',
      '.m1.rollback-2.mkv',
    ])
  })

  it('the selection of a file goes in one operation, external subtitles left out', async () => {
    files.m2 = { size: 500, tracks: [...MOVIE] }
    await openSearch()
    expect(rowOf('File').querySelector('button, input')).toBeNull()

    await click(document.querySelector('.ss-select-all input'))
    await click(document.querySelector('.ss-batch-del'))
    await accept()

    expect(removals.map(r => [r.id, r.size, r.streams.map(s => s.index)])).toEqual([
      ['m1', 1000, [1, 2, 3]],
      ['m2', 500, [1, 2, 3]],
    ])
    expect(removals[0].streams[2].title).toBe('Commentary')
    expect(held('m1')).toEqual(['video', 'subtitle eng'])
    expect(toasts()).toContain('6 track(s) removed')
    expect(document.querySelector('.ss-batch-del')).toBeNull()
  })

  it('asks before the other tracks lose the country of their language, then goes on', async () => {
    regions = { m1: ['fr-FR', 'en-US'] }
    await openSearch()

    await click(rowOf('ENG').querySelector('.ss-del-btn'))
    await accept()

    const question = document.querySelector('[role="dialog"], [role="alertdialog"]').textContent
    expect(question).toContain('French (France), American English')
    expect(question).toContain('Remove anyway')
    expect(removals).toEqual([])
    expect(held('m1')).toHaveLength(MOVIE.length)

    // The second click of a double click answers nothing: this one comes later.
    await new Promise(resolve => setTimeout(resolve, QUEUED_PROMPT_GUARD_MS + 20))
    await accept()
    await vi.waitFor(() => expect(toasts()).toContain('1 track(s) removed'))
    expect(removals).toHaveLength(1)
    expect(held('m1')).toHaveLength(MOVIE.length - 1)
  })

  it('leaves the file as it is when that is refused, and calls it no failure', async () => {
    regions = { m1: ['fr-CA'] }
    await openSearch()

    await click(rowOf('ENG').querySelector('.ss-del-btn'))
    await accept()
    await click(document.querySelector('.mk-confirm-btn-cancel'))

    expect(removals).toEqual([])
    expect(held('m1')).toHaveLength(MOVIE.length)
    expect(toasts().join()).not.toContain('left as it was')
    expect(rowOf('ENG')).toBeTruthy()
  })

  it('tells apart the files of one removal, whichever was held back', async () => {
    files.m2 = { size: 2000, tracks: [...MOVIE] }
    regions = { m1: ['fr-CA'] }
    await openSearch()
    for (const row of all('.ss-stream-row').filter(one => one.textContent.includes('ENG')))
      await click(row.querySelector('input'))
    const listed = id =>
      all('.ss-stream-item')
        .find(card => card.textContent.includes(`Test Movie ${id}`))
        .querySelectorAll('.ss-stream-row').length
    const [first, second] = [listed('m1'), listed('m2')]

    await click(document.querySelector('.ss-batch-del'))
    await accept()
    await click(document.querySelector('.mk-confirm-btn-cancel'))

    // The second film lost its tracks, on the screen too; the first one kept its own.
    expect(removals.map(one => one.id)).toEqual(['m2'])
    expect(held('m1')).toHaveLength(MOVIE.length)
    expect(held('m2')).toHaveLength(MOVIE.length - removals[0].streams.length)
    await vi.waitFor(() => expect(listed('m2')).toBe(second - removals[0].streams.length))
    expect(listed('m1')).toBe(first)
  })

  it('a refusal says why and leaves the track listed and selected', async () => {
    refusal = 'file_changed'
    await openSearch()
    await click(rowOf('ENG').querySelector('input'))

    await click(document.querySelector('.ss-batch-del'))
    await accept()

    expect(toasts()).toContain(
      '1 file left as it was. The file has changed since its tracks were shown: open the title again from the library.',
    )
    expect(rowOf('ENG').querySelector('input').checked).toBe(true)
    expect(document.querySelector('.sub-backup-notice')).toBeNull()
  })

  it('tracks that cannot be read again are no longer offered', async () => {
    await openSearch()
    unreadable = true

    await click(rowOf('ENG').querySelector('.ss-del-btn'))
    await accept()

    expect(held('m1')).toHaveLength(4)
    expect(all('.ss-stream-row')).toHaveLength(1)
    expect(all('.ss-del-btn')).toHaveLength(0)
  })
})

describe('track lists of a title', () => {
  it('the checked tracks of a movie go together, and the copy kept is named', async () => {
    await show(SubItemOverlay, {
      visible: true,
      item: { item_id: 'm1', name: 'Test Movie', type: 'Movie' },
    })

    await click(rowOf('GER').querySelector('input'))
    await click(rowOf('Commentary').querySelector('input'))
    await click(document.querySelector('.sd-batch-del'))
    await accept()

    expect(removals).toEqual([
      {
        id: 'm1',
        size: 1000,
        streams: [
          { index: 2, type: 'audio', language: 'ger', title: '' },
          { index: 3, type: 'audio', language: 'fre', title: 'Commentary' },
        ],
      },
    ])
    const notice = document.querySelector('.sub-backup-notice').textContent
    expect(notice).toContain('"days":30')
    expect(notice).toContain('.m1.rollback-1.mkv')
    // The list was read again: nothing stays selected by its former number.
    expect(all('.sd-sub-row')).toHaveLength(2)
    expect(all('.sd-sub-check:checked')).toHaveLength(0)
  })

  it('an answer that never came does not say that nothing was done', async () => {
    noAnswer = true
    vi.spyOn(console, 'error').mockImplementation(() => {})
    await show(SubItemOverlay, {
      visible: true,
      item: { item_id: 'm1', name: 'Test Movie', type: 'Movie' },
    })
    files.m1.tracks = files.m1.tracks.filter(t => t.language !== 'ger') // the removal went on

    await click(rowOf('GER').querySelector('input'))
    await click(document.querySelector('.sd-batch-del'))
    await accept()

    expect(toasts().at(-1)).toContain('the removal may still be running')
    // The tracks were read again.
    expect(rowOf('GER')).toBeUndefined()
    expect(all('.sd-sub-check:checked')).toHaveLength(0)
  })

  it('the tracks of an episode left for another never show under it', async () => {
    files = {
      e1: { size: 100, tracks: [track('video', ''), track('audio', 'jpn')] },
      e2: { size: 200, tracks: [track('video', ''), track('audio', 'fre')] },
    }
    const answer = fetch.getMockImplementation()
    let answerFirst
    fetch.mockImplementation(async (url, options) => {
      if (String(url).endsWith('existing/e1')) await new Promise(resolve => (answerFirst = resolve))
      return answer(url, options)
    })
    const episode = n => ({ item_id: `e${n}`, name: `Episode ${n}`, season: 1, episode: n })
    await show(SubSeriesOverlay, {
      visible: true,
      seriesName: 'Test Show',
      episodes: [episode(1), episode(2)],
    })
    await click(document.querySelector('.so-season-header'))

    await click(all('.so-ep-row')[0])
    await click(all('.so-ep-row')[1])
    answerFirst()
    await flushPromises()
    await click(rowOf('FRE').querySelector('input'))
    await click(document.querySelector('.sd-batch-del'))
    await accept()

    expect(rowOf('JPN')).toBeUndefined()
    expect(removals.map(r => [r.id, r.size, r.streams[0].language])).toEqual([['e2', 200, 'fre']])
  })
})
