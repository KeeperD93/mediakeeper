/** Pinning a trophy changes the profile alone: the rest of the session stays. */
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'

const apiPost = vi.fn()
vi.mock('vue-i18n', async importOriginal => ({
  ...(await importOriginal()),
  useI18n: () => ({ t: key => key, te: () => true }),
}))
vi.mock('@/composables/useApi', () => ({
  fetchApiResponse: vi.fn(),
  useApi: () => ({ apiPost, apiPut: vi.fn(), loading: { value: false }, error: { value: null } }),
}))

import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useTrophyDisplay } from '@/composables/portal/useTrophyDisplay'

beforeEach(() => {
  apiPost.mockReset().mockResolvedValue({ ok: true })
  usePortalAuth().setPortalAuth(
    { display_name: 'Alice', selected_badges: ['first_steps'] },
    3,
    { feedback_enabled: true },
    { enabled: true },
  )
})

describe('useTrophyDisplay, pinning', () => {
  it('keeps the news count, the instance options and the Privacy tab', async () => {
    const auth = usePortalAuth()
    const { togglePin, isPinned } = useTrophyDisplay(ref({ items: [] }), auth.profile)

    await togglePin({ id: 'movie_buff_1' })

    expect(isPinned('movie_buff_1')).toBe(true)
    expect(isPinned('first_steps')).toBe(true)
    expect(auth.unreadNewsCount.value).toBe(3)
    expect(auth.ui.value.feedback_enabled).toBe(true)
    expect(auth.gdpr.value?.enabled).toBe(true)
  })
})
