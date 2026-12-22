/**
 * The Portal home banner's rotation: which item is showing, and the timer that
 * moves it on.
 *
 * Split out of usePortalHomeData, which owns the loading of the home, so each
 * file keeps one job.
 */
import { computed, ref, watch, onUnmounted } from 'vue'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'
import { usePrefersReducedMotion } from '@/composables/usePrefersReducedMotion'

// Hero rotation cadence (ms): the carousel advances one item per tick.
// nextHero() also treats it as a floor so a manual jump (dot strip)
// still gets a full window before the next auto-advance. Rotation pauses
// while a trailer lightbox is open (heroPaused) and does not run at all
// behind a window or when the device asks for reduced motion.
const HERO_MIN_INTERVAL_MS = 10000

/**
 * @param {import('vue').ComputedRef<Array>} heroItems the banner's items.
 */
export function usePortalHeroRotation(heroItems) {
  const reducedMotion = usePrefersReducedMotion()
  const mayMove = computed(() => !reducedMotion.value && !isKeyboardTrapped())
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

  function advanceHero() {
    // Cleared first: an early return used to leave the handle set, and
    // ``nextHero`` then refused to queue anything ever again.
    pendingNextHeroTimer = null
    if (heroItems.value.length <= 1) return
    // A trailer opened after this advance was queued: the reader is watching
    // the item, so drop the move instead of wrapping the banner under them.
    if (heroPaused.value) return
    heroIndex.value = (heroIndex.value + 1) % heroItems.value.length
    lastHeroSwitchTs = Date.now()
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
    if (disposed || !mayMove.value) return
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

  // A window opens and closes, the setting can change: the page stays there meanwhile.
  // Sync: a change undone before a pending flush would leave the timer as it was.
  watch(mayMove, may => (may ? startHeroRotation() : stopHeroRotation()), { flush: 'sync' })

  onUnmounted(() => {
    disposed = true
    stopHeroRotation()
  })

  return { heroIndex, heroPaused, gotoHero, startHeroRotation }
}
