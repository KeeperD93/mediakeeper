import { ref } from 'vue'
import { useI18n } from 'vue-i18n'
import { usePortalAdminDebug } from '@/composables/portal/usePortalAdminDebug'
import { levelFloorXp, levelFromXp } from '@/composables/portal/useProfileXp'
import { tierText } from '@/composables/portal/useTrophyCatalogue'
import { useConfirm } from '@/composables/useConfirm'
import { useToast } from '@/composables/useToast'
import { TROPHY_CATEGORY } from '@/constants/achievements'
import { TOAST_TYPE } from '@/constants/toast'
import { localizedNumber } from '@/utils/localizedNumber'

/**
 * What an administrator does to one member: XP, level, trophies. Each action says its effect
 * before, and calls `onDone` after, refused or lost included: the page then shows what the
 * server holds.
 * `user` and `member` (their XP, their level, whether they earn) are getters.
 */
export function useMemberActions(user, member, onDone) {
  const { t } = useI18n()
  const { showToast } = useToast()
  const mkConfirm = useConfirm()
  const debugApi = usePortalAdminDebug()

  const isBusy = ref(false)
  // The trophy last acted on, none once another kind of action was: its row gets the focus back.
  const actedOn = ref(null)

  const text = (key, named) => t(`portal.admin.debug.${key}`, named)

  /** Answers whether it went through. */
  async function run(name, { trophy, message, effects, danger, confirmLabel, send, done }) {
    const ok = await mkConfirm({
      title: t('common.confirmTitle.action'),
      message,
      items: effects,
      variant: danger ? 'danger' : 'info',
      confirmLabel,
    })
    if (!ok) return false
    actedOn.value = trophy?.id ?? null
    isBusy.value = true
    try {
      showToast(done(await send()), TOAST_TYPE.OK)
      return true
    } catch (err) {
      console.error(`[AdminDebug.${name}]`, err)
      showToast(text('errorGeneric'), TOAST_TYPE.ERR)
      return false
    } finally {
      isBusy.value = false
      onDone()
    }
  }

  const change = (key, from, to) =>
    text(key, { from: localizedNumber(from), to: localizedNumber(to) })

  function grantXp(amount, note) {
    const { user_id: id, display_name: name } = user()
    const { xp, level } = member()
    const total = Math.max(0, xp + amount)
    const removes = amount < 0
    const shown = localizedNumber(Math.abs(amount))
    return run('applyXp', {
      message: text(removes ? 'xpTakeConfirm' : 'xpGiveConfirm', { n: shown, name }),
      effects: [
        change('xpChange', xp, total),
        change('levelChange', level, levelFromXp(total)),
        text('xpNotRanked'),
      ],
      danger: removes,
      confirmLabel: t(removes ? 'common.remove' : 'common.add'),
      send: () => debugApi.grantXp(id, amount, note || null),
      done: body =>
        text('xpApplied', {
          amount: localizedNumber(amount),
          total: localizedNumber(body.xp),
        }),
    })
  }

  function setLevel(target) {
    const { user_id: id, display_name: name } = user()
    const { xp, level } = member()
    return run('applyLevel', {
      message: text('levelConfirm', { name, level: target }),
      effects: [
        change('levelChange', level, target),
        change('xpChange', xp, levelFloorXp(target)),
        text('xpNotRanked'),
      ],
      danger: target < level,
      confirmLabel: text('levelApply'),
      send: () => debugApi.setLevel(id, target),
      done: body => text('levelApplied', { level: body.level }),
    })
  }

  const nameOf = trophy => {
    const name = t(trophy.name_key)
    const tier = tierText(t, trophy)
    return tier ? text('trophyNamed', { name, tier }) : text('trophyAlone', { name })
  }

  /** `hidden`: a secret trophy nobody revealed, whose title would say too much. */
  function giveTrophy(trophy, hidden) {
    const { user_id: id, display_name: name } = user()
    return run('unlockAch', {
      trophy,
      message: text('giveConfirm', { trophy: nameOf(trophy), name }),
      effects: [
        text('giveDated'),
        text('giveNoXp'),
        trophy.category === TROPHY_CATEGORY.MASTERY && text('giveAvatarEffect'),
        trophy.title_reward && !hidden && text('giveTitle', { title: t(trophy.title_reward) }),
        // Only the check of an account that earns speaks on the bell.
        member().earns && text('giveTold'),
      ].filter(Boolean),
      confirmLabel: text('achievementUnlock'),
      send: () => debugApi.unlockAchievement(id, trophy.id),
      // Given meanwhile, from another tab or by the portal itself: its date stays.
      done: body => text(body?.already ? 'alreadyHeld' : 'given', { trophy: nameOf(trophy), name }),
    })
  }

  function takeTrophy(trophy, isHeld) {
    const { user_id: id, display_name: name } = user()
    return run('lockAch', {
      trophy,
      message: text(isHeld ? 'takeConfirm' : 'restartConfirm', { trophy: nameOf(trophy), name }),
      effects: [
        isHeld && text('takeRestarts'),
        isHeld && text('takeKeepsXp'),
        isHeld && text('takeWorn'),
        trophy.forgets_series && text('takeForgetsSeries'),
        member().earns && text(isHeld ? 'takeComesBack' : 'restartComesBack'),
      ].filter(Boolean),
      danger: true,
      confirmLabel: text(isHeld ? 'achievementLock' : 'trophyRestart'),
      send: () => debugApi.lockAchievement(id, trophy.id),
      done: () => text(isHeld ? 'taken' : 'restarted', { trophy: nameOf(trophy), name }),
    })
  }

  return { isBusy, actedOn, grantXp, setLevel, giveTrophy, takeTrophy }
}
