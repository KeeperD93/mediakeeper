/** The year of a member, as the page asks for it. */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const h = vi.hoisted(() => ({ apiGet: vi.fn() }))
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet: h.apiGet }) }))

import { useYearInReview } from '@/composables/portal/useYearInReview'

const URL = '/api/portal/year-in-review'
const answer = year => ({ years: [2026, 2025], year })

let page
const state = () => ({
  year: page.review.value?.year ?? null,
  years: page.years.value,
  loading: page.loading.value,
  failed: page.failed.value,
  missing: page.missing.value,
})

beforeEach(() => {
  h.apiGet.mockReset()
  vi.spyOn(console, 'error').mockImplementation(() => {})
  page = useYearInReview()
})

describe('useYearInReview', () => {
  it('lets the server choose the year, or asks for one', async () => {
    h.apiGet.mockResolvedValueOnce(answer(2026)).mockResolvedValueOnce(answer(2025))

    await page.load()
    expect(state()).toMatchObject({ year: 2026, years: [2026, 2025], loading: false })
    await page.load('2025')
    expect(state()).toMatchObject({ year: 2025, loading: false })

    expect(h.apiGet.mock.calls).toEqual([[URL], [`${URL}?year=2025`]])
  })

  it('says a member who never watched anything has no year', async () => {
    h.apiGet.mockResolvedValue({ years: [], year: null })

    await page.load()

    expect(state()).toEqual({
      year: null,
      years: [],
      loading: false,
      failed: false,
      missing: false,
    })
  })

  it.each(['year_not_found', 'validation_failed'])(
    'says there is nothing to tell of the year asked for: %s',
    async code => {
      h.apiGet.mockResolvedValueOnce(answer(2026)).mockRejectedValueOnce(new Error(code))
      await page.load()

      await page.load('2019')

      // The other years stay at hand.
      expect(state()).toMatchObject({
        year: null,
        years: [2026, 2025],
        missing: true,
        failed: false,
      })
      expect(console.error).not.toHaveBeenCalled()
    },
  )

  it('tells a failure from a year that does not exist, and starts afresh', async () => {
    h.apiGet.mockRejectedValueOnce(new Error('http_500')).mockResolvedValueOnce(answer(2026))

    await page.load()
    expect(state()).toMatchObject({ year: null, missing: false, failed: true, loading: false })
    expect(console.error).toHaveBeenCalledOnce()

    await page.load()
    expect(state()).toMatchObject({ year: 2026, failed: false })
  })

  it('shows the last year asked for, whichever answer comes first', async () => {
    const late = Promise.withResolvers()
    h.apiGet.mockReturnValueOnce(late.promise).mockResolvedValueOnce(answer(2025))

    const first = page.load('2026')
    await page.load('2025')
    late.resolve(answer(2026))
    await first

    expect(state()).toMatchObject({ year: 2025, loading: false })
  })
})
