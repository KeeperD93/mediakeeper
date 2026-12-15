import { useApi } from '@/composables/useApi'

const BASE = '/api/portal/admin/streak-pauses'

/**
 * Calls behind the pause days of the day streaks (portal admin).
 *
 * Each one answers the periods left, the latest first: the screen shows what the
 * server holds instead of guessing how a declaration merged with its neighbours.
 */
export function useStreakPauses() {
  const { apiGet, apiPost, apiDelete } = useApi()

  return {
    listPauses: async () => (await apiGet(BASE))?.pauses || [],
    addPause: async (start, end) => (await apiPost(BASE, { start, end }))?.pauses || [],
    removePause: async start => (await apiDelete(`${BASE}/${start}`))?.pauses || [],
  }
}
