import { ref } from 'vue'
import { useApi } from '@/composables/useApi'

const YEAR_URL = '/api/portal/year-in-review'
// A year with nothing of theirs in it, and what is no year: the page says the same of both.
const NO_SUCH_YEAR = ['year_not_found', 'validation_failed']

/**
 * The member's own year in figures. `years` are those they can look back on, latest first,
 * and stays while another one loads; `missing` says there is nothing to tell of the one asked.
 */
export function useYearInReview() {
  const { apiGet } = useApi()
  const review = ref(null)
  const years = ref([])
  const loading = ref(true)
  const failed = ref(false)
  const missing = ref(false)
  let turn = 0
  // The year the server chose, when none was asked for.
  let opened = null

  /** Without a `year`, the one the server opens on. The one already there is not asked for again. */
  async function load(year) {
    const shown = !loading.value && review.value?.year
    if (shown && shown === (year ? Number(year) : opened)) return
    const mine = ++turn
    loading.value = true
    failed.value = false
    missing.value = false
    let answer = null
    let error = null
    try {
      answer = await apiGet(year ? `${YEAR_URL}?year=${encodeURIComponent(year)}` : YEAR_URL)
    } catch (e) {
      error = e
    }
    // Another year was asked for meanwhile: its answer is the one to show.
    if (mine !== turn) return
    loading.value = false
    review.value = answer?.year ? answer : null
    if (!year) opened = review.value?.year
    if (answer) years.value = answer.years
    missing.value = NO_SUCH_YEAR.includes(error?.message)
    failed.value = !!error && !missing.value
    if (failed.value) console.error('[useYearInReview.load]', error)
  }

  return { review, years, loading, failed, missing, load }
}
