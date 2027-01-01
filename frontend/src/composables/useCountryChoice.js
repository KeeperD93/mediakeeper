import { computed, ref } from 'vue'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { browserCountry } from '@/utils/instanceCountry'

const ENDPOINT = '/api/system/country'

/** The country of the instance in the setup wizard: the one saved, else the browser's. */
export function useCountryChoice() {
  const { apiGet, apiPut } = useApi()
  const { showToast } = useToast()
  // Null until the server answered: the menu waits for it.
  const country = ref(null)
  const saved = ref('')
  const isSaved = computed(() => Boolean(saved.value))

  function fail(err, fallback) {
    console.error('[useCountryChoice]', err)
    showToast(resolveApiError(err.message, fallback), TOAST_TYPE.ERR)
  }

  async function loadCountry() {
    try {
      saved.value = (await apiGet(ENDPOINT)).country ?? ''
      country.value = saved.value || browserCountry()
    } catch (err) {
      fail(err, 'settings.countryLoadFailed')
    }
  }

  /** False only when the server refused it: left to choose, it can wait. */
  async function saveCountry() {
    if (!country.value || country.value === saved.value) return true
    try {
      saved.value = (await apiPut(ENDPOINT, { country: country.value })).country
      return true
    } catch (err) {
      fail(err, 'settings.countrySaveFailed')
      return false
    }
  }

  return { country, isSaved, loadCountry, saveCountry }
}
