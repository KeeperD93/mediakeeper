import { ref } from 'vue'
import { useApi } from '@/composables/useApi'

const PAGE_SIZE = 20

/**
 * The news or the polls a member may read again, the latest first and a page at a time. Each says
 * whom it was read for (`member`), when the server does.
 */
export function usePastItems(path) {
  const { apiGet } = useApi()
  const items = ref(null)
  const loading = ref(false)
  const failed = ref(false)
  const nextCursor = ref(null)

  async function loadMore() {
    if (loading.value) return
    loading.value = true
    failed.value = false
    try {
      const after = nextCursor.value ? `&cursor=${encodeURIComponent(nextCursor.value)}` : ''
      const page = await apiGet(`${path}?limit=${PAGE_SIZE}${after}`)
      const read = page.items.map(item => ({ ...item, member: page.member }))
      items.value = [...(items.value ?? []), ...read]
      nextCursor.value = page.next_cursor
    } catch (err) {
      console.error('[usePastItems.loadMore]', err)
      failed.value = true
    } finally {
      loading.value = false
    }
  }

  return { items, loading, failed, nextCursor, loadMore }
}
