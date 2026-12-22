import { reactive, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveApiError, resolveScopedError, useApi } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { ADULT_MARK_STALE_CODES, ADULT_MARK_STATUS } from '@/constants/adultMarks'
import { TOAST_TYPE } from '@/constants/toast'

const MARKS_URL = '/api/portal/admin/adult-marks'

/**
 * The titles reported as adult, one state at a time, and the admin's decision on
 * each. `isBusy` is per row: deciding on one never frees another mid-flight.
 */
export function useAdultMarks() {
  const { t } = useI18n()
  const { apiGet, apiPatch } = useApi()
  const { showToast } = useToast()

  const tab = ref(ADULT_MARK_STATUS.PENDING)
  const marks = ref([])
  const loading = ref(false)
  const loadFailed = ref(false)
  const busyIds = reactive(new Set())
  let loadSeq = 0

  const isBusy = id => busyIds.has(id)

  async function load() {
    // Only the latest load writes: a slower one from the previous tab must not
    // fill the tab now on screen.
    const seq = ++loadSeq
    loading.value = true
    loadFailed.value = false
    try {
      const data = await apiGet(`${MARKS_URL}?status=${tab.value}`)
      if (seq === loadSeq) marks.value = data?.items ?? []
    } catch (e) {
      console.error('[useAdultMarks.load]', e)
      if (seq !== loadSeq) return
      marks.value = []
      loadFailed.value = true
      showToast(resolveApiError(e.message, 'common.apiError.loadFailed'), TOAST_TYPE.ERR)
    } finally {
      if (seq === loadSeq) loading.value = false
    }
  }

  function switchTab(next) {
    if (tab.value === next) return
    tab.value = next
    marks.value = [] // or the new tab would count the rows of the last one
    load()
  }

  function reviewPending() {
    if (tab.value === ADULT_MARK_STATUS.PENDING) load()
    else switchTab(ADULT_MARK_STATUS.PENDING)
  }

  /** `status` the admin wants; the server refuses it if the row changed meanwhile. */
  async function decide(mark, status) {
    busyIds.add(mark.id)
    try {
      await apiPatch(`${MARKS_URL}/${mark.id}`, { status, expected: mark.status })
      marks.value = marks.value.filter(m => m.id !== mark.id)
      const hidden = status === ADULT_MARK_STATUS.CONFIRMED
      showToast(
        t(`portal.admin.adultMarks.${hidden ? 'nowHidden' : 'nowVisible'}`, { title: mark.title }),
        TOAST_TYPE.OK,
      )
    } catch (e) {
      console.error('[useAdultMarks.decide]', e)
      showToast(
        resolveScopedError(
          'portal.admin.adultMarks.errors',
          e.message,
          'common.apiError.saveFailed',
        ),
        TOAST_TYPE.ERR,
      )
      if (ADULT_MARK_STALE_CODES.includes(e.message)) await load()
    } finally {
      busyIds.delete(mark.id)
    }
  }

  return { tab, marks, loading, loadFailed, isBusy, load, switchTab, reviewPending, decide }
}
