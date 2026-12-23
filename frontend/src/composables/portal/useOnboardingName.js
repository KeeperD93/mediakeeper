/**
 * The name step of the first-login wizard: the sentence above the field, what it holds,
 * the server's verdict on it, the message under it and the main button's words. Nothing is
 * ruled here: every verdict comes from the server's live check (or from the save that
 * refused).
 */
import { computed, ref, watch } from 'vue'
import { useI18n } from 'vue-i18n'
import { DISPLAY_NAME_REASON, SIGN_IN_NAME_WARNING } from '@/constants/displayName'
import { NAME_CHECK_FAILED, WIZARD_ACCOUNT } from '@/constants/portalOnboarding'
import { useDisplayNameCheck } from '@/composables/portal/useDisplayNameCheck'
import { localizedDate } from '@/utils/datetime'
import { daysUntil } from '@/utils/portal/onboarding'

const K = 'portal.wizard.name'
const ACCEPTED = [DISPLAY_NAME_REASON.CURRENT, DISPLAY_NAME_REASON.FREE]
// The save's refusals that need the check's extras: the free names, the days left.
const RECHECKED = [DISPLAY_NAME_REASON.TAKEN, DISPLAY_NAME_REASON.LOCKED]
const LONG_DATE = { day: 'numeric', month: 'long', year: 'numeric' }
const SENTENCE = {
  [WIZARD_ACCOUNT.NEW]: 'subNew',
  [WIZARD_ACCOUNT.UNCONFIRMED]: 'subUnconfirmed',
  [WIZARD_ACCOUNT.EXISTING]: 'subExisting',
  [WIZARD_ACCOUNT.LOCKED]: 'subLocked',
}

/**
 * @param {object} options
 * @param {import('vue').Ref<string>} options.account a WIZARD_ACCOUNT, LOCKED once known
 * @param {import('vue').Ref<string|null>} options.lockedUntil end of the lock of a LOCKED account
 * @param {import('vue').Ref<boolean>} options.lockPending true until the lock is known
 * @param {string} options.current the name the account has now
 * @param {boolean} options.isSignInName that name is also the one the account signs in with
 * @param {boolean} options.reset the name alone, out of the tour
 */
