import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'

const SEEN_KEY = 'mk_changelog_combined_seen'
/** Both versions in one mark: either one moving on opens the window again. */
const markOf = ({ app_version, portal_version }) => `${app_version}::${portal_version}`

/** The version to announce once after an update, until it is closed. */
export function useWhatsNew() {
  const { locale } = useI18n()
  const { apiGet, apiPost } = useApi()

  const version = ref(null)

  async function look() {
    try {
      const check = await apiGet('/api/changelog/combined/check')
      if (!check?.has_any_new || localStorage.getItem(SEEN_KEY) === markOf(check)) return
      const answer = await apiGet(`/api/changelog/combined?limit=1&lang=${locale.value}`)
      version.value = answer?.versions?.[0] ?? null
    } catch {
      /* silent: the window is opportunistic, it opens at the next visit */
    }
  }

  async function close() {
    version.value = null
    try {
      const seen = await apiPost('/api/changelog/combined/seen', {})
      if (seen?.app_version && seen?.portal_version) localStorage.setItem(SEEN_KEY, markOf(seen))
    } catch {
      /* silent: the marker is best effort */
    }
  }

  return { version, look, close }
}
