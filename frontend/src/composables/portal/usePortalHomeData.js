/**
 * The loading of the Portal home: one source per row, fired together and
 * applied as each answers, plus the rows kept from the last visit.
 *
 * The view stays on layout and interactions; the banner's rotation lives in
 * usePortalHeroRotation. Coming back to the home shows the rows the reader
 * left, and this refreshes them underneath.
 */
import { ref, reactive, computed } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useAvailability } from '@/composables/portal/useAvailability'
import { useRequestStatus } from '@/composables/portal/useRequestStatus'
import { titleKey } from '@/utils/portal/titleKey'
import { homeCacheKey, readHomeCache, writeHomeCache } from '@/composables/portal/portalHomeCache'
import { usePortalHeroRotation } from '@/composables/portal/usePortalHeroRotation'

export function usePortalHomeData() {
  const { apiGet } = useApi()
  const { ui, profile } = usePortalAuth()
  const { locale } = useI18n()
  const { checkAvailability, getAvailability } = useAvailability()
  const { checkStatus: checkRequestStatus, clearCache: clearRequestCache } = useRequestStatus()

  // Carousel sources (one ref per row so Vue can react granularly
  // and we avoid re-rendering the whole page when any single endpoint
  // responds). Names mirror backend endpoints for easier tracing.
  const trending = ref([])
  const featured = ref([])
  const top20 = ref([])
  const popularMovies = ref([])
  const popularTv = ref([])
  const recentEmby = ref([])
  const upcoming = ref([])
  const topRatedYear = ref([])
  const recommended = ref([])
  const oscars = ref([])
  const family = ref([])
  const animation = ref([])
  const becauseYouWatched = ref({ pivot: null, items: [] })
  // Names of the streaming platforms of the country of the instance.
  const platforms = ref([])
  // Every row by its key: what gets kept for the tab, and what gets read back.
  const rows = {
    trending,
    featured,
    top20,
    popularMovies,
    popularTv,
    recentEmby,
    upcoming,
    topRatedYear,
    recommended,
    oscars,
    family,
    animation,
    becauseYouWatched,
    platforms,
  }
  // Which rows the server has answered for, by row key. A row that has not
  // answered yet holds its place, so the one that lands pushes nothing down.
  // Never reset: a later refresh keeps each row where the reader last saw it,
  // an empty one included, instead of putting a placeholder back.
  const answered = reactive({})

  // Admin-configurable hero size (0 = hidden, 20 = max). Featured items
  // eat into this budget: if hero_trend_count is 15 and there are 3
  // featured, only 12 trending slots remain. /auth/me carries it, and the
  // route guard awaits that call, so the value is known before the first
  // frame; /portal/featured confirms it on every load.
  const heroTrendCount = ref(ui.value?.hero_trend_count ?? 10)
  // True until both hero sources have answered. Together with the count it
  // says "a banner is coming": the view holds its place, so the rows below
  // do not get pushed down when it lands — and nothing is held when the
  // admin turned the banner off, or when both sources came back empty.
  const heroSourcesPending = ref(true)

  // Hero: manual featured first, then trending. `heroTrendCount` caps
  // the total items. Featured items take priority and eat into the
  // trending quota so setting the count to 15 with 3 featured leaves
  // 12 trending slots.
  const heroItems = computed(() => {
    const cap = heroTrendCount.value
    if (cap <= 0) return []
    const manual = featured.value.filter(f => f.active !== false)
    const auto = trending.value.filter(tr => !manual.some(m => titleKey(m) === titleKey(tr)))
    return [...manual, ...auto].slice(0, cap)
  })

  const featuredCount = computed(() => featured.value.filter(f => f.active !== false).length)

  const heroExpected = computed(() => heroSourcesPending.value && heroTrendCount.value > 0)

  // Back on the home: show the rows of the last visit at once, exactly as they
  // were left. The refresh below then swaps in whatever changed, with no
  // placeholder and no spinner — the reader is not told to wait twice.
  const keptKey = homeCacheKey(profile.value, locale.value)
  const kept = readHomeCache(keptKey)
  if (kept) {
    for (const [key, row] of Object.entries(rows)) {
      if (kept.rows[key] !== undefined) row.value = kept.rows[key]
    }
    Object.assign(answered, kept.answered)
    heroTrendCount.value = kept.heroTrendCount
    // Both hero sources answered on the visit that filled this.
    heroSourcesPending.value = false
  }

  const { heroIndex, heroPaused, gotoHero, startHeroRotation } = usePortalHeroRotation(heroItems)

  // Back-fill emby_url / availability on a list after its availability
  // check has resolved. Hero strips read these fields directly instead
  // of going through `getAvailability(item)` on every render.
  function stampAvailability(list) {
    list.forEach(it => {
      if (!(it.tmdb_id || it.id)) return
      const av = getAvailability(it)
      if (av) {
        it.emby_url = av.emby_url || it.emby_url
        it.availability = av.availability || it.availability
      }
    })
  }

  async function loadAllData() {
    // Reset the request-status cache so each Home visit re-fetches
    // fresh data from the backend. This is how the admin's latest
    // `anonymize_requests` toggle reaches connected users without
    // requiring a full page reload on their side.
    clearRequestCache()
    // Nothing to hold a place for when a banner is already on screen: only a
    // home that has none expects one.
    heroSourcesPending.value = heroItems.value.length === 0

    // Fire every endpoint in parallel but apply each result AS SOON
    // as it resolves — the slowest request no longer blocks the rest
    // of the page. Each row renders the moment its source is ready.
    const runRow = async (key, url, target, { isHeroList = false, extraApply } = {}) => {
      const data = await apiGet(url).catch(() => null)
      answered[key] = true
      // A call that failed says nothing about the row: leave whatever is on
      // screen. On a first visit that is still an empty row, which gives its
      // place up as before; on a return it is what the reader was reading.
      if (!data) return
      const items = data.items || []
      // A hero list waits for its availability: shown earlier, the main banner would
      // offer "Request" on a title Emby holds, the Emby row flip a series to partial.
      if (!isHeroList) target.value = items
      if (extraApply) extraApply(data)
      if (items.length) {
        await Promise.all([checkAvailability(items), checkRequestStatus(items)])
        // Hero lists carry emby_url + availability on each item so the banners
        // render Play without a cache lookup per render; other rows read the cache.
        if (isHeroList) stampAvailability(items)
      }
      if (isHeroList) target.value = items
    }

    const tasks = [
      runRow('featured', '/api/portal/featured', featured, {
        isHeroList: true,
        extraApply: d => {
          if (d?.hero_trend_count != null) heroTrendCount.value = d.hero_trend_count
        },
      }),
      runRow('trending', '/api/portal/catalog/trending', trending, { isHeroList: true }),
      runRow('top20', '/api/portal/top20', top20),
      runRow('popularMovies', '/api/portal/catalog/popular', popularMovies),
      runRow('popularTv', '/api/portal/catalog/popular-tv', popularTv),
      runRow('recentEmby', '/api/portal/library/recent', recentEmby, { isHeroList: true }),
      runRow('upcoming', '/api/portal/catalog/upcoming', upcoming),
      runRow('topRatedYear', '/api/portal/catalog/top-rated-year', topRatedYear),
      runRow('recommended', '/api/portal/catalog/recommended-for-me', recommended),
      runRow('oscars', '/api/portal/catalog/oscars', oscars),
      runRow('family', '/api/portal/catalog/family', family),
      runRow(
        'animation',
        '/api/portal/catalog/category/animation?page=1&sort=popularity',
        animation,
      ),
      (async () => {
        const data = await apiGet('/api/portal/catalog/platforms').catch(() => null)
        answered.platforms = true
        if (data) platforms.value = data.items
      })(),
      // because-you-watched returns a non-standard shape: { pivot, items }
      (async () => {
        const data = await apiGet('/api/portal/catalog/because-you-watched').catch(() => null)
        answered.becauseYouWatched = true
        if (!data) return
        becauseYouWatched.value = data
        const items = becauseYouWatched.value.items || []
        if (items.length) {
          await Promise.all([checkAvailability(items), checkRequestStatus(items)])
        }
      })(),
    ]

    // Start the hero rotation as soon as the first hero-capable source
    // (featured or trending) arrives — don't wait for the slowest row.
    const heroSources = [
      tasks[0], // featured
      tasks[1], // trending
    ]
    Promise.race(heroSources).then(() => {
      startHeroRotation()
    })
    // Both answered: whatever they brought, the banner's place is no longer
    // held on spec. ``runRow`` swallows its own failures, so this settles.
    Promise.all(heroSources).then(() => {
      heroSourcesPending.value = false
    })

    await Promise.all(tasks)

    // Kept only once the whole home has answered, so a visit cut short never
    // leaves half a home to come back to.
    writeHomeCache(homeCacheKey(profile.value, locale.value), {
      rows: Object.fromEntries(Object.entries(rows).map(([key, row]) => [key, row.value])),
      answered: { ...answered },
      heroTrendCount: heroTrendCount.value,
    })
  }

  return {
    // Carousels
    trending,
    featured,
    top20,
    popularMovies,
    popularTv,
    recentEmby,
    upcoming,
    topRatedYear,
    recommended,
    oscars,
    family,
    animation,
    becauseYouWatched,
    platforms,
    answered,
    // Hero
    heroItems,
    heroExpected,
    heroIndex,
    heroPaused,
    featuredCount,
    gotoHero,
    // Loader
    loadAllData,
  }
}
