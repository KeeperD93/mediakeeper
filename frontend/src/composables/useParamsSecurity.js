import { ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveApiError, resolveScopedError, useApi } from '@/composables/useApi'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import {
  BLOCK_REASON,
  SECURITY_ERROR,
  SECURITY_SCOPE,
  UNKNOWN_CLIENT_IP,
} from '@/constants/security'
import { TOAST_TYPE } from '@/constants/toast'
import { localizedDateTime } from '@/utils/datetime'

// Loopback (the server itself) reads as "Local" instead of raw ::1 / 127.x.
const LOOPBACK = new Set(['::1', '127.0.0.1', 'localhost', '::ffff:127.0.0.1'])
// Often enough to see a block appear during an attack, rare enough to stay cheap.
const AUTO_REFRESH_MS = 15000
const ERRORS_SCOPE = 'settings.security.errors'

// One list of the tab: kept on screen once loaded, even when a later reload fails.
function createList(fetchItems) {
  const items = ref([])
  const loaded = ref(false)
  const failed = ref(false)
  let latest = 0
  async function load() {
    // An older answer (a slow refresh, then a newer filter) must not win.
    const request = ++latest
    try {
      const res = await fetchItems()
      if (request !== latest) return
      items.value = res.items || []
      loaded.value = true
      failed.value = false
    } catch (e) {
      if (request === latest) failed.value = true
      throw e
    }
  }
  return { items, loaded, failed, load }
}

