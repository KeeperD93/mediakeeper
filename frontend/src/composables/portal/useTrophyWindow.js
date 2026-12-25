import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { isTopBarOpen } from '@/components/portal/usePortalNav'
import { useApi } from '@/composables/useApi'
import { isKeyboardTrapped } from '@/composables/useFocusTrap'
import { useNotifications } from '@/composables/portal/useNotifications'
import { usePortalChat } from '@/composables/portal/usePortalChat'
import { PORTAL_OVERLAY, PORTAL_TAB } from '@/constants/portal'
import { STORAGE_KEYS } from '@/constants/storage'

const UNLOCKS_URL = '/api/portal/achievements/unlocks'
// Shown one after the other; past them, one last window counts the rest.
const ONE_BY_ONE = 3
const SHOW_MS = 5000
// Before each window: a page that opens another one right away keeps the first one waiting.
const PAUSE_MS = 800
// Administration, or a page that fills the screen: the trophies wait for the next page.
const QUIET_PAGES = [PORTAL_TAB.REQUESTS, PORTAL_TAB.ROOM, PORTAL_TAB.WRAPPED]

const isPageSeen = () => document.visibilityState !== 'hidden'

/**
 * What the « Trophy unlocked! » window shows, and when: `card` is a `trophy`, or how many
 * `others` there are. The server keeps what is still to show and gives each trophy to one
 * page alone: it is asked right before showing.
 *
 * `ready` turns true once the windows that open by themselves on arrival have had their turn.
 */
export function useTrophyWindow(ready) {
  const { apiGet, apiPost } = useApi()
  const { unlocks, fetchCount } = useNotifications()
  const { panelOpen: chatOpen } = usePortalChat()
  const route = useRoute()
  const router = useRouter()

  const taken = ref(null)
  // Under the pointer or the keyboard: it stays as long as somebody is on it.
  const held = ref(false)
  const pageSeen = ref(isPageSeen())
  let leftAlone = ONE_BY_ONE
  let asking = false
  let timer = 0

  const free = computed(
    () =>
      ready.value &&
      pageSeen.value &&
      !chatOpen.value &&
      !isTopBarOpen.value &&
      !isKeyboardTrapped() &&
      !QUIET_PAGES.includes(route.name),
  )
  // Whatever opens over the page hides it; it comes back for its whole time once that closes.
  const card = computed(() => (free.value ? taken.value : null))
  const due = computed(() => free.value && !taken.value && unlocks.value > 0)

  /** How many of these trophies are this page's to show. */
  async function take(trophies) {
    const ids = trophies.map(trophy => trophy.id)
    const answer = await apiPost(`${UNLOCKS_URL}/shown`, { achievement_ids: ids })
    return answer?.shown?.length || 0
  }

  async function next() {
    if (asking) return
    asking = true
    try {
      const waiting = (await apiGet(UNLOCKS_URL))?.items || []
      // Something opened, or the page was left, while the server answered: whatever is taken
      // now could be shown to nobody.
      if (!free.value) return
      const alone = leftAlone > 0
      const batch = alone ? waiting.slice(0, 1) : waiting
      const mine = batch.length ? await take(batch) : 0
      if (mine) taken.value = alone ? { trophy: batch[0] } : { others: mine }
      // None: another page or device has begun to show them. It goes on, and the next count
      // says what it leaves.
      unlocks.value = mine ? waiting.length - batch.length : 0
      leftAlone = unlocks.value ? leftAlone - 1 : ONE_BY_ONE
    } catch (err) {
      // The bell tells of them anyway, and the next count brings back what is still to show.
      console.error('[useTrophyWindow.next]', err)
      unlocks.value = 0
    } finally {
      asking = false
    }
  }

  function close() {
    taken.value = null
  }

  /** The trophy itself, or the whole wall for those the last window counts. */
  function open() {
    // A second click lands on the card as it leaves.
    if (!taken.value) return
    const { trophy } = taken.value
    close()
    const query = { open: PORTAL_OVERLAY.TROPHY }
    if (trophy) query[PORTAL_OVERLAY.TROPHY] = trophy.id
    router.push({ name: PORTAL_TAB.ME, query })
  }

  watch(
    [due, card, held],
    () => {
      clearTimeout(timer)
      // Gone from under a finger, a card never says that the finger left it.
      if (!card.value) held.value = false
      if (due.value) timer = setTimeout(next, PAUSE_MS)
      else if (card.value && !held.value) timer = setTimeout(close, SHOW_MS)
    },
    { immediate: true },
  )

  function onVisibility() {
    pageSeen.value = isPageSeen()
    // Not behind a window: the bell's own list has cleared its badge until it closes.
    if (free.value) fetchCount()
  }
  onMounted(() => {
    document.addEventListener('visibilitychange', onVisibility)
    localStorage.removeItem(STORAGE_KEYS.OLD_SHOWN_TROPHIES)
  })
  onBeforeUnmount(() => {
    pageSeen.value = false
    document.removeEventListener('visibilitychange', onVisibility)
    clearTimeout(timer)
  })

  return { card, held, open, close }
}
