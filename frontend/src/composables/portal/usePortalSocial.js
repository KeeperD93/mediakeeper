import { ref } from 'vue'
import { useApi } from '@/composables/useApi'

// User-lists live in ``usePortalLists``, release reminders in ``useFollows``: this
// composable keeps only the ratings (the /social endpoints).
export function usePortalSocial() {
  const { apiGet, apiPost, loading, error } = useApi()
  const ratings = ref([])

  // Ratings
  async function rateMedia(data) {
    return await apiPost('/api/portal/social/ratings', data)
  }

  async function fetchRatings(tmdbId, mediaType) {
    const res = await apiGet(`/api/portal/social/ratings/${tmdbId}/${mediaType}`)
    if (res) ratings.value = res.items
  }

  async function toggleLike(ratingId) {
    return await apiPost(`/api/portal/social/ratings/${ratingId}/like`)
  }

  return {
    ratings,
    rateMedia,
    fetchRatings,
    toggleLike,
    loading,
    error,
  }
}
