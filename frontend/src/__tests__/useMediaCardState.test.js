import { describe, it, expect, vi, beforeEach } from 'vitest'
import { useMediaCardState } from '@/composables/portal/useMediaCardState'

// Mock i18n + collaborators
vi.mock('vue-i18n', () => ({
  useI18n: () => ({ t: key => key, locale: { value: 'fr' } }),
}))

const mockAvailability = { value: null }
const getAvailability = vi.fn(() => mockAvailability.value)
vi.mock('@/composables/portal/useAvailability', () => ({
  useAvailability: () => ({
    getAvailability: (...asked) => getAvailability(...asked),
  }),
}))

const mockStatus = { value: null }
vi.mock('@/composables/portal/useRequestStatus', () => ({
  useRequestStatus: () => ({
    getStatus: vi.fn(() => mockStatus.value),
  }),
}))

describe('useMediaCardState — availData fallback chain', () => {
  beforeEach(() => {
    mockAvailability.value = null
  })

  it('uses canonical cache when getAvailability returns a populated entry', () => {
    mockAvailability.value = { availability: 'partial', emby_url: '/emby/123', _ts: Date.now() }
    const item = { tmdb_id: 42, emby_url: '/inline-stale', availability: 'full' }
    const { availData } = useMediaCardState({ item })
    expect(availData.value.availability).toBe('partial')
    expect(availData.value.emby_url).toBe('/emby/123')
    // The whole title: its number alone may be that of a movie and of a series.
    expect(getAvailability).toHaveBeenCalledWith(item)
  })

  it('falls back to inline emby_url/availability when cache miss returns null', () => {
    mockAvailability.value = null
    const item = { tmdb_id: 42, emby_url: '/inline', availability: 'full' }
    const { availData } = useMediaCardState({ item })
    expect(availData.value.availability).toBe('full')
    expect(availData.value.emby_url).toBe('/inline')
  })

  it('reads an inline emby_url without availability as fully available', () => {
    const item = { tmdb_id: 42, emby_url: '/inline' }
    const { availData } = useMediaCardState({ item })
    expect(availData.value).toEqual({ emby_url: '/inline', availability: 'full' })
  })

  it('returns null when neither cache nor inline data is present', () => {
    mockAvailability.value = null
    const item = { tmdb_id: 42 }
    const { availData } = useMediaCardState({ item })
    expect(availData.value).toBeNull()
  })

  it('still uses inline fallback when item has no tmdb_id (cache lookup is skipped)', () => {
    mockAvailability.value = { availability: 'full', _ts: Date.now() } // would match if id existed
    const item = { availability: 'full', emby_url: '/inline' }
    const { availData } = useMediaCardState({ item })
    expect(availData.value.availability).toBe('full')
    expect(availData.value.emby_url).toBe('/inline')
  })
})

describe('useMediaCardState — "requested by" tooltip', () => {
  beforeEach(() => {
    mockStatus.value = null
  })

  it('says "you" for a request the viewer just filed', () => {
    mockStatus.value = {
      status: 'pending',
      requested_at: '2026-11-13T10:00:00Z',
      requested_by_self: true,
    }
    const { postitTooltip } = useMediaCardState({ item: { tmdb_id: 12345 } })
    expect(postitTooltip.value).toBe('portal.card.tooltipRequestedByYou')
  })

  it("names the requester from the server's public name otherwise", () => {
    mockStatus.value = {
      status: 'pending',
      requested_at: '2026-11-13T10:00:00Z',
      requested_by: 'Alice',
    }
    const { postitTooltip } = useMediaCardState({ item: { tmdb_id: 12345 } })
    expect(postitTooltip.value).toBe('portal.card.tooltipRequestedBy')
  })

  it('says the date alone when the server gives no name', () => {
    mockStatus.value = { status: 'pending', requested_at: '2026-11-13T10:00:00Z' }
    const { postitTooltip } = useMediaCardState({ item: { tmdb_id: 12345 } })
    expect(postitTooltip.value).toBe('portal.card.tooltipRequestedOn')
  })
})
