import { computed, ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { TOAST_TYPE } from '@/constants/toast'

const ENDPOINT = '/api/stats/migrate/recreated-items'

// Codes the repair answers with (200) when it cannot even start, plus the one
// it answers with when a guard sent the whole rewrite back.
const START_ERROR_KEYS = {
  no_active_media_source: 'stats.repair.errNoSource',
  missing_url_or_api_key: 'stats.repair.errNoConfig',
  lookup_failed: 'stats.recreated.errLookup',
  row_total_changed: 'stats.recreated.errRolledBack',
  recalculation_running: 'common.apiError.recalculation_running',
}

const named = lines => lines.reduce((sum, line) => sum + line.count, 0)

/**
 * Statistics → Tools: relink the history of titles the media server recreated.
 *
 * Looking changes nothing — the server reports what it would pair. Relinking
 * is a second, confirmed step, so the admin reads the pairing first.
 */
export function useStatsRecreated() {
  const { t } = useI18n()
  const { apiPost } = useApi()
  const mkConfirm = useConfirm()

  const running = ref(false)
  const report = ref(null)
  const status = ref(null)

  // One line for each title, that stands for so many episodes. The server only names the first
  // ones: the counts tell of all, episodes and films.
  const found = computed(() => report.value?.details || [])
  const skipped = computed(() => report.value?.skipped_titles || [])
  const paired = computed(() => report.value?.paired || 0)
  const skippedCount = computed(() => report.value?.skipped || 0)
  const unnamed = computed(() => paired.value - named(found.value))
  const skippedUnnamed = computed(() => skippedCount.value - named(skipped.value))

  function failure(where, e) {
    console.error(`[useStatsRecreated.${where}]`, e)
    const text = resolveApiError(e?.message, 'common.apiError.loadFailed')
    return text ? { type: TOAST_TYPE.ERR, text } : null
  }

  /** The server's own reason for not starting, else null. */
  function startError(answer) {
    const key = START_ERROR_KEYS[answer?.error]
    return key ? { type: TOAST_TYPE.ERR, text: t(key) } : null
  }

  async function call(apply) {
    running.value = true
    status.value = null
    try {
      const answer = await apiPost(ENDPOINT, { apply })
      const refused = startError(answer)
      if (refused) {
        status.value = refused
        report.value = null
        return null
      }
      report.value = answer
      return answer
    } catch (e) {
      status.value = failure(apply ? 'relink' : 'look', e)
      return null
    } finally {
      running.value = false
    }
  }

  /** Read-only pass: what would move, and what the server refuses to guess. */
  async function look() {
    const answer = await call(false)
    // Titles left aside speak for themselves: "up to date" would deny them.
    if (!answer || (!answer.paired && skipped.value.length)) return
    status.value = {
      type: answer.paired ? TOAST_TYPE.INFO : TOAST_TYPE.OK,
      text: answer.paired
        ? t('stats.recreated.found', { n: answer.paired }, answer.paired)
        : t('stats.recreated.none'),
    }
  }

  /** Rewrite the history rows onto the ids the server uses now. */
  async function relink() {
    const ok = await mkConfirm({
      title: t('stats.recreated.confirmTitle'),
      message: t('stats.recreated.confirmBody', { n: paired.value }),
    })
    if (!ok) return
    const answer = await call(true)
    if (!answer) return
    const rows = Object.values(answer.rewritten || {}).reduce((sum, n) => sum + n, 0)
    status.value = { type: TOAST_TYPE.OK, text: t('stats.recreated.done', { rows }) }
  }

  return {
    running,
    report,
    status,
    paired,
    found,
    unnamed,
    skipped,
    skippedCount,
    skippedUnnamed,
    look,
    relink,
  }
}
