import { computed, ref } from 'vue'
import { useApi } from '@/composables/useApi'

/** Who watched a title. The server only answers an administrator. */
export function useTitleViewers() {
  const { apiGet } = useApi()
  const viewers = ref([])
  const episodesAvailable = ref(null)
  const loading = ref(false)
  const failed = ref(false)

  // Whoever finished the film, or one episode of the series at least.
  const finishers = computed(() => viewers.value.filter(viewer => viewer.completions > 0))

  async function load(media) {
    loading.value = true
    try {
      const res = await apiGet(`/api/portal/catalog/viewers/${media.media_type}/${media.tmdb_id}`)
      viewers.value = res.viewers
      episodesAvailable.value = res.episodes_available
      failed.value = false
    } catch (e) {
      console.error('[useTitleViewers.load]', e)
      failed.value = true
    } finally {
      loading.value = false
    }
  }

  return { viewers, finishers, episodesAvailable, loading, failed, load }
}
