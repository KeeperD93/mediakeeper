/** The Library tab of the subtitles: how many titles it says there are, and which page it shows. */
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import { flushPromises, mount } from '@vue/test-utils'

const apiGet = vi.fn()
vi.mock('@/composables/useApi', async original => ({
  ...(await original()),
  useApi: () => ({ apiGet, apiPost: vi.fn() }),
}))

import i18n from '@/i18n'
import SubLibraryPagination from '@/components/subtitles/library/SubLibraryPagination.vue'
import { useSubLibrary } from '@/composables/useSubLibrary'
import { useSubStreamSearch } from '@/composables/useSubStreamSearch'

const film = n => ({ item_id: `${n}`, name: `Test Movie ${n}`, type: 'Movie', subtitle_status: {} })
const page = (count, total, more = {}) => ({
  items: Array.from({ length: count }, (_, n) => film(n)),
  total,
  ...more,
})
const asked = () => apiGet.mock.calls.map(([url]) => new URL(url, 'http://app.test').searchParams)
const waitAndSee = async ms => {
  await vi.advanceTimersByTimeAsync(ms)
  await flushPromises()
}

let mounted
function use(composable) {
  let used
  mounted = mount(
    { setup: () => ((used = composable()), () => null) },
    { global: { plugins: [i18n] } },
  )
  return used
}

beforeEach(() => {
  vi.useFakeTimers()
  apiGet.mockReset()
})
afterEach(() => {
  mounted.unmount()
  vi.useRealTimers()
})

it('an episode kept in two files counts once on the card of its series', async () => {
  const episode = (item_id, season, number) => ({
    item_id,
    type: 'Episode',
    name: `Episode ${number}`,
    series_name: 'Test Series',
    season,
    episode: number,
    subtitle_status: {},
  })
  const items = [
    episode('a', 1, 1),
    episode('b', 1, 2),
    episode('b-bis', 1, 2),
    episode('c', 2, 1),
    episode('x', null, null),
    episode('y', null, null),
  ]
  apiGet.mockResolvedValue({ items, total: 6 })
  const library = use(useSubLibrary)
  await library.loadPage()

  const [series] = library.displayItems.value
  expect(series._episodeCount).toBe(5)
  expect(series._episodes).toHaveLength(6)
})

it('the number of titles is "at least" until the server has counted them all', async () => {
  apiGet
    .mockResolvedValueOnce(page(60, 60, { counting: true }))
    .mockResolvedValueOnce(page(0, 90, { counting: true }))
    .mockResolvedValue(page(0, 121, { counting: false }))
  const library = use(useSubLibrary)
  library.libStatus.value = 'missing'
  await flushPromises()
  const seen = () => [
    library.libraryTotal.value,
    library.libraryTotalAtLeast.value,
    library.totalPages.value,
  ]
  expect(seen()).toEqual([60, true, 1])
  await waitAndSee(2000)
  expect(seen()).toEqual([90, true, 2])
  await waitAndSee(2000)
  expect(seen()).toEqual([121, false, 3])

  await waitAndSee(20000)
  expect(asked().map(one => one.get('limit'))).toEqual(['60', '0', '0'])
  expect(library.libraryItems.value).toHaveLength(60)
})

it('nobody asks on for a server that could not count, nor once the page is left', async () => {
  apiGet.mockResolvedValue(page(5, 5, { counting: false, partial: true }))
  const library = use(useSubLibrary)
  await flushPromises()
  expect(library.libraryTotalAtLeast.value).toBe(true)
  await waitAndSee(20000)
  expect(apiGet).toHaveBeenCalledTimes(1)

  apiGet.mockResolvedValue(page(5, 5, { counting: true }))
  library.loadPage()
  await flushPromises()
  mounted.unmount()
  await waitAndSee(20000)
  expect(apiGet).toHaveBeenCalledTimes(2)
})

it('a late answer never replaces that of the filter chosen since', async () => {
  let answerLate
  apiGet.mockResolvedValueOnce(page(1, 1))
  const library = use(useSubLibrary)
  await flushPromises()

  apiGet.mockReturnValueOnce(new Promise(resolve => (answerLate = resolve)))
  library.libStatus.value = 'missing'
  library.resetLibrary()
  apiGet.mockResolvedValueOnce(page(3, 3))
  library.libStatus.value = 'complete'
  library.resetLibrary()
  await flushPromises()
  answerLate(page(60, 600, { counting: true }))
  await flushPromises()

  expect([library.libraryItems.value.length, library.libraryTotal.value]).toEqual([3, 3])
  expect(library.libLoading.value).toBe(false)
})

it('a page that has no title any more leads to the last one', async () => {
  apiGet.mockResolvedValueOnce(page(60, 121))
  const library = use(useSubLibrary)
  await flushPromises()
  apiGet.mockResolvedValueOnce(page(0, 120)).mockResolvedValueOnce(page(60, 120))
  library.goToPage(3)
  await flushPromises()
  expect(library.currentPage.value).toBe(2)
  expect(library.libraryItems.value).toHaveLength(60)
  expect(asked().map(one => one.get('start'))).toEqual(['0', '120', '60'])
})

it.each([
  [375, 667, 60],
  [2560, 1325, 112],
  [3840, 2160, 200],
])(
  'a screen of %i by %i asks for %i titles, never more than the server gives',
  async (w, h, limit) => {
    vi.stubGlobal('innerWidth', w)
    vi.stubGlobal('innerHeight', h)
    apiGet.mockResolvedValue(page(1, 1))
    use(useSubLibrary)
    await flushPromises()
    vi.unstubAllGlobals()
    expect(asked().map(one => one.get('limit'))).toEqual([`${limit}`])
  },
)

it('the search of the tracks follows its number too, and starts over with another search', async () => {
  const found = { ...film(1), matching_streams: [] }
  const search = use(useSubStreamSearch)
  search.streamQuery.value = 'ac3'
  apiGet
    .mockResolvedValueOnce({ items: [found], total: 1, counting: true })
    .mockResolvedValueOnce({ items: [], total: 2, counting: true })
  await search.doStreamSearch()
  await waitAndSee(2000)
  expect([search.streamTotal.value, search.streamTotalAtLeast.value]).toEqual([2, true])

  search.streamQuery.value = 'dts'
  apiGet.mockResolvedValueOnce({ items: [], total: 0 })
  await search.doStreamSearch()
  await waitAndSee(20000)
  expect([search.streamTotal.value, search.streamTotalAtLeast.value]).toEqual([0, false])
  expect(asked().map(one => [one.get('query'), one.get('limit')])).toEqual([
    ['ac3', '50'],
    ['ac3', '0'],
    ['dts', '50'],
  ])
})

it('the page says it in words', () => {
  mounted = mount(SubLibraryPagination, {
    props: { totalPages: 2, libraryTotal: 90, atLeast: true },
    global: { plugins: [i18n], mocks: { $t: i18n.global.t } },
  })
  const { resultsAtLeast } = i18n.global.messages.value[i18n.global.locale.value].subtitles
  expect(resultsAtLeast).toBeTruthy()
  expect(mounted.text()).toContain(i18n.global.t('subtitles.resultsAtLeast', { n: 90 }, 90))
})
