import { ref } from 'vue'
import { usePortalNews } from '@/composables/portal/usePortalNews'
import { newsRefusal, payloadOf } from '@/utils/portal/newsForm'

/**
 * The item being written as the members would get it: its text comes back from the server,
 * filtered as a publication would be. `item` is null while nothing is previewed. `createdAt`:
 * the date the members read, now for a new item.
 */
export function useNewsPreview(form, createdAt) {
  const { previewNews } = usePortalNews()
  const item = ref(null)
  const error = ref('')
  const loading = ref(false)

  async function open() {
    if (loading.value) return
    error.value = ''
    loading.value = true
    try {
      const { content } = await previewNews(form.content)
      const created_at = createdAt ?? new Date().toISOString()
      const reactions = form.reactions_enabled ? { counts: {}, mine: null } : null
      item.value = { ...payloadOf(form), id: 0, content, created_at, is_new: true, reactions }
    } catch (e) {
      console.error('[useNewsPreview.open]', e)
      error.value = newsRefusal(e, 'portal.admin.news.preview.failed')
    } finally {
      loading.value = false
    }
  }

  function close() {
    item.value = null
  }

  return { item, error, loading, open, close }
}
