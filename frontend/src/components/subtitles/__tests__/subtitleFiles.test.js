/** The subtitle files beside a video: none is replaced or deleted without a question. */
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { mount, flushPromises } from '@vue/test-utils'
import i18n from '@/i18n'
import { useToast } from '@/composables/useToast'
import MkConfirmDialog from '@/components/common/MkConfirmDialog.vue'
import SubItemOverlay from '@/components/subtitles/SubItemOverlay.vue'
import SubSeriesOverlay from '@/components/subtitles/SubSeriesOverlay.vue'

const external = language => ({
  index: -1,
  type: 'subtitle',
  language,
  title: `movie.${language}.srt`,
  codec: 'SRT',
  is_external: true,
  path: `/media/movie.${language}.srt`,
})
const FOUND = { file_id: 7, file_name: 'Test.Movie.srt', language: 'fr', download_count: 12 }

let sent
let answers
let mounted

const all = selector => [...document.querySelectorAll(selector)]
const click = async element => {
  element.click()
  await flushPromises()
}
const answer = choice => click(document.querySelector(`.mk-confirm-btn-${choice}`))
const question = () => document.querySelector('.mk-confirm-message')?.textContent.trim()
const toasts = () => useToast().toasts.value.map(toast => toast.message)
const rows = () => all('.sd-sub-title').map(el => el.textContent)

beforeEach(async () => {
  i18n.global.locale.value = 'en'
  sent = []
  answers = {}
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url, options) => {
      const route = String(url).replace('/api/subtitles/', '')
      let body = {}
      if (route.startsWith('existing/'))
        body = {
          streams: ['fr', 'es'].map(external),
          file_path: '/media/movie.mkv',
          file_size: 9,
          media_duration_sec: 3600,
        }
      else if (route === 'search') body = { results: [FOUND] }
      else if (route in answers) {
        const request = JSON.parse(options.body)
        sent.push(request)
        body = answers[route](request)
      }
      return new Response(JSON.stringify(body))
    }),
  )
  const item = { item_id: 'm1', name: 'Test Movie', type: 'Movie' }
  mounted = [
    [MkConfirmDialog, {}],
    [SubItemOverlay, { visible: true, item }],
  ].map(([component, props]) =>
    mount(component, { props, global: { plugins: [i18n] }, attachTo: document.body }),
  )
  await flushPromises()
})
afterEach(() => {
  mounted.forEach(wrapper => wrapper.unmount())
  const { toasts: shown, removeToast } = useToast()
  shown.value.forEach(toast => removeToast(toast.id))
  vi.unstubAllGlobals()
})

describe('downloading over a subtitle already there', () => {
  beforeEach(async () => {
    answers.download = ({ overwrite }) =>
      overwrite ? { success: true, path: '/media/movie.fr.srt' } : { error: 'subtitle_exists' }
    await click(document.querySelector('.si-search-btn'))
    await click(document.querySelector('.sub-os-dl-btn'))
  })

  it('asks, and keeps the file when refused', async () => {
    expect(question()).toBe('A file already has this name: movie.fr.srt. Its content will be lost.')

    await answer('cancel')

    expect(sent.map(body => body.overwrite)).toEqual([undefined])
    expect(toasts()).toEqual([])
    expect(document.querySelector('.sub-os-dl-btn').disabled).toBe(false)
  })

  it('replaces it once accepted', async () => {
    await answer('confirm')

    expect(sent.map(body => body.overwrite)).toEqual([undefined, true])
    expect(sent[1].destination).toBe('/media/movie.fr.srt')
    expect(toasts()).toEqual(['Subtitle downloaded'])
  })
})

it('a downloaded subtitle out of step with the video says so, with its correction', async () => {
  const desync = { desynced: true, delta_sec: 3, srt_duration_sec: 63, media_duration_sec: 60 }
  answers.download = () => ({ success: true, path: '/media/movie.fr.srt', desync })

  await click(document.querySelector('.si-search-btn'))
  await click(document.querySelector('.sub-os-dl-btn'))

  expect(document.querySelector('.sub-desync-banner').textContent).toContain('+3s')
  expect(document.querySelector('.si-shift-bar')).not.toBeNull()
})

it('a subtitle for an episode is compared with the length of that episode', async () => {
  answers.download = () => ({ success: true, path: '/media/movie.fr.srt' })
  mounted[1].unmount()
  mounted[1] = mount(SubSeriesOverlay, {
    props: {
      visible: true,
      seriesName: 'Test Show',
      episodes: [{ item_id: 'e1', name: 'Pilot', season: 1, episode: 1 }],
    },
    global: { plugins: [i18n] },
    attachTo: document.body,
  })
  await click(document.querySelector('.so-season-header'))
  await click(document.querySelector('.so-ep-row'))

  await click(document.querySelector('.so-search-btn'))
  await click(document.querySelector('.sub-os-dl-btn'))

  expect(sent[0]).toMatchObject({ item_id: 'e1', media_duration_sec: 3600 })
})

describe('deleting an external subtitle', () => {
  it('asks first, then takes only that one off the list', async () => {
    answers.delete = () => ({ success: true })

    await click(all('.sd-sub-del')[0])
    expect(question()).toBe('Delete the file movie.fr.srt?')
    await answer('cancel')
    expect(sent).toEqual([])

    await click(all('.sd-sub-del')[0])
    await answer('confirm')
    expect(sent).toEqual([{ path: '/media/movie.fr.srt' }])
    expect(rows()).toEqual(['movie.es.srt'])
  })

  it('a failure says why and leaves it listed', async () => {
    answers.delete = () => ({ error: 'delete_failed' })

    await click(all('.sd-sub-del')[0])
    await answer('confirm')

    expect(toasts()).toEqual(['The deletion failed: check the access rights.'])
    expect(rows()).toEqual(['movie.fr.srt', 'movie.es.srt'])
  })
})
