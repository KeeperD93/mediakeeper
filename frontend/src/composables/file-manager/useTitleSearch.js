/** Titles looked up on TMDB by somebody, starting from those already ``found``. */
import { ref } from 'vue'
import { useApi } from '@/composables/useApi'
import {
  mediaManagerErrorMessage,
  mediaManagerFailureMessage,
} from '@/composables/mediaManagerErrors'

const YEAR_RE = /^(19|20)\d{2}$/

export function useTitleSearch(found, naming) {
  const { apiGet } = useApi()
  const results = ref(found)
  const wasLooked = ref(found.length > 0)
  const isLooking = ref(false)
  const error = ref('')
  let turn = 0

  /** The last search is the one that counts, whichever answers first. */
  async function search({ words, year, isSeries }) {
    if (!words) return
    const mine = ++turn
    isLooking.value = true
    error.value = ''
    const query = new URLSearchParams({ q: words })
    if (YEAR_RE.test(year)) query.set('year', year)
    if (naming.value?.language) query.set('language', naming.value.language)
    try {
      const answer = await apiGet(`/api/media/tmdb/search/${isSeries ? 'tv' : 'movie'}?${query}`)
      if (mine !== turn) return
      results.value = Array.isArray(answer) ? answer : []
      if (answer.error) error.value = mediaManagerErrorMessage(answer.error)
      wasLooked.value = true
    } catch (e) {
      if (mine !== turn) return
      console.error('[useTitleSearch.search]', e)
      error.value = mediaManagerFailureMessage(e)
    } finally {
      if (mine === turn) isLooking.value = false
    }
  }

  return { results, wasLooked, isLooking, error, search }
}
