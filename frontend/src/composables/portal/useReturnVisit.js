import { onBeforeUnmount, onMounted } from 'vue'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'

const NEW_VISIT_AFTER_MS = 5 * 60 * 1000

/**
 * Coming back to a page left open is a visit too: the account is read again, which
 * gives the XP of a new day. What is being typed stays (usePortalSettings).
 */
export function useReturnVisit() {
  const { refreshAuthOlderThan } = usePortalAuth()

  function onVisibility() {
    if (document.visibilityState === 'visible') refreshAuthOlderThan(NEW_VISIT_AFTER_MS)
  }

  onMounted(() => document.addEventListener('visibilitychange', onVisibility))
  onBeforeUnmount(() => document.removeEventListener('visibilitychange', onVisibility))
}
