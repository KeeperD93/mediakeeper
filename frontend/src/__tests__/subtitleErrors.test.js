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
import { useSubItemOverlay } from '@/components/subtitles/useSubItemOverlay'
import { useEpisodeSubDetail } from '@/composables/useEpisodeSubDetail'
import { useSubLibraryItem } from '@/composables/useSubLibraryItem'
import { TOAST_TYPE } from '@/constants/toast'

const NOT_FOUND = i18n.global.t('common.apiError.local_file_not_found')
const item = { item_id: '1', name: 'Test Movie', type: 'Movie', file_path: '/data/Test Movie.mkv' }

const SEARCHES = {
  'from the library': () => {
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
    return useSubLibraryItem(state).searchForItem(item)
  },
  'from the overlay of a title': () => useSubItemOverlay({ item }, vi.fn()).searchItem(),
  'from an episode': async () => {
    const detail = useEpisodeSubDetail({ seriesNameRef: ref('Test Show') })
    detail.selectedEp.value = item
    await detail.searchEp()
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

  it('a batch counts its failures by reason', async () => {
    const failed = ['local_file_not_found', 'download_failed', 'local_file_not_found']
    apiGet.mockResolvedValue({
      running: false,
      current: 3,
      total: 3,
      completed: [],
      failed: failed.map(error => ({ error })),
    })
    const batch = mount(SubBatchProgress, { global: { plugins: [i18n] } })
    await flushPromises()

    expect(batch.findAll('.stat-err').map(line => line.text())).toEqual([
      `2 × ${NOT_FOUND}`,
      `1 × ${i18n.global.t('common.apiError.download_failed')}`,
    ])
  })
})
