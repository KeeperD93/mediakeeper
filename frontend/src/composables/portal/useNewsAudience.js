import { computed, ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { NEWS_AUDIENCE, NEWS_AUDIENCE_PER_PAGE } from '@/constants/newsActivity'

/**
 * The members behind the numbers of a news item, for its administrator: those who saw it,
 * opened it or reacted to it, the latest first and a page at a time.
 */
export function useNewsAudience(newsId) {
  const { apiGet } = useApi()
  const show = ref(NEWS_AUDIENCE.SEEN)
  const items = ref(null)
  const total = ref(0)
  /** The numbers as they are now: the list of the news may have been read a while ago. */
  const stats = ref(null)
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
      const query = `show=${show.value}&page=${page}`
      const found = await apiGet(`/api/portal/news/${newsId}/audience?${query}`)
      if (request !== latest) return
      items.value = page === 1 ? found.items : [...items.value, ...found.items]
      total.value = found.total
      stats.value = found.stats
      pages.value = page
    } catch (err) {
      if (request !== latest) return
      console.error('[useNewsAudience.read]', err)
      failed.value = true
    } finally {
      if (request === latest) loading.value = false
    }
  }

  function pick(kind) {
    show.value = kind
    items.value = null
    total.value = 0
    return read(1)
  }

  return {
    show,
    items,
    stats,
    loading,
    failed,
    hasMore: computed(() => pages.value * NEWS_AUDIENCE_PER_PAGE < total.value),
    pick,
    loadMore: () => read(pages.value + 1),
    /** The page that could not be read, whichever it was. */
    retry: () => read(asked),
  }
}
