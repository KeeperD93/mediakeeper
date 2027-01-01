/** The rows under a title: what else its director, its first actor and its saga have. */
import { describe, expect, it, vi } from 'vitest'

const apiGet = vi.hoisted(() => vi.fn())
vi.mock('@/composables/useApi', () => ({ useApi: () => ({ apiGet }) }))

import { useDetailExtras } from '@/composables/portal/useDetailExtras'

describe('useDetailExtras', () => {
  it('leaves out the title itself, not a series that bears its number', async () => {
    const movie = { tmdb_id: 42, media_type: 'movie', title: 'Test Movie' }
    const series = { tmdb_id: 42, media_type: 'tv', title: 'Test Show' }
    apiGet.mockResolvedValue({ items: [{ ...movie }, series] })
    const { directorFilmo, actorFilmo, collection, load } = useDetailExtras()

    await load({ ...movie, directors: [{ id: 1 }], cast: [{ id: 2 }], collection: { id: 3 } })

    for (const row of [directorFilmo, actorFilmo, collection]) {
      expect(row.value.items).toEqual([series])
    }
  })
})
