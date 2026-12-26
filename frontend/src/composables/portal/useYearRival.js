import { ref } from 'vue'
import { useApi } from '@/composables/useApi'

const RIVAL_URL = '/api/portal/year-in-review/rival'
// Whoever it was went private, or left, since the page was opened, and nobody comes next.
const NOBODY = 'rival_not_found'

/** The rival of a year, asked for when the member wants to know and never before. */
export function useYearRival() {
  const { apiGet } = useApi()
  const rival = ref(null)
  const asking = ref(false)
  const gone = ref(false)
  const failed = ref(false)

  /** Whether there is somebody to show. */
  async function reveal(year) {
    if (asking.value || rival.value) return !!rival.value
    asking.value = true
    failed.value = false
    try {
      rival.value = await apiGet(`${RIVAL_URL}?year=${year}`)
    } catch (error) {
      gone.value = error?.message === NOBODY
      failed.value = !gone.value
      if (failed.value) console.error('[useYearRival.reveal]', error)
    } finally {
      asking.value = false
    }
    return !!rival.value
  }

  return { rival, asking, gone, failed, reveal }
}
