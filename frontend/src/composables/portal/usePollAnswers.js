import { computed, ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { POLL_ANSWERS_PER_PAGE } from '@/constants/polls'

/**
 * What unfolds under one answer of a poll, a page at a time: the names of those who
 * chose it, what they wrote, or both.
 */
export function usePollAnswers(pollId, pick) {
  const { apiGet } = useApi()
  const items = ref(null)
  const total = ref(0)
  const loading = ref(false)
  const failed = ref(false)
  const pages = ref(0)
  let latest = 0
  let asked = 1

  async function read(page) {
    const request = ++latest
    asked = page
    loading.value = true
    failed.value = false
    try {
      const found = await apiGet(`/api/portal/polls/${pollId}/answers?pick=${pick}&page=${page}`)
      if (request !== latest) return
      items.value = page === 1 ? found.items : [...items.value, ...found.items]
      total.value = found.total
      pages.value = page
    } catch (err) {
      if (request !== latest) return
      console.error('[usePollAnswers.read]', err)
      failed.value = true
    } finally {
      if (request === latest) loading.value = false
    }
  }

  return {
    items,
    total,
    loading,
    failed,
    hasMore: computed(() => pages.value * POLL_ANSWERS_PER_PAGE < total.value),
    load: () => read(1),
    loadMore: () => read(pages.value + 1),
    /** The page that could not be read, whichever it was. */
    retry: () => read(asked),
    /** The votes moved: only a list still on its first page follows, a longer one would jump back. */
    refresh: () => (pages.value <= 1 ? read(1) : undefined),
  }
}
