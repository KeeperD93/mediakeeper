import { useRouter } from 'vue-router'
import { useI18n } from 'vue-i18n'
import { useAuth } from '@/composables/useAuth'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

/** "Sign out" in both account menus: a sign-out the server did not confirm is to be tried again. */
export function useSignOut() {
  const router = useRouter()
  const { t } = useI18n()
  const { logout } = useAuth()
  const { showToast } = useToast()

  async function signOut() {
    if (await logout()) router.push({ name: 'login', query: { logged_out: '1' } })
    else showToast(t('login.logoutFailed'), TOAST_TYPE.ERR)
  }

  return { signOut }
}
