import { ref } from 'vue'
import { useApi } from '@/composables/useApi'

const ENDPOINT = '/api/system/instance'

/** Which instance answers: ``{ role, production }``, null until it is known. */
export function useInstanceRole() {
  const { apiGet } = useApi()
  const instance = ref(null)

  async function load() {
    try {
      instance.value = await apiGet(ENDPOINT)
    } catch (err) {
      // Without it the page simply carries no banner.
      console.error('[useInstanceRole.load]', err)
    }
  }

  return { instance, load }
}
