import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuth } from '@/composables/useAuth'
import { usePushDevice } from '@/composables/portal/usePushDevice'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

// Neither the portal nor the browser's push service may keep anybody signed in.
const PATIENCE_MS = 3000

function inTime(work) {
  const settled = work.catch(err => console.error('[useSignOut]', err))
  return Promise.race([settled, new Promise(resolve => setTimeout(resolve, PATIENCE_MS))])
}

/**
 * "Sign out" in both account menus: this device gets no notification any more, and a
 * sign-out the server did not confirm is to be tried again, the notifications back on.
 */
export function useSignOut() {
  const router = useRouter()
  const { t } = useI18n()
  const { logout } = useAuth()
  const { showToast } = useToast()
  const { pause, letGo, resume } = usePushDevice()

  async function signOut() {
    await inTime(pause())
    if (await logout()) {
      await inTime(letGo())
      router.push({ name: 'login', query: { logged_out: '1' } })
      return
    }
    showToast(t('login.logoutFailed'), TOAST_TYPE.ERR)
    await inTime(resume())
  }

  return { signOut }
}
