/** Subtitles: what cannot be done says why, a file the server does not find first of all. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'
import { ref } from 'vue'

const apiGet = vi.fn()
const apiPost = vi.fn()
const showToast = vi.fn()
vi.mock('@/composables/useApi', async original => ({
  ...(await original()),
  useApi: () => ({ apiGet, apiPost }),
}))
vi.mock('@/composables/useToast', () => ({ useToast: () => ({ showToast }) }))

import i18n from '@/i18n'
import SubBatchProgress from '@/components/subtitles/SubBatchProgress.vue'
import SubComparatorModal from '@/components/subtitles/SubComparatorModal.vue'
import { useSubItemOverlay } from '@/components/subtitles/useSubItemOverlay'
import { useEpisodeSubDetail } from '@/composables/useEpisodeSubDetail'
import { useSubLibraryItem } from '@/composables/useSubLibraryItem'
import { TOAST_TYPE } from '@/constants/toast'

const NOT_FOUND = i18n.global.t('common.apiError.local_file_not_found')
const DOWNLOAD_FAILED = i18n.global.t('common.apiError.download_failed')
const item = { item_id: '1', name: 'Test Movie', type: 'Movie', file_path: '/data/Test Movie.mkv' }

function libraryItem() {
  const state = Object.fromEntries(
    [
      'expandedId',
      'itemSubs',
      'itemAudio',
      'itemFilePath',
      'itemResults',
      'itemSearching',
      'downloading',
      'lastDownloadResult',
    ].map(name => [name, ref(null)]),
  )
  return useSubLibraryItem(state)
}

const SEARCHES = {
  'from the library': () => libraryItem().searchForItem(item),
  'from the overlay of a title': () => useSubItemOverlay({ item }, vi.fn()).searchItem(),
  'from an episode': async () => {
    const detail = useEpisodeSubDetail({ seriesNameRef: ref('Test Show') })
    detail.selectedEp.value = item
    await detail.searchEp()
  },
}

const DOWNLOADS = {
  'from the library': () => libraryItem().downloadForItem({ file_id: 7 }, item),
  'from the overlay of a title': () =>
    useSubItemOverlay({ item }, vi.fn()).downloadItem({ file_id: 7 }),
  'from an episode': async () => {
    const detail = useEpisodeSubDetail({ seriesNameRef: ref('Test Show') })
    detail.selectedEp.value = item
    await detail.downloadEp({ file_id: 7 })
  },
}

function inComponent(run) {
  return mount(
    {
      setup() {
        run()
        return () => null
      },
    },
    { global: { plugins: [i18n] } },
  )
}

describe('subtitles — a refusal and its reason', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    apiGet.mockResolvedValue({ streams: [], audio_streams: [], file_path: '' })
  })

  it.each(Object.entries(SEARCHES))('a search %s names the reason', async (_, search) => {
    apiPost.mockRejectedValue(new Error('local_file_not_found'))
    inComponent(search)
    await flushPromises()

    expect(showToast.mock.calls).toEqual([[NOT_FOUND, TOAST_TYPE.ERR]])
  })

  it.each(Object.entries(DOWNLOADS))('a download %s shows no code', async (_, download) => {
    apiPost.mockResolvedValue({ error: 'download_request_failed_429' })
    inComponent(download)
    await flushPromises()

    expect(showToast.mock.calls).toEqual([[DOWNLOAD_FAILED, TOAST_TYPE.ERR]])
  })

  it.each([
    ['quota_exhausted', 'common.apiError.quota_exhausted'],
    ['download_request_failed_429', 'common.apiError.download_failed'],
  ])('a comparison that fails on %s says why', async (detail, text) => {
    apiPost.mockResolvedValue({ error: 'download_failed_a', detail })
    const file = { file_id: 7, file_name: 'Test Movie.srt' }
    const modal = mount(SubComparatorModal, {
      props: { visible: true, fileA: file, fileB: file },
      global: { plugins: [i18n], stubs: { teleport: true } },
    })
    await modal.findAll('button').at(-1).trigger('click')
    await flushPromises()

    expect(modal.find('.sub-cmp-error').text()).toBe(i18n.global.t(text))
  })

  it('a batch counts its failures by reason', async () => {
    const failed = [
      'local_file_not_found',
      'download_failed',
      'local_file_not_found',
      'download_request_failed_429', // Nothing words these two.
      'download_failed_404',
    ]
    apiGet.mockResolvedValue({
      running: false,
      current: 5,
      total: 5,
      completed: [],
      failed: failed.map(error => ({ error })),
    })
    const batch = mount(SubBatchProgress, { global: { plugins: [i18n] } })
    await flushPromises()

    expect(batch.findAll('.stat-err').map(line => line.text())).toEqual([
      `2 × ${NOT_FOUND}`,
      `3 × ${DOWNLOAD_FAILED}`,
    ])
  })
})
