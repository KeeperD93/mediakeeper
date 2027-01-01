import { computed } from 'vue'
import { usePortalAuth } from '@/composables/portal/usePortalAuth'
import { PORTAL_SETUP } from '@/constants/portalSetup'

/** What the portal lacks. ``catalogMissing``: nothing can come from TMDB, so its pages are empty. */
export function usePortalSetup() {
  const { ui } = usePortalAuth()
  const missing = computed(() => ui.value.missing_setup ?? [])
  const catalogMissing = computed(() => missing.value.includes(PORTAL_SETUP.TMDB_KEY))
  return { missing, catalogMissing }
}
