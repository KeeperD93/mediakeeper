import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuth } from '@/composables/useAuth'
import { usePushDevice } from '@/composables/portal/usePushDevice'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

// A browser slow about its own notifications may not keep anybody signed in.
const PATIENCE_MS = 3000

function inTime(work) {
  const settled = work.catch(err => console.error('[useSignOut]', err))
  return Promise.race([settled, new Promise(resolve => setTimeout(resolve, PATIENCE_MS))])
}

/**
 * "Sign out" in both account menus: one request ends the session and the notifications of
 * this device, and one the server did not confirm, having changed nothing, is to be tried
 * again.
 */
export function useSignOut() {
  const router = useRouter()
  const { t } = useI18n()
  const { logout } = useAuth()
  const { showToast } = useToast()
  const { address, letGo } = usePushDevice()

  async function signOut() {
    const confirmed = await logout(await inTime(address()))
    if (!confirmed) {
      showToast(t('login.logoutFailed'), TOAST_TYPE.ERR)
      return
    }
    await inTime(letGo(confirmed.mark))
    router.push({ name: 'login', query: { logged_out: '1' } })
  }

  return { signOut }
}