export function useOnboardingName({
  account,
  lockedUntil,
  lockPending,
  current,
  isSignInName,
  reset,
}) {
  const { t } = useI18n()
  const { state: check, check: runCheck, refuse: showRefusal } = useDisplayNameCheck()
  // Starts empty when what the account has cannot be kept: a member's provisional name, a
  // reset one. An administrator's is filled in, and judged like a name they would type.
  const owed = [WIZARD_ACCOUNT.NEW, WIZARD_ACCOUNT.RESET].includes(account.value)
  const value = ref(owed ? '' : current)
  const touched = ref(false)
  const locked = computed(() => account.value === WIZARD_ACCOUNT.LOCKED)
  const frozen = computed(() => locked.value || lockPending.value)
  const trimmed = computed(() => value.value.trim())

  // 'empty', 'pending', a DISPLAY_NAME_REASON or NAME_CHECK_FAILED.
  const verdict = computed(() => {
    if (!trimmed.value) return 'empty'
    if (check.pending) return 'pending'
    return check.reason
  })
  const ok = computed(
    () => !lockPending.value && (locked.value || ACCEPTED.includes(verdict.value)),
  )
  const refused = computed(
    () =>
      !ACCEPTED.includes(verdict.value) &&
      Object.values(DISPLAY_NAME_REASON).includes(verdict.value),
  )
  const invalid = computed(
    () => !frozen.value && (refused.value || (touched.value && verdict.value === 'empty')),
  )

  // The last verdict on the name filled in, whatever is typed since: the sentence never
  // offers to keep a name before the server accepts it.
  const keepable = ref(false)
  watch([trimmed, ok, refused], () => {
    if (trimmed.value === current && (ok.value || refused.value)) keepable.value = ok.value
  })

  // Told as a reset: a reset name, or a member asked for the name alone.
  const asReset = computed(
    () =>
      account.value === WIZARD_ACCOUNT.RESET ||
      (reset && account.value !== WIZARD_ACCOUNT.UNCONFIRMED),
  )
  const offersSignInName = computed(
    () => account.value === WIZARD_ACCOUNT.UNCONFIRMED && keepable.value && isSignInName,
  )
  const sentence = computed(() => {
    if (asReset.value) return t('portal.wizard.steps.reset.sub', { name: current })
    let key = SENTENCE[account.value]
    if (offersSignInName.value) key = 'subSignInName'
    else if (account.value === WIZARD_ACCOUNT.UNCONFIRMED && !keepable.value) {
      key = SENTENCE[WIZARD_ACCOUNT.NEW]
    }
    return t(`portal.wizard.steps.name.${key}`, { name: current })
  })

  /** `{ tone: 'ok' | 'err' | 'info', text }` under the field. */
  const message = computed(() => {
    if (lockPending.value) return { tone: 'info', text: t(`${K}.checking`) }
    if (locked.value) {
      return { tone: 'info', text: t(`${K}.lockedAccount`, { date: dateOf(lockedUntil.value) }) }
    }
    const v = verdict.value
    if (v === 'empty') {
      if (touched.value) return { tone: 'err', text: t(`${K}.empty`) }
      return { tone: 'info', text: owed || reset ? t(`${K}.prompt`) : '' }
    }
    if (v === 'pending') return { tone: 'info', text: t(`${K}.checking`) }
    if (v === NAME_CHECK_FAILED) return { tone: 'err', text: t(`${K}.checkFailed`) }
    if (v === DISPLAY_NAME_REASON.LOCKED) {
      const days = daysUntil(check.lockedUntil)
      return { tone: 'err', text: t(`${K}.reason.locked`, { n: days }, days) }
    }
    if (v === DISPLAY_NAME_REASON.FREE) return { tone: 'ok', text: t(`${K}.reason.free`) }
    if (v === DISPLAY_NAME_REASON.CURRENT) return { tone: 'info', text: t(`${K}.reason.current`) }
    return { tone: 'err', text: t(`${K}.reason.${v}`) }
  })

  /** Beside the message, unless the sentence above says it of that very name. */
  const signInWarning = computed(() => {
    if (frozen.value || !check.exposesSignInName) return ''
    if (offersSignInName.value && trimmed.value === current) return ''
    return t(SIGN_IN_NAME_WARNING)
  })

  const suggestions = computed(() =>
    verdict.value === DISPLAY_NAME_REASON.TAKEN ? check.suggestions : [],
  )

  // Never confirmed, the account's name is free like any other, and saved like one.
  const kept = computed(
    () =>
      verdict.value === DISPLAY_NAME_REASON.CURRENT ||
      (verdict.value === DISPLAY_NAME_REASON.FREE && trimmed.value === current),
  )
  const buttonLabel = computed(() => {
    if (locked.value) return t('portal.wizard.actions.next')
    if (kept.value) return t('portal.wizard.actions.keep')
    return t(`portal.wizard.actions.${reset ? 'confirmReset' : 'confirm'}`)
  })

  /** The name the wizard keeps: the one typed once accepted, else the account's. */
  const shown = computed(() => (!locked.value && ok.value && trimmed.value) || current)

  function input(next) {
    value.value = next
    touched.value = true
    runCheck(next)
  }

  function retry() {
    runCheck(value.value)
  }

  /** The save refused the name for `reason` (taken meanwhile…). */
  function refusedBySave(reason) {
    touched.value = true
    if (RECHECKED.includes(reason)) runCheck(value.value)
    else showRefusal(trimmed.value, reason)
  }

  function dateOf(iso) {
    return iso ? localizedDate(iso, LONG_DATE) : ''
  }

  // A lock learnt once the wizard is open: the field shows the account's name again.
  watch(locked, isLocked => {
    if (isLocked) value.value = current
  })

  // A name already filled in (an existing account) is judged before the step shows.
  if (!owed) runCheck(value.value)

  return {
    value,
    trimmed,
    touched,
    locked,
    frozen,
    ok,
    invalid,
    asReset,
    sentence,
    message,
    signInWarning,
    suggestions,
    buttonLabel,
    shown,
    failed: computed(() => verdict.value === NAME_CHECK_FAILED),
    free: computed(() => verdict.value === DISPLAY_NAME_REASON.FREE),
    input,
    retry,
    refusedBySave,
  }
}
