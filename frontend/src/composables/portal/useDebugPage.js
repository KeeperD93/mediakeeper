import { computed, onMounted, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { usePortalAdminDebug } from '@/composables/portal/usePortalAdminDebug'
import { useToast } from '@/composables/useToast'
import { TOAST_TYPE } from '@/constants/toast'

/**
 * What the tabs of the debug page share: the members, the trophies, the member chosen and
 * how far they are on each trophy.
 */
export function useDebugPage() {
  const { t } = useI18n()
  const { showToast } = useToast()
  const debugApi = usePortalAdminDebug()

  const users = ref([])
  const usersFailed = ref(false)
  const catalogue = ref(null)
  const catalogueFailed = ref(false)
  const userId = ref(null)
  const member = ref(null)
  const memberFailed = ref(false)
  // What is on screen may no longer be what the server holds.
  const memberReading = ref(false)
  // The secret trophies the administrator asked to reveal: hidden again once they leave.
  const revealed = ref(new Set())

  // By trophy id, null without a member.
  const standings = computed(
    () => member.value && new Map(member.value.items.map(standing => [standing.id, standing])),
  )

  /** Asks again, and keeps the answer to the last question alone. */
  function reader(name, ask, keep, giveUp = () => {}) {
    let last = 0
    return async () => {
      const turn = ++last
      try {
        const answer = await ask()
        if (turn === last) keep(answer)
      } catch (err) {
        if (turn !== last) return
        console.error(`[AdminDebug.${name}]`, err)
        showToast(t('portal.admin.debug.errorGeneric'), TOAST_TYPE.ERR)
        giveUp()
      }
    }
  }

  const loadUsers = reader(
    'loadUsers',
    debugApi.listUsers,
    found => {
      users.value = found
      usersFailed.value = false
    },
    () => {
      usersFailed.value = true
    },
  )

  const loadCatalogue = reader(
    'loadCatalogue',
    debugApi.getCatalogue,
    found => {
      catalogue.value = found
      catalogueFailed.value = false
    },
    () => {
      catalogueFailed.value = true
    },
  )

  const loadMember = reader(
    'loadMember',
    async () => {
      memberReading.value = true
      return userId.value === null ? null : debugApi.getMember(userId.value)
    },
    found => {
      memberReading.value = false
      member.value = found
      memberFailed.value = false
    },
    () => {
      memberReading.value = false
      // Never what they held before: it may just have changed.
      member.value = null
      memberFailed.value = true
    },
  )

  watch(userId, () => {
    member.value = null
    memberFailed.value = false
    loadMember()
  })

  /** After a trophy or some XP was given, taken back or worked out again. */
  function refresh() {
    loadUsers()
    loadCatalogue()
    loadMember()
  }

  function reveal(trophyId) {
    revealed.value.add(trophyId)
  }

  onMounted(refresh)

  return {
    users,
    usersFailed,
    catalogue,
    catalogueFailed,
    userId,
    member,
    memberFailed,
    memberReading,
    standings,
    revealed,
    reveal,
    refresh,
    loadCatalogue,
    loadMember,
  }
}
