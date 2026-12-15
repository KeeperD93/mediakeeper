/**
 * All the data-loading + hero-rotation plumbing for the Portal home.
 *
 * The home page renders ~15 horizontal carousels plus a rotating hero
 * banner. Keeping this many refs + the Promise.all loader + the hero
 * interval all in the view file pushed it well past the 300-line rule.
 * This composable owns the state and the refresh cycle; the view stays
 * focused on layout + user interactions.
 */
import { ref, reactive, computed, watch, onUnmounted } from 'vue'
import { useApi } from '@/composables/useApi'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { useAvailability } from '@/composables/portal/useAvailability'
import { useRequestStatus } from '@/composables/portal/useRequestStatus'
import { usePrefersReducedMotion } from '@/composables/usePrefersReducedMotion'

// Hero rotation cadence (ms): the carousel advances one item per tick.
// nextHero() also treats it as a floor so a manual jump (dot strip)
// still gets a full window before the next auto-advance. Rotation pauses
// while a trailer lightbox is open (heroPaused) and does not run at all
// when the device asks for reduced motion.
const HERO_MIN_INTERVAL_MS = 10000

export function usePortalHomeData() {
  const { apiGet } = useApi()
  const { ui } = usePortalAuth()
  const { checkAvailability, getAvailability } = useAvailability()
  const { checkStatus: checkRequestStatus, clearCache: clearRequestCache } = useRequestStatus()
  const reducedMotion = usePrefersReducedMotion()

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
  const heroIndex = ref(0)
  const heroPaused = ref(false)
  let heroTimer = null
  // Tracks the last actual ``heroIndex`` switch so ``nextHero`` can delay
  // the next auto-advance after a manual jump to honour HERO_MIN_INTERVAL_MS.
  let lastHeroSwitchTs = Date.now()
  let pendingNextHeroTimer = null
  // Set when the page is left: a banner source that loads afterwards must
  // not start a rotation that nothing would stop.
  let disposed = false

  // Hero: manual featured first, then trending. `heroTrendCount` caps
  // the total items. Featured items take priority and eat into the
  // trending quota so setting the count to 15 with 3 featured leaves
  // 12 trending slots.
  const heroItems = computed(() => {
    const cap = heroTrendCount.value
    if (cap <= 0) return []
    const manual = featured.value.filter(f => f.active !== false)
    const auto = trending.value.filter(tr => !manual.some(m => m.tmdb_id === (tr.tmdb_id || tr.id)))
    return [...manual, ...auto].slice(0, cap)
  })

  const featuredCount = computed(() => featured.value.filter(f => f.active !== false).length)

  const heroExpected = computed(() => heroSourcesPending.value && heroTrendCount.value > 0)

  function advanceHero() {
    if (heroItems.value.length <= 1) return
    heroIndex.value = (heroIndex.value + 1) % heroItems.value.length
    lastHeroSwitchTs = Date.now()
    pendingNextHeroTimer = null
  }

  // Manual jump from the dot strip — refresh the anti-skip sentinel and
  // cancel any pending early rotation so the user always sees the full
  // HERO_MIN_INTERVAL_MS window on the slide they picked.
  function gotoHero(index) {
    const items = heroItems.value
    if (items.length <= 1) return
    if (!Number.isInteger(index) || index < 0 || index >= items.length) return
    if (pendingNextHeroTimer) {
      clearTimeout(pendingNextHeroTimer)
      pendingNextHeroTimer = null
    }
    heroIndex.value = index
    lastHeroSwitchTs = Date.now()
  }

  function startHeroRotation() {
    stopHeroRotation()
    if (disposed || reducedMotion.value) return
    heroTimer = setInterval(() => {
      if (heroItems.value.length > 1 && !heroPaused.value) {
        nextHero()
      }
    }, HERO_MIN_INTERVAL_MS)
  }
  function stopHeroRotation() {
    if (heroTimer) {
      clearInterval(heroTimer)
      heroTimer = null
    }
    if (pendingNextHeroTimer) {
      clearTimeout(pendingNextHeroTimer)
      pendingNextHeroTimer = null
    }
  }
  function nextHero() {
    if (heroItems.value.length <= 1) return
    if (pendingNextHeroTimer) return
    const elapsed = Date.now() - lastHeroSwitchTs
    const delay = Math.max(0, HERO_MIN_INTERVAL_MS - elapsed)
    if (delay === 0) {
      advanceHero()
    } else {
      pendingNextHeroTimer = setTimeout(advanceHero, delay)
    }
  }

  // The setting can change while the page is open.
  watch(reducedMotion, reduced => (reduced ? stopHeroRotation() : startHeroRotation()))

  // Back-fill emby_url / availability on a list after its availability
  // check has resolved. Hero strips read these fields directly instead
  // of going through `getAvailability(id)` on every render.
  function stampAvailability(list) {
    list.forEach(it => {
      const id = it.tmdb_id || it.id
      if (!id) return
      const av = getAvailability(id)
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
    heroSourcesPending.value = true

    // Fire every endpoint in parallel but apply each result AS SOON
    // as it resolves — the slowest request no longer blocks the rest
    // of the page. Each row renders the moment its source is ready.
    const runRow = async (key, url, target, { isHeroList = false, extraApply } = {}) => {
      const data = await apiGet(url).catch(() => null)
      answered[key] = true
      const items = data?.items || []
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
      // because-you-watched returns a non-standard shape: { pivot, items }
      (async () => {
        const data = await apiGet('/api/portal/catalog/because-you-watched').catch(() => null)
        answered.becauseYouWatched = true
        becauseYouWatched.value = data || { pivot: null, items: [] }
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
  }

  onUnmounted(() => {
    disposed = true
    stopHeroRotation()
  })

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
