import { ref } from 'vue'
import { useApi } from '@/composables/useApi'
import { useAvailability } from '@/composables/portal/useAvailability'
import { useRequestStatus } from '@/composables/portal/useRequestStatus'

/**
 * Profile-page data loader — owns every ref the Portal profile page
 * mounts in parallel (stats, ranking, trophies, recommendation
 * carousels, continue-watching strip).
 *
 * Loading is split in two waves:
 *   1. **core** (``loading``): the "above the fold" payload — stats,
 *      ranking, trophies, recent/my/next lists. The page renders as
 *      soon as this is in so the KPI count-up animations fire quickly.
 *   2. **lists** (``loadingLists``): recommendation carousels, continue
 *      watching, availability + request-status cache warming. These
 *      pieces fill in behind the hero without blocking it.
 */
export function useProfileData() {
  const { apiGet } = useApi()
  const { checkAvailability } = useAvailability()
  const { checkStatus: checkRequestStatus } = useRequestStatus()

  const loading = ref(true)
  const loadingLists = ref(true)
  const hero = ref(null)
  const stats = ref({
    total_plays: 0,
    total_minutes: 0,
    streak: 0,
    record_day: { date: null, count: 0 },
    most_rewatched: null,
    most_rewatched_movie: null,
    most_rewatched_series: null,
    top_genres: [],
    day_stats: null,
  })
  const recoItems = ref([])
  const genreIds = ref([])
  const recentWatches = ref([])
  const myRequests = ref([])
  const nextToFinish = ref([])
  const continueWatching = ref([])
  // The year to look back on, in its season and until they have.
  const yearInReview = ref(null)
  const ranking = ref({ position: 0, total: 0, percentile: 0, movement: 0, leaderboard: [] })
  const titleKey = ref('spectator')
  // Empty until the profile resolves: applying a tier class before the real
  // rank loads would flash the bronze (level-1) theme for ~0.5s on a
  // higher-tier user. Consumers gate the ``gc--`` class on a truthy value.
  const rankTier = ref('')
  const trophies = ref({ items: [], unlocked_count: 0, total_count: 0, next_achievement: null })

  const recommended = ref([])
  const becauseYouWatchedTv = ref({ pivot: null, items: [] })
  const becauseYouWatchedMovie = ref({ pivot: null, items: [] })
  const preferencesBased = ref([])

  async function loadTrophies() {
    const res = await apiGet('/api/portal/achievements/me').catch(() => null)
    if (!res) return
    trophies.value = {
      items: res.items || [],
      unlocked_count: res.unlocked_count || 0,
      total_count: res.total_count || 0,
      next_achievement: res.next_achievement || null,
    }
  }

  async function _loadCore() {
    const [profileRes] = await Promise.all([
      apiGet('/api/portal/catalog/profile-full').catch(() => null),
      loadTrophies(),
    ])

    if (profileRes) {
      stats.value = profileRes.stats || stats.value
      ranking.value = profileRes.ranking || ranking.value
      titleKey.value = profileRes.title_key || 'spectator'
      yearInReview.value = profileRes.year_in_review || null
      rankTier.value = profileRes.rank_tier || 'bronze'
      recentWatches.value = (profileRes.recent_watches || []).map(w => ({
        ...w,
        id: w.emby_item_id,
        poster: w.poster_url,
      }))
      myRequests.value = (profileRes.my_requests || []).map(r => ({
        ...r,
        id: r.tmdb_id,
        poster: r.poster_url,
        _request_status: r.status,
        _retry_count: r.retry_count || 0,
        _reject_reason: r.reject_reason || null,
      }))
      nextToFinish.value = (profileRes.next_to_finish || []).map(n => ({
        ...n,
        id: n.emby_item_id,
        poster: n.poster_url,
      }))
    }
  }

  async function _loadLists() {
    const [recoRes, continueRes, homeRecoRes, bywTvRes, bywMovieRes, prefRes] = await Promise.all([
      apiGet('/api/portal/catalog/recommendations-full').catch(() => null),
      apiGet('/api/portal/library/continue?limit=10').catch(() => null),
      apiGet('/api/portal/catalog/recommended-for-me').catch(() => null),
      apiGet('/api/portal/catalog/because-you-watched?media_type=tv').catch(() => null),
      apiGet('/api/portal/catalog/because-you-watched?media_type=movie').catch(() => null),
      apiGet('/api/portal/catalog/preferences-based').catch(() => null),
    ])

    if (recoRes) {
      hero.value = recoRes.hero || null
      recoItems.value = recoRes.items || []
      genreIds.value = recoRes.genre_ids || []
    }
    if (continueRes) continueWatching.value = continueRes.items || []
    if (homeRecoRes) recommended.value = homeRecoRes.items || []
    if (bywTvRes) {
      becauseYouWatchedTv.value = {
        pivot: bywTvRes.pivot || null,
        items: bywTvRes.items || [],
      }
    }
    if (bywMovieRes) {
      becauseYouWatchedMovie.value = {
        pivot: bywMovieRes.pivot || null,
        items: bywMovieRes.items || [],
      }
    }
    if (prefRes) preferencesBased.value = prefRes.items || []

    // Warm availability + request-status caches so every carousel's
    // cards render with the right dots / badges without each one
    // firing its own batch request.
    const enrich = [
      ...recoItems.value,
      ...recommended.value,
      ...(becauseYouWatchedTv.value.items || []),
      ...(becauseYouWatchedMovie.value.items || []),
      ...preferencesBased.value,
      ...myRequests.value,
    ]
    if (enrich.length) {
      await Promise.all([checkAvailability(enrich), checkRequestStatus(enrich)])
    }
  }

  async function load() {
    loading.value = true
    loadingLists.value = true
    try {
      await _loadCore()
    } finally {
      loading.value = false
    }
    // Fire the secondary wave in the background — don't await it so
    // the caller can already render the profile card + KPIs. The
    // `loadingLists` flag lets sections show a skeleton in the meantime.
    _loadLists().finally(() => {
      loadingLists.value = false
    })
  }

  return {
    loading,
    loadingLists,
    hero,
    stats,
    recoItems,
    genreIds,
    recentWatches,
    myRequests,
    nextToFinish,
    continueWatching,
    ranking,
    yearInReview,
    titleKey,
    rankTier,
    trophies,
    recommended,
    becauseYouWatchedTv,
    becauseYouWatchedMovie,
    preferencesBased,
    load,
    loadTrophies,
  }
}
