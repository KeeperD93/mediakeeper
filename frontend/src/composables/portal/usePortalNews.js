import { ref } from 'vue'
import { useApi } from '@/composables/useApi'

/** `past`, for the administration: the list holds the news that are over, or the others. */
export function usePortalNews({ past = null } = {}) {
  const { apiGet, apiPost, apiPut, apiDelete, loading, error } = useApi()
  const news = ref([])
  const hasMore = ref(false)
  const nextCursor = ref(null)
  const failed = ref(false)

  async function fetchNews(reset = true, { admin = false } = {}) {
    if (reset) {
      news.value = []
      nextCursor.value = null
    }
    const base = admin ? '/api/portal/news/admin' : '/api/portal/news'
    let url = `${base}?limit=20`
    if (past !== null) url += `&past=${past}`
    if (nextCursor.value) url += `&cursor=${nextCursor.value}`
    failed.value = false
    try {
      const res = await apiGet(url)
      if (!res) return
      if (reset) news.value = res.items || []
      else news.value.push(...(res.items || []))
      nextCursor.value = res.next_cursor
      hasMore.value = res.has_more
    } catch (err) {
      console.error('[usePortalNews.fetchNews]', err)
      failed.value = true
    }
  }

  async function markRead(newsId, dismissed = false) {
    return await apiPost(`/api/portal/news/read/${newsId}?dismissed=${dismissed}`)
  }

  async function createNews(data) {
    return await apiPost('/api/portal/news', data)
  }

  async function updateNews(newsId, data) {
    return await apiPut(`/api/portal/news/${newsId}`, data)
  }

  /** What the members would get of this text, filtered by the server. Nothing is stored. */
  async function previewNews(content) {
    return await apiPost('/api/portal/news/preview', { content })
  }

  async function deleteNews(newsId) {
    return await apiDelete(`/api/portal/news/${newsId}`)
  }

  return {
    news,
    failed,
    hasMore,
    nextCursor,
    fetchNews,
    markRead,
    createNews,
    updateNews,
    previewNews,
    deleteNews,
    loading,
    error,
  }
}
