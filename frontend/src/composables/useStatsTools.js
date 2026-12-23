import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveApiError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useStats } from '@/composables/useStats'
import { TOAST_TYPE } from '@/constants/toast'

// Codes a repair answers with (200) when it cannot start.
const REPAIR_ERROR_KEYS = {
  no_active_media_source: 'stats.repair.errNoSource',
  missing_url_or_api_key: 'stats.repair.errNoConfig',
}

/**
 * Statistics → Tools tab: history import and purge, the library-name repair
 * and the episode-genre repair. The tab only renders the state returned here.
 */
export function useStatsTools() {
  const { t } = useI18n()
  const { apiFetch, apiPost } = useApi()
  const mkConfirm = useConfirm()
  const { loadTotals } = useStats()

  const importing = ref(false)
  const importStatus = ref(null)
  const purgeStatus = ref(null)
  const repairOpen = ref(false)
  const repairRunning = ref(false)
  const repairResult = ref(null)
  const repairError = ref('')
  const genresRunning = ref(false)
  const genresStatus = ref(null)

  // The server's code names the failure; without one (lost connection, bare
  // status) the action's own message does. A rate limit resolves to '' (own toast).
  function failure(where, e, fallbackKey) {
    console.error(`[useStatsTools.${where}]`, e)
    return resolveApiError(e?.message, fallbackKey)
  }
  const errStatus = text => (text ? { type: TOAST_TYPE.ERR, text } : null)

  async function importJellystats(file) {
    importing.value = true
    importStatus.value = { type: TOAST_TYPE.INFO, text: t('stats.importing') }
    try {
      const fd = new FormData()
      fd.append('file', file)
      const res = await apiFetch('/api/stats/import/jellystats', { method: 'POST', body: fd })
      const d = await res.json()
      // A backup holds two lists of plays.
      const both = what => (d[`playback_${what}`] ?? 0) + (d[`plugin_${what}`] ?? 0)
      const counts = [t('stats.playsImported', both('imported'))]
      if (both('skipped')) counts.push(t('stats.duplicatesIgnored', both('skipped')))
      if (both('errors')) counts.push(t('stats.playsUnreadable', both('errors')))
      importStatus.value = { type: TOAST_TYPE.OK, text: counts.join(', ') }
      loadTotals()
    } catch (e) {
      importStatus.value = errStatus(
        failure('importJellystats', e, 'common.apiError.import_failed'),
      )
    } finally {
      importing.value = false
    }
  }

  async function purgeJellystats() {
    const ok = await mkConfirm({
      title: t('common.confirmTitle.delete'),
      message: t('stats.purgeConfirm'),
      variant: 'danger',
    })
    if (!ok) return
    purgeStatus.value = { type: TOAST_TYPE.INFO, text: t('stats.purging') }
    try {
      const d = await apiPost('/api/stats/import/jellystats/purge')
      purgeStatus.value = {
        type: TOAST_TYPE.OK,
        text: t('stats.playsPurged', d.total_purged),
      }
      loadTotals()
    } catch (e) {
      purgeStatus.value = errStatus(failure('purgeJellystats', e, 'common.apiError.deleteFailed'))
    }
  }

  async function repairLibraryNames() {
    repairOpen.value = true
    repairRunning.value = true
    repairResult.value = null
    repairError.value = ''
    try {
      const d = await apiPost('/api/stats/migrate/library-names')
      if (d.error) repairError.value = t(REPAIR_ERROR_KEYS[d.error] || 'common.error')
      else repairResult.value = d
    } catch (e) {
      console.error('[useStatsTools.repairLibraryNames]', e)
      repairError.value = t('common.error')
    } finally {
      repairRunning.value = false
    }
  }

  // One line of feedback for a finished episode-genre repair: the server's own
  // reason, or how many rows were filled in.
  function genresOutcome(d) {
    if (d.error) {
      return { type: TOAST_TYPE.ERR, text: t(REPAIR_ERROR_KEYS[d.error] || 'common.error') }
    }
    return {
      type: TOAST_TYPE.OK,
      text: t('stats.episodeGenres.done', {
        filled: t('stats.episodeGenres.filled', { n: d.migrated }, d.migrated),
        left: t('stats.episodeGenres.left', { n: d.unresolved }, d.unresolved),
      }),
    }
  }

  // Unlike the library repair there is no Emby ancestry to show, so the result
  // stays a line under the card instead of an overlay.
  async function repairEpisodeGenres() {
    genresRunning.value = true
    genresStatus.value = { type: TOAST_TYPE.INFO, text: t('stats.episodeGenres.running') }
    try {
      genresStatus.value = genresOutcome(await apiPost('/api/stats/migrate/episode-genres'))
    } catch (e) {
      genresStatus.value = errStatus(failure('repairEpisodeGenres', e, 'common.error'))
    } finally {
      genresRunning.value = false
    }
  }

  return {
    importing,
    importStatus,
    purgeStatus,
    repairOpen,
    repairRunning,
    repairResult,
    repairError,
    importJellystats,
    purgeJellystats,
    repairLibraryNames,
    genresRunning,
    genresStatus,
    repairEpisodeGenres,
  }
}
