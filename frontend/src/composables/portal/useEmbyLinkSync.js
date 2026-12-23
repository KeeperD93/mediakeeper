import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { resolveScopedError } from '@/composables/useApi'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'
import { usePortalAdminUsers } from './usePortalAdminUsers'

const LINKS_PER_CALL = 100

/**
 * "Sync Emby IDs": fills the empty links, and keeps in ``changes`` the ones it leaves to the
 * administrator, until they have chosen. ``onChanged`` runs after each successful call.
 */
export function useEmbyLinkSync(onChanged) {
  const { t } = useI18n()
  const { showToast } = useToast()
  const api = usePortalAdminUsers()

  const syncing = ref(false)
  const changes = ref([])

  function showFailure(code) {
    const message = resolveScopedError('requestsAdmin.users.errors', code, 'common.error')
    showToast(message, TOAST_TYPE.ERR)
  }

  async function run(call, tell) {
    syncing.value = true
    try {
      const res = await call()
      if (res.error) {
        showFailure(res.error)
        return
      }
      tell(res)
      await onChanged()
    } catch (e) {
      console.error('[useEmbyLinkSync]', e)
      showFailure(e.message)
    } finally {
      syncing.value = false
    }
  }

  function sync() {
    return run(api.syncEmbyIds, res => {
      changes.value = res.changes
      // Nobody else to report: the window says it all.
      if (res.changes.length && !res.updated && !res.unmatched) return
      showToast(
        t('requestsAdmin.users.toasts.embyIdsSynced', {
          updated: res.updated,
          already: res.already_linked,
          unmatched: res.unmatched,
          emails: res.emails_synced,
        }),
        TOAST_TYPE.OK,
      )
    })
  }

  /**
   * In batches: after a reinstall of Emby every link may change, and one call has a limit. One
   * that fails stops there; sent again, the links already made change nothing.
   */
  async function linkAll(links) {
    let refused = 0
    for (let from = 0; from < links.length; from += LINKS_PER_CALL) {
      const res = await api.linkEmbyAccounts(links.slice(from, from + LINKS_PER_CALL))
      if (res.error) return res
      refused += res.refused.length
    }
    return { linked: links.length - refused, refused }
  }

  function apply(links) {
    return run(
      () => linkAll(links),
      ({ linked, refused }) => {
        changes.value = []
        showToast(
          t(`requestsAdmin.users.toasts.${refused ? 'embyChangesPartly' : 'embyChangesDone'}`, {
            linked,
            refused,
          }),
          refused ? TOAST_TYPE.WARN : TOAST_TYPE.OK,
        )
      },
    )
  }

  return { syncing, changes, sync, apply }
}
