import { readonly, ref } from 'vue'
import { usePortalAdminDebug } from '@/composables/portal/usePortalAdminDebug'

// One answer for the navigation, the card and the tools that wait for it.
const isAwaited = ref(false)

/** Whether the server waits for a full recalculation: since the update, or since a history was imported. */
export function useRecalcAwaited() {
  const { getFullRecalc } = usePortalAdminDebug()

  /** What the server last told of it, whoever asked. */
  function hear(status) {
    isAwaited.value = Boolean(status.awaited_since || status.imported_since)
  }

  async function ask() {
    try {
      hear(await getFullRecalc())
    } catch (err) {
      // A reminder: the page it leads to says what is wrong.
      console.error('[useRecalcAwaited.ask]', err)
    }
  }

  return { isAwaited: readonly(isAwaited), hear, ask }
}
