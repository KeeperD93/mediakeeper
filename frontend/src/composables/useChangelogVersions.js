import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { useApi } from '@/composables/useApi'

/**
 * Every version of a changelog, for its page. Opening the page is having read it: the marker
 * that brings the news forward is set right after.
 *
 * @param path address of the changelog
 * @param shape turns a version as the server gives it into `{ version, date, admin, portal }`
 * @param seen what to tell the server once read, from its answer
 */
export function useChangelogVersions({ path, seenPath, shape = one => one, seen = () => ({}) }) {
  const { locale } = useI18n()
  const { apiGet, apiPost } = useApi()

  const versions = ref([])
  const loading = ref(true)
  const failed = ref(false)

  async function load() {
    try {
      const answer = await apiGet(`${path}?lang=${locale.value}`)
      versions.value = (answer?.versions ?? []).map(shape)
      loading.value = false
      // The marker is best effort: a page read twice as new does no harm.
      await apiPost(seenPath, seen(answer)).catch(() => {})
    } catch (e) {
      console.error('[useChangelogVersions.load]', e)
      failed.value = true
      loading.value = false
    }
  }

  return { versions, loading, failed, load }
}