export function useParamsSecurity() {
  const { t, te } = useI18n()
  const { apiGet, apiPost, apiDelete } = useApi()
  const { showToast } = useToast()
  const mkConfirm = useConfirm()

  const onlyFailures = ref(true)
  const blockList = createList(() => apiGet('/api/security/blocks'))
  // How long attempts are kept, as the server names it: the confirmation says the
  // span, and no copy of that number lives here.
  const retentionDays = ref(null)
  const attemptList = createList(async () => {
    const query = new URLSearchParams({
      limit: '100',
      only_failures: onlyFailures.value ? 'true' : 'false',
    })
    const res = await apiGet(`/api/security/attempts?${query}`)
    if (res.retention_days) retentionDays.value = res.retention_days
    return res
  })
  // How this very page reached the server. It cannot change while the tab is open, so
  // it is read once and then left alone by the auto-refresh.
  const transport = ref(null)
  async function loadTransport() {
    if (transport.value) return
    transport.value = await apiGet('/api/security/transport')
  }
  const busy = ref(false)
  let pendingRefreshes = 0
  let latestRefresh = 0
  let failureShown = false
  let timer = null

  function displayIp(ip) {
    if (!ip) return '—'
    const v = String(ip).trim().toLowerCase()
    if (v === UNKNOWN_CLIENT_IP) return t('settings.security.unknownAddress')
    if (LOOPBACK.has(v) || v.startsWith('127.') || v.startsWith('::ffff:127.')) {
      return t('settings.security.localAddress')
    }
    return ip
  }

  function formatDate(iso) {
    if (!iso) return ''
    return localizedDateTime(new Date(iso))
  }

  function scopeLabel(scope) {
    const key = `settings.security.scopes.${scope}`
    return te(key) ? t(key) : scope
  }

  function reasonLabel(block) {
    if (block.automatic) {
      return t(block.ip ? 'settings.security.reasons.autoIp' : 'settings.security.reasons.autoName')
    }
    if (!block.reason) return '—'
    if (block.reason === BLOCK_REASON.FROM_ATTEMPTS) {
      return t('settings.security.reasons.fromAttempts')
    }
    return block.reason
  }

  function showFailure(where, e, message) {
    console.error(`[useParamsSecurity.${where}]`, e)
    showToast(message, TOAST_TYPE.ERR)
  }

  async function refresh({ silent = false } = {}) {
    const run = ++latestRefresh
    pendingRefreshes++
    const results = await Promise.allSettled([
      blockList.load(),
      attemptList.load(),
      loadTransport(),
    ])
    pendingRefreshes--
    const failure = results.find(r => r.status === 'rejected')
    // A newer refresh speaks for the lists: this one's outcome would mislead.
    if (run !== latestRefresh) {
      if (failure) {
        console.error('[useParamsSecurity.refresh] superseded run failed', failure.reason)
      }
      return
    }
    if (!failure) {
      failureShown = false
      return
    }
    // A server that stays down would toast every 15 s: a silent refresh says it once.
    if (silent && failureShown) return
    failureShown = true
    const e = failure.reason
    showFailure('refresh', e, resolveApiError(e?.message, 'settings.security.loadFailed'))
  }

  function startAutoRefresh() {
    if (timer) return
    timer = setInterval(() => {
      if (document.hidden || pendingRefreshes > 0 || busy.value) return
      refresh({ silent: true })
    }, AUTO_REFRESH_MS)
  }

  function stopAutoRefresh() {
    clearInterval(timer)
    timer = null
  }

  // Both lists reload after every action: blocking or unblocking also changes what
  // the attempts mean, and the server may have changed more than the clicked row.
  async function runAction(where, request, fallbackKey, doneCode) {
    busy.value = true
    try {
      await request()
      return true
    } catch (e) {
      // Already removed elsewhere (another admin or tab): the reload shows it.
      if (doneCode && e?.message === doneCode) return true
      showFailure(where, e, resolveScopedError(ERRORS_SCOPE, e?.message, fallbackKey))
      return false
    } finally {
      await refresh()
      busy.value = false
    }
  }

  function addBlock(payload) {
    return runAction(
      'addBlock',
      () => apiPost('/api/security/blocks', payload),
      'settings.security.blockFailed',
    )
  }

  function unblock(block) {
    return runAction(
      'unblock',
      async () => {
        const res = await apiDelete(`/api/security/blocks/${block.id}`)
        showToast(t('settings.security.unblocked', res.linked_addresses), TOAST_TYPE.OK)
      },
      'settings.security.unblockFailed',
      SECURITY_ERROR.BLOCK_NOT_FOUND,
    )
  }

  async function purgeAttempts() {
    const ok = await mkConfirm({
      title: t('settings.security.purgeConfirmTitle'),
      message: t('settings.security.purgeConfirmMessage', { days: retentionDays.value }),
      variant: 'danger',
      confirmLabel: t('settings.security.purge'),
      cancelLabel: t('common.cancel'),
    })
    if (!ok) return false
    return runAction(
      'purgeAttempts',
      async () => {
        const res = await apiPost('/api/security/attempts/purge')
        showToast(t('settings.security.purged', res.deleted), TOAST_TYPE.OK)
      },
      'settings.security.purgeFailed',
    )
  }

  async function blockAttemptIp(attempt) {
    const scope = attempt.scope || SECURITY_SCOPE.ALL
    // Where a password is changed, no page is held back: only a sign-in side does that.
    const message =
      scope === SECURITY_SCOPE.ADMIN_PASSWORD
        ? 'settings.security.blockIpConfirmMessagePassword'
        : 'settings.security.blockIpConfirmMessage'
    const ok = await mkConfirm({
      title: t('settings.security.blockIpConfirmTitle'),
      message: t(message, { ip: attempt.ip, scope: scopeLabel(scope) }),
      variant: 'danger',
      confirmLabel: t('settings.security.blockIp'),
      cancelLabel: t('common.cancel'),
    })
    if (!ok) return false
    return runAction(
      'blockAttemptIp',
      () =>
        apiPost('/api/security/blocks', {
          ip: attempt.ip,
          username: null,
          scope,
          permanent: true,
          reason: BLOCK_REASON.FROM_ATTEMPTS,
        }),
      'settings.security.blockFailed',
    )
  }

  watch(onlyFailures, () => refresh())

  return {
    blocks: blockList.items,
    blocksLoaded: blockList.loaded,
    blocksFailed: blockList.failed,
    attempts: attemptList.items,
    attemptsLoaded: attemptList.loaded,
    attemptsFailed: attemptList.failed,
    transport,
    retentionDays,
    onlyFailures,
    busy,
    displayIp,
    formatDate,
    scopeLabel,
    reasonLabel,
    refresh,
    startAutoRefresh,
    stopAutoRefresh,
    addBlock,
    unblock,
    blockAttemptIp,
    purgeAttempts,
  }
}
